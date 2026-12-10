"""Evaluate the search with Precision@5 on a small, hand-labelled demo set.

Precision@k answers: "of the top k jobs we returned, what fraction were
actually relevant?"   Precision@5 = (relevant jobs in the top 5) / 5

IMPORTANT: the labels in data/eval_queries.json were written by hand for the
80 sample jobs. This shows how to measure a search system; it is NOT a
real-world benchmark.

Run it from the command line (uses the real model):
    python -m src.evaluation
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from src import config
from src.matcher import CandidateProfile, recommend


class EvaluationError(Exception):
    """Raised when the evaluation file is missing or invalid."""


@dataclass(frozen=True)
class EvalCase:
    """One labelled test query."""

    case_id: str
    query: str
    relevant_job_ids: tuple[str, ...]
    skills: tuple[str, ...] = ()
    experience_level: str = "Fresher"
    work_preference: str = "Any"


@dataclass
class EvaluationResult:
    """Per-query results plus the average."""

    k: int
    per_query: pd.DataFrame
    mean_precision: float


# --- The metric -----------------------------------------------------------------------

def precision_at_k(ranked_job_ids: list[str], relevant_job_ids, k: int = config.EVAL_K) -> float:
    """Fraction of the top-k ranked jobs that are in the relevant set.

    Always divides by k, even if fewer than k jobs were returned
    (missing results count as misses).
    """
    if k < 1:
        raise ValueError("k must be at least 1.")
    relevant = set(relevant_job_ids)
    hits = sum(1 for job_id in ranked_job_ids[:k] if job_id in relevant)
    return hits / k


# --- Loading the labelled cases --------------------------------------------------------------

def load_eval_cases(path: str | Path = config.EVAL_QUERIES_PATH, valid_job_ids=None) -> list[EvalCase]:
    """Read and validate the labelled queries.

    If `valid_job_ids` is given, every relevant job ID must exist in it (this
    catches stale labels after jobs.csv changes).
    """
    path = Path(path)
    if not path.exists():
        raise EvaluationError(f"Evaluation file not found: {path}")
    try:
        raw = json.loads(path.read_text(encoding="utf-8-sig"))
        raw_cases = raw["cases"]
    except (json.JSONDecodeError, KeyError, TypeError) as exc:
        raise EvaluationError(f"The evaluation file is not valid (expected a 'cases' list): {exc}") from exc
    if not isinstance(raw_cases, list) or not raw_cases:
        raise EvaluationError("The evaluation file contains no cases.")

    cases, seen_ids = [], set()
    for position, item in enumerate(raw_cases, start=1):
        try:
            case_id = str(item["id"]).strip()
            query = str(item["query"]).strip()
            relevant = tuple(str(j).strip() for j in item["relevant_job_ids"])
        except (KeyError, TypeError) as exc:
            raise EvaluationError(f"Case #{position} is missing 'id', 'query' or 'relevant_job_ids'.") from exc
        if not case_id or not query or not relevant:
            raise EvaluationError(f"Case #{position} has an empty id, query or relevant job list.")
        if case_id in seen_ids:
            raise EvaluationError(f"Duplicate case id: {case_id}")
        seen_ids.add(case_id)

        level = item.get("experience_level", "Fresher")
        mode = item.get("work_preference", "Any")
        if level not in config.EXPERIENCE_LEVELS or mode not in config.CANDIDATE_WORK_PREFERENCES:
            raise EvaluationError(f"Case '{case_id}' has an invalid experience level or work preference.")
        if valid_job_ids is not None:
            unknown = sorted(set(relevant) - set(valid_job_ids))
            if unknown:
                raise EvaluationError(f"Case '{case_id}' refers to unknown job IDs: {', '.join(unknown)}")

        cases.append(
            EvalCase(case_id, query, relevant, tuple(item.get("skills", [])), level, mode)
        )
    return cases


# --- Running the evaluation -----------------------------------------------------------------------

def evaluate_case(case: EvalCase, jobs, job_embeddings, model, k: int = config.EVAL_K, weights=None) -> dict:
    """Search with one labelled query and score the top k results."""
    profile = CandidateProfile(
        skills=list(case.skills),
        experience_level=case.experience_level,
        work_preference=case.work_preference,
        search_query=case.query,
    )
    results = recommend(profile, jobs, job_embeddings, model, top_n=k, weights=weights)
    top_ids = list(results["job_id"])
    relevant = set(case.relevant_job_ids)
    return {
        "case_id": case.case_id,
        "query": case.query,
        "relevant_jobs": len(relevant),
        "hits": sum(1 for j in top_ids[:k] if j in relevant),
        "precision": precision_at_k(top_ids, relevant, k),
        # A * marks a relevant job, so you can see exactly what was found.
        "top_results": ", ".join(f"{j}*" if j in relevant else j for j in top_ids),
    }


def run_evaluation(cases, jobs, job_embeddings, model, k: int = config.EVAL_K, weights=None) -> EvaluationResult:
    """Evaluate every case and average Precision@k."""
    if not cases:
        raise EvaluationError("There are no evaluation cases to run.")
    rows = [evaluate_case(case, jobs, job_embeddings, model, k, weights) for case in cases]
    table = pd.DataFrame(rows)
    return EvaluationResult(k=k, per_query=table, mean_precision=float(table["precision"].mean()))


# --- Command-line report ----------------------------------------------------------------------------

def main() -> None:
    from src.data_loader import load_jobs
    from src.embeddings import embed_jobs, load_model

    jobs, _ = load_jobs()
    cases = load_eval_cases(valid_job_ids=set(jobs["job_id"]))
    model = load_model()
    job_embeddings = embed_jobs(model, jobs)

    for label, weights in [("Hybrid ranking (70/20/10)", None), ("Semantic similarity only", config.SEMANTIC_ONLY_WEIGHTS)]:
        result = run_evaluation(cases, jobs, job_embeddings, model, weights=weights)
        print(f"\n{label}")
        print(result.per_query[["case_id", "relevant_jobs", "hits", "precision"]].to_string(index=False))
        print(f"Mean Precision@{result.k}: {result.mean_precision:.3f}")
    print("\nNote: small hand-labelled demo set, not a real-world benchmark.")


if __name__ == "__main__":
    main()
