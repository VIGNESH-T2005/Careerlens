"""Tests for backend/services.py and backend/settings.py (no web framework needed)."""

import json
from contextlib import closing
from pathlib import Path

import pytest

from backend.services import (
    CatalogError,
    JobCatalog,
    catalog_meta,
    evaluation_report,
    get_job,
    refresh_live_jobs,
    search_jobs,
)
from backend.settings import DEFAULT_ORIGINS, Settings
from src import config
from src.embeddings import EmbeddingError
from src.job_store import connect, upsert_jobs
from src.matcher import CandidateProfile, InvalidProfileError, JobFilters
from tests.fakes import FakeModel

FIXTURES = Path(__file__).parent / "fixtures"
ARBEITNOW = json.loads((FIXTURES / "arbeitnow_sample.json").read_text(encoding="utf-8"))
JOBICY = json.loads((FIXTURES / "jobicy_sample.json").read_text(encoding="utf-8"))


def fake_network(url, params=None):
    if "arbeitnow" in url:
        return ARBEITNOW if params["page"] == 1 else {"data": [], "links": {}}
    return JOBICY


def make_catalog(tmp_path, with_live=False):
    catalog = JobCatalog(db_path=tmp_path / "live.db", model_loader=FakeModel, http_get=fake_network)
    if with_live:
        refresh_live_jobs(catalog, force=True)
    return catalog


def python_profile(**overrides):
    values = dict(skills=["Python", "Docker"], preferred_role="Backend Developer", search_query="python backend apis")
    values.update(overrides)
    return CandidateProfile(**values)


# --- settings ---------------------------------------------------------------------------------

def test_settings_defaults():
    settings = Settings.from_env({})
    assert settings.cors_origins == DEFAULT_ORIGINS
    assert settings.admin_token == "" and settings.preload_model is True
    assert settings.db_path == config.DB_PATH


def test_settings_from_environment():
    env = {
        "CAREERLENS_CORS_ORIGINS": " https://careerlens.example.com/ , http://localhost:3000 ",
        "CAREERLENS_ADMIN_TOKEN": "  secret  ",
        "CAREERLENS_DB_PATH": "/data/jobs.db",
        "CAREERLENS_PRELOAD_MODEL": "0",
    }
    settings = Settings.from_env(env)
    assert settings.cors_origins == ("https://careerlens.example.com", "http://localhost:3000")
    assert settings.admin_token == "secret" and settings.preload_model is False
    assert settings.db_path == Path("/data/jobs.db")


# --- catalog: demo, live, reload ---------------------------------------------------------------------

def test_catalog_falls_back_to_demo_without_a_database(tmp_path):
    catalog = make_catalog(tmp_path)
    snapshot = catalog.snapshot("auto")
    assert snapshot.source == "demo" and len(snapshot.jobs) == 80
    assert snapshot.embeddings.shape[0] == 80
    assert catalog.snapshot("demo") is snapshot  # computed once, then reused


def test_live_requested_but_missing_is_an_error(tmp_path):
    with pytest.raises(CatalogError, match="refresh_jobs"):
        make_catalog(tmp_path).snapshot("live")


def test_unknown_data_source_is_rejected(tmp_path):
    with pytest.raises(CatalogError, match="Unknown data source"):
        make_catalog(tmp_path).snapshot("moon")


def test_catalog_prefers_live_data_when_it_exists(tmp_path):
    catalog = make_catalog(tmp_path, with_live=True)
    live = catalog.snapshot("auto")
    assert live.source == "live" and len(live.jobs) == 5
    assert catalog.snapshot("demo").source == "demo"  # still reachable explicitly
    assert catalog.snapshot("live") is live


def test_catalog_reloads_when_the_database_changes(tmp_path):
    catalog = make_catalog(tmp_path, with_live=True)
    first = catalog.snapshot("live")
    extra = {
        "job_id": "x-1", "job_title": "Go Developer", "company_name": "Acme", "job_description": "Builds services in Go",
        "required_skills": "Go", "experience_level": "1-3 years", "location": "Anywhere", "work_mode": "Remote",
        "employment_type": "Full-time", "source": "jobicy", "source_url": "https://jobicy.com/jobs/x-1",
        "posted_at": "2026-12-10", "attribution": "",
    }
    with closing(connect(catalog.db_path)) as conn:
        upsert_jobs(conn, [extra])
    second = catalog.snapshot("live")
    assert second is not first and len(second.jobs) == len(first.jobs) + 1


def test_warm_up_remembers_a_model_failure_instead_of_crashing(tmp_path):
    def broken_loader():
        raise EmbeddingError("model download failed")

    catalog = JobCatalog(db_path=tmp_path / "x.db", model_loader=broken_loader)
    catalog.warm_up()
    assert "download failed" in catalog.startup_error
    assert catalog.health()["model_loaded"] is False and catalog.health()["startup_error"]


def test_health_before_and_after_loading(tmp_path):
    catalog = make_catalog(tmp_path)
    assert catalog.health()["model_loaded"] is False
    catalog.warm_up()
    assert catalog.health()["model_loaded"] is True and catalog.health()["startup_error"] == ""


# --- search ------------------------------------------------------------------------------------------------------

def test_search_returns_ranked_results_with_everything_the_ui_needs(tmp_path):
    outcome = search_jobs(make_catalog(tmp_path), python_profile(), JobFilters(), top_n=7)
    assert outcome["data_source"] == "demo" and outcome["catalog_jobs"] == 80 and outcome["matching_jobs"] == 80
    results = outcome["results"]
    assert len(results) == 7
    scores = [r["match_score"] for r in results]
    assert scores == sorted(scores, reverse=True) and all(0 <= s <= 1 for s in scores)
    first = results[0]
    for key in ["job_id", "job_title", "company_name", "location", "work_mode", "experience_level", "employment_type",
                "required_skills", "matching_skills", "missing_skills", "extra_skills", "explanation", "source",
                "source_url", "attribution", "description_excerpt", "semantic_score", "skills_score",
                "compatibility_score", "raw_similarity", "match_score"]:
        assert key in first
    assert len(first["description_excerpt"]) <= 500 and len(first["explanation"]) > 20
    assert outcome["took_ms"] >= 0


def test_search_filters_reduce_matching_jobs_and_results(tmp_path):
    catalog = make_catalog(tmp_path)
    outcome = search_jobs(catalog, python_profile(), JobFilters(experience_levels=["Fresher"], work_modes=["Remote", "Hybrid"]))
    assert 0 < outcome["matching_jobs"] < 80
    assert all(r["experience_level"] == "Fresher" and r["work_mode"] in ("Remote", "Hybrid") for r in outcome["results"])


def test_search_with_impossible_filters_returns_no_results_not_an_error(tmp_path):
    outcome = search_jobs(make_catalog(tmp_path), python_profile(), JobFilters(roles=["Data Analyst"], work_modes=["Remote"], experience_levels=["Fresher"], location="Pune", include_remote=False))
    assert outcome["results"] == [] and outcome["matching_jobs"] == 0


def test_search_rejects_an_empty_profile(tmp_path):
    with pytest.raises(InvalidProfileError):
        search_jobs(make_catalog(tmp_path), CandidateProfile(), JobFilters())


def test_search_live_jobs_carry_their_source_and_link(tmp_path):
    catalog = make_catalog(tmp_path, with_live=True)
    outcome = search_jobs(catalog, python_profile(), JobFilters(), data_source="auto")
    assert outcome["data_source"] == "live" and outcome["catalog_jobs"] == 5
    for result in outcome["results"]:
        assert result["source"] in ("arbeitnow", "jobicy")
        assert result["source_url"].startswith("https://") and result["attribution"]


def test_search_surfaces_a_missing_model_as_an_embedding_error(tmp_path):
    def broken_loader():
        raise EmbeddingError("no model")

    catalog = JobCatalog(db_path=tmp_path / "x.db", model_loader=broken_loader)
    with pytest.raises(EmbeddingError):
        search_jobs(catalog, python_profile(), JobFilters())


# --- job detail, meta, evaluation, refresh ----------------------------------------------------------------------------

def test_get_job_returns_full_description_or_none(tmp_path):
    catalog = make_catalog(tmp_path)
    job = get_job(catalog, "DEMO-001")
    assert job["job_id"] == "DEMO-001" and len(job["job_description"]) > 100
    assert get_job(catalog, "NOPE-1") is None


def test_catalog_meta_describes_options_for_the_forms(tmp_path):
    meta = catalog_meta(make_catalog(tmp_path))
    assert meta["data_source"] == "demo" and meta["job_count"] == 80 and meta["live_available"] is False
    assert meta["experience_levels"] == config.EXPERIENCE_LEVELS
    assert meta["ranking_weights"] == config.RANKING_WEIGHTS
    assert "Chennai" in meta["filter_options"]["locations"]
    assert meta["model"] == config.MODEL_NAME


def test_evaluation_report_uses_the_demo_set_even_when_live_data_exists(tmp_path):
    catalog = make_catalog(tmp_path, with_live=True)
    report = evaluation_report(catalog)
    assert report["k"] == 5 and len(report["queries"]) == 9
    assert 0 <= report["mean_precision_hybrid"] <= 1 and 0 <= report["mean_precision_semantic_only"] <= 1
    assert "not a real-world benchmark" in report["note"]
    assert evaluation_report(catalog) is report  # cached


def test_refresh_service_reports_each_source(tmp_path):
    catalog = JobCatalog(db_path=tmp_path / "live.db", model_loader=FakeModel, http_get=fake_network)
    first = {r["source"]: r for r in refresh_live_jobs(catalog)}
    assert first["arbeitnow"]["status"] == "updated" and first["jobicy"]["kept"] == 2
    again = refresh_live_jobs(catalog)
    assert all(r["status"] == "skipped" for r in again)  # rate limit applies
    assert all(r["status"] == "updated" for r in refresh_live_jobs(catalog, force=True))


def test_results_say_when_skills_could_not_be_compared(tmp_path):
    catalog = make_catalog(tmp_path, with_live=True)
    results = {r["job_id"]: r for r in search_jobs(catalog, python_profile(), JobFilters())["results"]}
    skillless = [r for r in results.values() if not r["required_skills"]]
    assert skillless, "the Arbeitnow sample contains a posting with no listed skills"
    assert all(r["skills_comparable"] is False and "does not list specific skills" in r["explanation"] for r in skillless)
    assert all(r["skills_comparable"] is True for r in results.values() if r["required_skills"])
