"""The backend's logic, with no web-framework code in it.

`JobCatalog` owns the model and the job embeddings (computed once and reused).
The functions below turn a candidate profile into ranked jobs, job details,
evaluation results and so on, as plain dictionaries. `backend/main.py` only
translates HTTP requests into calls to these functions, which keeps the logic
easy to test.
"""

from __future__ import annotations

import threading
import time
from contextlib import closing
from pathlib import Path

import numpy as np
import pandas as pd

from src import config
from src.data_loader import DataValidationError, load_jobs
from src.embeddings import EmbeddingError, build_job_texts, embed_query, encode_texts, load_model
from src.evaluation import EvaluationError, load_eval_cases, run_evaluation
from src.job_sources import http_get_json
from src.job_store import connect, last_refresh_time, load_live_jobs, refresh_jobs
from src.matcher import (
    CandidateProfile,
    InvalidProfileError,
    JobFilters,
    apply_filters,
    build_candidate_text,
    get_filter_options,
    rank_jobs,
    score_jobs,
    validate_profile,
)

EXCERPT_CHARS = 500
DATA_SOURCES = ("auto", "live", "demo")


class CatalogError(Exception):
    """Raised when no jobs can be loaded (for example, live data was requested but does not exist)."""


class Snapshot:
    """One loaded set of jobs plus its embeddings."""

    def __init__(self, source: str, jobs: pd.DataFrame, embeddings: np.ndarray, warnings: list[str],
                 updated_at: str = "", signature: str = ""):
        self.source = source
        self.jobs = jobs
        self.embeddings = embeddings
        self.warnings = warnings
        self.updated_at = updated_at
        self.signature = signature


class JobCatalog:
    """Holds the model and the job data, and reloads live data when the database changes."""

    def __init__(self, db_path: str | Path = config.DB_PATH, demo_csv_path: str | Path = config.JOBS_CSV_PATH,
                 model_loader=load_model, http_get=http_get_json):
        self.db_path = Path(db_path)
        self.demo_csv_path = Path(demo_csv_path)
        self.http_get = http_get
        self.startup_error = ""
        self._model_loader = model_loader
        self._model = None
        self._lock = threading.RLock()      # guards loading the model and the snapshots
        self._encode_lock = threading.Lock()  # one text encoding at a time keeps CPU use predictable
        self._snapshots: dict[str, Snapshot] = {}
        self._evaluation: dict | None = None

    # --- model -------------------------------------------------------------------------------
    def model(self):
        with self._lock:
            if self._model is None:
                self._model = self._model_loader()
            return self._model

    def encode_query(self, text: str) -> np.ndarray:
        model = self.model()
        with self._encode_lock:
            return embed_query(model, text)

    def warm_up(self) -> None:
        """Load the model and the default jobs now so the first request is fast.

        A failure is remembered (see /api/health) instead of stopping the server.
        """
        try:
            self.model()
            self.snapshot("auto")
        except (EmbeddingError, CatalogError) as exc:
            self.startup_error = str(exc)

    # --- jobs ----------------------------------------------------------------------------------
    def _db_signature(self) -> str:
        try:
            stat = self.db_path.stat()
        except OSError:
            return ""
        return f"{stat.st_mtime_ns}-{stat.st_size}"

    def _build(self, source: str, jobs: pd.DataFrame, warnings: list[str], updated_at: str, signature: str) -> Snapshot:
        embeddings = encode_texts(self.model(), build_job_texts(jobs))
        snapshot = Snapshot(source, jobs, embeddings, warnings, updated_at, signature)
        self._snapshots[source] = snapshot
        return snapshot

    def snapshot(self, requested: str = "auto") -> Snapshot:
        """Return the jobs to search: live data if available (and requested), otherwise the demo set."""
        if requested not in DATA_SOURCES:
            raise CatalogError(f"Unknown data source '{requested}'. Use one of: {', '.join(DATA_SOURCES)}.")
        with self._lock:
            if requested in ("auto", "live"):
                signature = self._db_signature()
                cached = self._snapshots.get("live")
                if cached is not None and signature and cached.signature == signature:
                    return cached
                if signature:
                    loaded = load_live_jobs(self.db_path)
                    if loaded is not None:
                        jobs, warnings = loaded
                        return self._build("live", jobs, warnings, last_refresh_time(self.db_path), signature)
                self._snapshots.pop("live", None)  # database gone or empty
                if requested == "live":
                    raise CatalogError("No live jobs yet. Run: python -m scripts.refresh_jobs")
            cached = self._snapshots.get("demo")
            if cached is not None:
                return cached
            try:
                jobs, warnings = load_jobs(self.demo_csv_path)
            except DataValidationError as exc:
                raise CatalogError(f"Could not load the demo jobs: {exc}") from exc
            return self._build("demo", jobs, warnings, "", "")

    def live_available(self) -> bool:
        return bool(self._db_signature()) and load_live_jobs(self.db_path) is not None

    def health(self) -> dict:
        return {
            "status": "ok",
            "model_loaded": self._model is not None,
            "startup_error": self.startup_error,
            "live_jobs_available": bool(self._snapshots.get("live")) or bool(self._db_signature()),
        }


# --- Response builders ------------------------------------------------------------------------------------

def _excerpt(text: str, limit: int = EXCERPT_CHARS) -> str:
    text = " ".join(str(text).split())
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "\u2026"


def _job_summary(row: dict) -> dict:
    """The fields shown on a job card (no scores)."""
    return {
        "job_id": row["job_id"],
        "job_title": row["job_title"],
        "company_name": row["company_name"],
        "location": row["location"],
        "work_mode": row["work_mode"],
        "experience_level": row["experience_level"],
        "employment_type": row["employment_type"],
        "required_skills": list(row["skills_list"]),
        "source": row["source"],
        "source_url": row["source_url"],
        "posted_at": row["posted_at"],
        "attribution": row["attribution"],
        "description_excerpt": _excerpt(row["job_description"]),
    }


def _scored_job(row: dict) -> dict:
    job = _job_summary(row)
    job.update(
        match_score=float(row["match_score"]),
        semantic_score=float(row["semantic_score"]),
        skills_score=float(row["skills_score"]),
        compatibility_score=float(row["compatibility_score"]),
        raw_similarity=float(row["raw_similarity"]),
        skills_comparable=bool(row["skills_comparable"]),
        matching_skills=list(row["matching_skills"]),
        missing_skills=list(row["missing_skills"]),
        extra_skills=list(row["extra_skills"]),
        explanation=row["explanation"],
    )
    return job


# --- Operations ---------------------------------------------------------------------------------------------

def search_jobs(catalog: JobCatalog, profile: CandidateProfile, filters: JobFilters, top_n: int = config.DEFAULT_TOP_N,
                data_source: str = "auto") -> dict:
    """Rank jobs for a candidate. Raises InvalidProfileError, CatalogError or EmbeddingError."""
    errors = validate_profile(profile)
    if errors:
        raise InvalidProfileError(" ".join(errors))
    started = time.perf_counter()
    snapshot = catalog.snapshot(data_source)
    candidate_vector = catalog.encode_query(build_candidate_text(profile))
    scored = score_jobs(profile, snapshot.jobs, snapshot.embeddings, candidate_vector)
    matching = apply_filters(scored, filters)
    ranked = rank_jobs(profile, matching, top_n)
    return {
        "results": [_scored_job(row) for row in ranked.to_dict("records")],
        "matching_jobs": int(len(matching)),
        "catalog_jobs": int(len(snapshot.jobs)),
        "data_source": snapshot.source,
        "took_ms": int((time.perf_counter() - started) * 1000),
    }


def get_job(catalog: JobCatalog, job_id: str, data_source: str = "auto") -> dict | None:
    """Full details of one job, or None if it does not exist."""
    jobs = catalog.snapshot(data_source).jobs
    match = jobs[jobs["job_id"] == job_id]
    if match.empty:
        return None
    row = match.iloc[0].to_dict()
    detail = _job_summary(row)
    detail["job_description"] = row["job_description"]
    return detail


def catalog_meta(catalog: JobCatalog, data_source: str = "auto") -> dict:
    """What the frontend needs to build its forms: filter options, counts, ranking weights."""
    snapshot = catalog.snapshot(data_source)
    return {
        "data_source": snapshot.source,
        "job_count": int(len(snapshot.jobs)),
        "updated_at": snapshot.updated_at,
        "live_available": catalog.live_available(),
        "warnings": snapshot.warnings,
        "filter_options": get_filter_options(snapshot.jobs),
        "experience_levels": list(config.EXPERIENCE_LEVELS),
        "work_preferences": list(config.CANDIDATE_WORK_PREFERENCES),
        "ranking_weights": dict(config.RANKING_WEIGHTS),
        "model": config.MODEL_NAME,
    }


def evaluation_report(catalog: JobCatalog) -> dict:
    """Precision@5 on the frozen demo set (cached: it never changes while the server runs)."""
    with catalog._lock:
        if catalog._evaluation is not None:
            return catalog._evaluation
        snapshot = catalog.snapshot("demo")
        try:
            cases = load_eval_cases(valid_job_ids=set(snapshot.jobs["job_id"]))
        except EvaluationError as exc:
            raise CatalogError(f"Evaluation is unavailable: {exc}") from exc
        model = catalog.model()
        hybrid = run_evaluation(cases, snapshot.jobs, snapshot.embeddings, model)
        semantic = run_evaluation(cases, snapshot.jobs, snapshot.embeddings, model, weights=config.SEMANTIC_ONLY_WEIGHTS)
        catalog._evaluation = {
            "k": hybrid.k,
            "mean_precision_hybrid": float(hybrid.mean_precision),
            "mean_precision_semantic_only": float(semantic.mean_precision),
            "queries": [
                {
                    "case_id": str(r["case_id"]), "query": str(r["query"]), "relevant_jobs": int(r["relevant_jobs"]),
                    "hits": int(r["hits"]), "precision": float(r["precision"]), "top_results": str(r["top_results"]),
                }
                for r in hybrid.per_query.to_dict("records")
            ],
            "note": "A small, manually labelled demo set. It shows how to measure a search system; it is not a real-world benchmark.",
        }
        return catalog._evaluation


def refresh_live_jobs(catalog: JobCatalog, force: bool = False) -> list[dict]:
    """Fetch live jobs into the database. Rate-limited to once an hour per source unless forced."""
    with closing(connect(catalog.db_path)) as conn:
        results = refresh_jobs(conn, http_get=catalog.http_get, force=force)
    return [vars(r) for r in results]
