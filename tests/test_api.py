"""End-to-end tests of the HTTP API using FastAPI's TestClient.

These need `fastapi` and `httpx` (pip install -r requirements-dev.txt); without
them the whole module is skipped. A fake embedding model replaces MiniLM, so
the tests are fast and need no download.
"""

import json
from pathlib import Path

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")

from fastapi.testclient import TestClient  # noqa: E402

from backend.main import create_app  # noqa: E402
from backend.services import JobCatalog  # noqa: E402
from backend.settings import Settings  # noqa: E402
from tests.fakes import FakeModel  # noqa: E402

FIXTURES = Path(__file__).parent / "fixtures"
ARBEITNOW = json.loads((FIXTURES / "arbeitnow_sample.json").read_text(encoding="utf-8"))
JOBICY = json.loads((FIXTURES / "jobicy_sample.json").read_text(encoding="utf-8"))
ORIGIN = "http://localhost:5173"


def fake_network(url, params=None):
    if "arbeitnow" in url:
        return ARBEITNOW if params["page"] == 1 else {"data": [], "links": {}}
    return JOBICY


def make_client(tmp_path, admin_token="", model_loader=FakeModel):
    settings = Settings(admin_token=admin_token, db_path=tmp_path / "live.db", preload_model=True)
    catalog = JobCatalog(db_path=settings.db_path, model_loader=model_loader, http_get=fake_network)
    return TestClient(create_app(catalog, settings))


@pytest.fixture
def client(tmp_path):
    with make_client(tmp_path) as test_client:  # "with" runs the startup (model loading) code
        yield test_client


SEARCH = {"profile": {"skills": ["Python", "Docker"], "preferred_role": "Backend Developer", "search_query": "python backend apis"}}


def test_health_after_startup(client):
    body = client.get("/api/health").json()
    assert body["status"] == "ok" and body["model_loaded"] is True and body["startup_error"] == ""


def test_meta_lists_options_for_the_forms(client):
    body = client.get("/api/meta").json()
    assert body["data_source"] == "demo" and body["job_count"] == 80
    assert "Chennai" in body["filter_options"]["locations"]
    assert body["experience_levels"] == ["Fresher", "0-1 years", "1-3 years", "3+ years"]
    assert body["ranking_weights"] == {"semantic": 0.7, "skills": 0.2, "compatibility": 0.1}


def test_search_returns_ranked_jobs(client):
    response = client.post("/api/search", json={**SEARCH, "top_n": 6})
    assert response.status_code == 200
    body = response.json()
    assert len(body["results"]) == 6 and body["catalog_jobs"] == 80
    scores = [r["match_score"] for r in body["results"]]
    assert scores == sorted(scores, reverse=True)
    assert body["results"][0]["explanation"] and body["results"][0]["source"] == "demo"
    assert isinstance(body["results"][0]["skills_comparable"], bool)


def test_search_filters_work_together_with_ranking(client):
    body = client.post("/api/search", json={**SEARCH, "filters": {"experience_levels": ["Fresher"], "work_modes": ["Remote"]}}).json()
    assert body["matching_jobs"] < 80
    assert all(r["experience_level"] == "Fresher" and r["work_mode"] == "Remote" for r in body["results"])


def test_search_with_impossible_filters_returns_an_empty_list(client):
    payload = {**SEARCH, "profile": {**SEARCH["profile"], "location": "Pune"},
               "filters": {"include_remote": False, "roles": ["Data Analyst"], "work_modes": ["Remote"]}}
    response = client.post("/api/search", json=payload)
    assert response.status_code == 200 and response.json()["results"] == []


def test_empty_profile_is_a_422_with_a_helpful_message(client):
    response = client.post("/api/search", json={"profile": {}})
    assert response.status_code == 422 and "skills" in str(response.json()["detail"])


@pytest.mark.parametrize("bad", [
    {"profile": {"skills": ["Python"], "experience_level": "10 years"}},
    {"profile": {"skills": ["Python"], "work_preference": "Moon"}},
    {"profile": {"skills": ["Python"]}, "top_n": 0},
    {"profile": {"skills": ["Python"]}, "top_n": 500},
    {"profile": {"skills": ["Python"]}, "data_source": "elsewhere"},
    {"profile": {"skills": ["x" * 61]}},
    {"profile": {"introduction": "x" * 2001}},
])
def test_invalid_input_is_rejected_with_422(client, bad):
    assert client.post("/api/search", json=bad).status_code == 422


def test_skills_are_cleaned_before_searching(client):
    body = client.post("/api/search", json={"profile": {"skills": [" Python ", "python", "", "SQL"]}}).json()
    assert body["results"]  # accepted; duplicates and blanks do not break anything


def test_job_detail_and_404(client):
    job = client.get("/api/jobs/DEMO-001").json()
    assert job["job_id"] == "DEMO-001" and len(job["job_description"]) > 100
    assert client.get("/api/jobs/NOPE-1").status_code == 404


def test_requesting_live_data_before_any_refresh_is_a_503(client):
    response = client.get("/api/meta", params={"data_source": "live"})
    assert response.status_code == 503 and "refresh_jobs" in response.json()["detail"]


def test_evaluation_endpoint(client):
    body = client.get("/api/evaluation").json()
    assert body["k"] == 5 and len(body["queries"]) == 9 and "not a real-world benchmark" in body["note"]


def test_a_missing_model_gives_a_503_not_a_crash(tmp_path):
    def broken_loader():
        from src.embeddings import EmbeddingError
        raise EmbeddingError("model not available")

    with make_client(tmp_path, model_loader=broken_loader) as c:
        assert c.get("/api/health").json()["startup_error"] == "model not available"
        response = c.post("/api/search", json=SEARCH)
        assert response.status_code == 503 and "model not available" in response.json()["detail"]


def test_cors_allows_the_frontend_origin_only(client):
    allowed = client.options("/api/search", headers={"Origin": ORIGIN, "Access-Control-Request-Method": "POST"})
    assert allowed.headers.get("access-control-allow-origin") == ORIGIN
    blocked = client.options("/api/search", headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "POST"})
    assert "access-control-allow-origin" not in blocked.headers


# --- admin refresh and live data -----------------------------------------------------------------------

def test_admin_refresh_is_disabled_without_a_token(client):
    assert client.post("/api/admin/refresh").status_code == 404


def test_admin_refresh_requires_the_right_token(tmp_path):
    with make_client(tmp_path, admin_token="s3cret") as c:
        assert c.post("/api/admin/refresh").status_code == 403
        assert c.post("/api/admin/refresh", headers={"X-Admin-Token": "wrong"}).status_code == 403
        # A non-ASCII token must give 403, not a server error. The test client cannot encode such a
        # string itself, so send it as raw bytes, as a real client would.
        odd = {"X-Admin-Token": "wr\u00f6ng".encode("latin-1")}
        assert c.post("/api/admin/refresh", headers=odd).status_code == 403


def test_refresh_then_search_uses_live_jobs(tmp_path):
    with make_client(tmp_path, admin_token="s3cret") as c:
        refreshed = c.post("/api/admin/refresh", headers={"X-Admin-Token": "s3cret"})
        assert refreshed.status_code == 200
        assert {r["source"]: r["status"] for r in refreshed.json()} == {"arbeitnow": "updated", "jobicy": "updated"}
        meta = c.get("/api/meta").json()
        assert meta["data_source"] == "live" and meta["job_count"] == 5 and meta["live_available"] is True
        results = c.post("/api/search", json=SEARCH).json()["results"]
        assert results and all(r["source_url"].startswith("https://") for r in results)
        again = c.post("/api/admin/refresh", headers={"X-Admin-Token": "s3cret"}).json()
        assert all(r["status"] == "skipped" for r in again)  # rate-limited
