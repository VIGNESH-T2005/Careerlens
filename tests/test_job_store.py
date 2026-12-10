"""Tests for src/job_store.py (SQLite storage and refresh)."""

import json
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from src import config
from src.job_sources import SourceError
from src.job_store import (
    connect,
    count_jobs,
    delete_stale,
    get_meta,
    last_refresh_time,
    load_live_jobs,
    refresh_jobs,
    set_meta,
    upsert_jobs,
)

FIXTURES = Path(__file__).parent / "fixtures"
ARBEITNOW = json.loads((FIXTURES / "arbeitnow_sample.json").read_text(encoding="utf-8"))
JOBICY = json.loads((FIXTURES / "jobicy_sample.json").read_text(encoding="utf-8"))
NO_SLEEP = lambda seconds: None
T0 = datetime(2026, 12, 10, 8, 0, tzinfo=timezone.utc)


def fake_network(url, params=None):
    """Stands in for the internet: returns the fixtures for each feed."""
    if "arbeitnow" in url:
        return ARBEITNOW if params["page"] == 1 else {"data": [], "links": {}}
    return JOBICY


def sample_job(job_id="x-1", **overrides):
    job = {
        "job_id": job_id, "job_title": "Python Developer", "company_name": "Acme", "job_description": "Builds APIs",
        "required_skills": "Python, SQL", "experience_level": "0-1 years", "location": "Berlin",
        "work_mode": "Remote", "employment_type": "Full-time", "source": "jobicy",
        "source_url": "https://jobicy.com/jobs/1", "posted_at": "2026-12-09T10:00:00+00:00", "attribution": "",
    }
    job.update(overrides)
    return job


@pytest.fixture
def conn():
    connection = connect(":memory:")
    yield connection
    connection.close()


# --- storage ---------------------------------------------------------------------------------------

def test_upsert_inserts_then_updates(conn):
    assert upsert_jobs(conn, [sample_job("a"), sample_job("b")], T0) == (2, 0)
    assert upsert_jobs(conn, [sample_job("a", job_title="Senior Python Developer"), sample_job("c")], T0) == (1, 1)
    assert count_jobs(conn) == 3
    title = conn.execute("SELECT job_title FROM jobs WHERE job_id = 'a'").fetchone()[0]
    assert title == "Senior Python Developer"


def test_upsert_with_nothing_to_store(conn):
    assert upsert_jobs(conn, []) == (0, 0)


def test_delete_stale_removes_only_unseen_jobs(conn):
    upsert_jobs(conn, [sample_job("old")], T0 - timedelta(days=20))
    upsert_jobs(conn, [sample_job("new")], T0 - timedelta(days=1))
    assert delete_stale(conn, days=14, now=T0) == 1
    assert [r[0] for r in conn.execute("SELECT job_id FROM jobs")] == ["new"]


def test_meta_roundtrip(conn):
    assert get_meta(conn, "k") is None
    set_meta(conn, "k", "1")
    set_meta(conn, "k", "2")
    assert get_meta(conn, "k") == "2"


# --- loading back into the app format ----------------------------------------------------------------

def test_load_live_jobs_returns_validated_dataframe(tmp_path):
    db = tmp_path / "jobs.db"
    with closing(connect(db)) as c:
        upsert_jobs(c, [sample_job("a"), sample_job("b", required_skills="Docker; AWS")], T0)
    jobs, warnings = load_live_jobs(db)
    assert warnings == [] and len(jobs) == 2
    assert {"skills_list", "job_role", "source", "source_url", "posted_at", "attribution"} <= set(jobs.columns)
    assert jobs.loc[jobs["job_id"] == "b", "skills_list"].iloc[0] == ["Docker", "AWS"]
    assert (jobs["source"] == "jobicy").all()


def test_load_live_jobs_returns_none_when_there_is_nothing(tmp_path):
    assert load_live_jobs(tmp_path / "missing.db") is None
    with closing(connect(tmp_path / "empty.db")):
        pass
    assert load_live_jobs(tmp_path / "empty.db") is None


def test_load_live_jobs_survives_a_corrupt_file(tmp_path):
    bad = tmp_path / "bad.db"
    bad.write_text("this is not a database")
    assert load_live_jobs(bad) is None


# --- refresh ---------------------------------------------------------------------------------------------------

def test_refresh_stores_english_tech_jobs_from_both_sources(conn):
    results = refresh_jobs(conn, http_get=fake_network, now=T0, sleep=NO_SLEEP)
    by_source = {r.source: r for r in results}
    assert by_source["arbeitnow"].status == "updated" and by_source["arbeitnow"].kept == 3
    assert by_source["jobicy"].status == "updated" and by_source["jobicy"].kept == 2
    assert count_jobs(conn) == 5
    assert get_meta(conn, "last_refresh_arbeitnow") == T0.isoformat()


def test_refresh_is_rate_limited_to_once_per_hour(conn):
    refresh_jobs(conn, http_get=fake_network, now=T0, sleep=NO_SLEEP)

    def must_not_be_called(url, params=None):
        raise AssertionError("the network was used again too soon")

    soon = refresh_jobs(conn, http_get=must_not_be_called, now=T0 + timedelta(minutes=30), sleep=NO_SLEEP)
    assert all(r.status == "skipped" for r in soon)
    later = refresh_jobs(conn, http_get=fake_network, now=T0 + timedelta(minutes=61), sleep=NO_SLEEP)
    assert all(r.status == "updated" for r in later)
    assert count_jobs(conn) == 5  # same jobs again: updated, not duplicated


def test_force_overrides_the_rate_limit(conn):
    refresh_jobs(conn, http_get=fake_network, now=T0, sleep=NO_SLEEP)
    forced = refresh_jobs(conn, http_get=fake_network, now=T0 + timedelta(minutes=1), force=True, sleep=NO_SLEEP)
    assert all(r.status == "updated" for r in forced)


def test_one_failing_source_does_not_stop_the_other(conn):
    def flaky(url, params=None):
        if "jobicy" in url:
            raise SourceError("HTTP 503 from jobicy")
        return fake_network(url, params)

    results = {r.source: r for r in refresh_jobs(conn, http_get=flaky, now=T0, sleep=NO_SLEEP)}
    assert results["jobicy"].status == "error" and "503" in results["jobicy"].message
    assert results["arbeitnow"].status == "updated"
    assert get_meta(conn, "last_refresh_jobicy") is None  # a failed refresh is not recorded, so it retries
    assert count_jobs(conn) == 3


def test_refresh_removes_stale_jobs(conn):
    upsert_jobs(conn, [sample_job("ancient")], T0 - timedelta(days=config.STALE_AFTER_DAYS + 1))
    refresh_jobs(conn, ["jobicy"], http_get=fake_network, now=T0, sleep=NO_SLEEP)
    ids = {r[0] for r in conn.execute("SELECT job_id FROM jobs")}
    assert "ancient" not in ids and "jobicy-900001" in ids


def test_last_refresh_time(tmp_path):
    db = tmp_path / "jobs.db"
    assert last_refresh_time(db) == ""
    with closing(connect(db)) as c:
        refresh_jobs(c, http_get=fake_network, now=T0, sleep=NO_SLEEP)
    assert last_refresh_time(db) == T0.isoformat()
