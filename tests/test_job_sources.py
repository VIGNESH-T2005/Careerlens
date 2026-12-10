"""Tests for src/job_sources.py (live job ingestion). Everything runs offline on fixtures."""

import json
from pathlib import Path

import pytest

from src import config
from src.job_sources import (
    SourceError,
    fetch_and_process,
    fetch_arbeitnow,
    fetch_jobicy,
    html_to_text,
    infer_employment_type,
    infer_experience,
    infer_work_mode,
    is_tech_job,
    looks_english,
    normalize_arbeitnow,
    normalize_jobicy,
    process_raw,
    safe_http_url,
)

FIXTURES = Path(__file__).parent / "fixtures"


def load_fixture(name):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


ARBEITNOW = load_fixture("arbeitnow_sample.json")
JOBICY = load_fixture("jobicy_sample.json")
NO_SLEEP = lambda seconds: None


# --- text helpers ------------------------------------------------------------------------------

def test_html_to_text_strips_tags_scripts_and_footer():
    html = "<h2>Role</h2><p>Build <b>APIs</b> &amp; tools.</p><script>alert(1)</script><ul><li>Python</li></ul>"
    html += '<p>Find <a href="https://www.arbeitnow.com">Jobs in Germany</a> on Arbeitnow</a>'
    text = html_to_text(html)
    assert text == "Role\nBuild APIs & tools.\nPython"
    assert "alert" not in text and "Arbeitnow" not in text


def test_html_to_text_handles_empty_and_long_input():
    assert html_to_text("") == "" and html_to_text(None) == ""
    assert len(html_to_text("<p>" + "word " * 5000 + "</p>", max_chars=100)) <= 100


def test_looks_english():
    english = "We are looking for a developer to join our team. You will build tools and work with the team on the platform."
    german = "Wir suchen eine Fachkraft, die unser Team bei der Arbeit unterstützt. Sie haben eine Ausbildung und bringen Erfahrung mit."
    assert looks_english(english)
    assert not looks_english(german)
    assert not looks_english("too short")
    assert not looks_english("")


def test_is_tech_job():
    assert is_tech_job("Senior Python Developer")
    assert is_tech_job("Forward Deployed Engineer (AI)")
    assert is_tech_job("Something", tags=["IT Security"])
    assert not is_tech_job("Sales Engineer")
    assert not is_tech_job("SEO Specialist")
    assert not is_tech_job("Customer Success Manager", tags=["Customer Service"])
    assert is_tech_job("Specialist", description="You will use Python, Docker, AWS and PostgreSQL daily.")


def test_infer_experience():
    assert infer_experience("Software Engineering Intern") == "Fresher"
    assert infer_experience("Senior Data Scientist") == "3+ years"
    assert infer_experience("Junior Developer") == "0-1 years"
    assert infer_experience("Developer", source_level="Senior") == "3+ years"
    assert infer_experience("Developer", source_level="Any", description="You need 5+ years of experience") == "3+ years"
    assert infer_experience("Developer", description="At least 2 years of experience") == "1-3 years"
    assert infer_experience("Developer", description="Founded 30 years ago; 1 year of experience needed") == "0-1 years"
    assert infer_experience("Developer", job_types=["berufseinstieg"]) == "0-1 years"
    assert infer_experience("Developer") == "1-3 years"  # default when there is no signal


def test_infer_employment_type_and_work_mode():
    assert infer_employment_type(["Internship (praktikum)", "internship"]) == "Internship"
    assert infer_employment_type(["Unbefristeter arbeitsvertrag"]) == "Full-time"
    assert infer_employment_type(["Befristeter arbeitsvertrag"]) == "Contract"
    assert infer_employment_type(["Part-time"]) == "Part-time"
    assert infer_employment_type([]) == config.DEFAULT_EMPLOYMENT_TYPE
    assert infer_work_mode(True, "") == "Remote"
    assert infer_work_mode(False, "This is a hybrid role") == "Hybrid"
    assert infer_work_mode(False, "In our office") == "Onsite"


def test_safe_http_url():
    assert safe_http_url("https://jobicy.com/jobs/1") == "https://jobicy.com/jobs/1"
    assert safe_http_url("javascript:alert(1)") == ""
    assert safe_http_url("ftp://example.com/x") == ""
    assert safe_http_url(None) == ""


# --- normalisers ----------------------------------------------------------------------------------------

def test_normalize_arbeitnow_maps_the_real_record_shape():
    raw = next(r for r in ARBEITNOW["data"] if r["slug"].startswith("forward-deployed"))
    job = normalize_arbeitnow(raw)
    assert job["job_id"] == "arbeitnow-" + raw["slug"]
    assert job["source"] == "arbeitnow" and job["source_url"] == raw["url"]
    assert job["location"] == "Berlin" and job["work_mode"] == "Onsite"
    assert job["experience_level"] == "3+ years" and job["employment_type"] == "Full-time"
    assert job["posted_at"].startswith("2026-12-")
    assert "<" not in job["job_description"]  # HTML removed
    assert "Arbeitnow" in job["attribution"]


def test_normalize_arbeitnow_remote_flag():
    raw = next(r for r in ARBEITNOW["data"] if r["slug"].startswith("backend-developer"))
    job = normalize_arbeitnow(raw)
    assert job["work_mode"] == "Remote"
    assert job["required_skills"].split(", ")[:3] == ["Python", "REST APIs", "Django"]


def test_normalize_rejects_malformed_records():
    assert normalize_arbeitnow({"slug": "x", "company_name": "A"}) is None
    assert normalize_arbeitnow("not a dict") is None
    assert normalize_jobicy({"id": 1}) is None
    unsafe = next(r for r in JOBICY["jobs"] if r["id"] == 900004)
    assert normalize_jobicy(unsafe) is None  # javascript: link is refused


def test_normalize_jobicy_maps_documented_fields():
    job = normalize_jobicy(JOBICY["jobs"][0])
    assert job["job_id"] == "jobicy-900001"
    assert job["work_mode"] == "Remote" and job["location"] == "Anywhere"
    assert job["experience_level"] == "3+ years"
    assert job["required_skills"] == "Python, FastAPI, PostgreSQL, Docker, AWS"
    assert "<" not in job["job_description"] and "alert" not in job["job_description"]
    assert job["source_url"] == "https://jobicy.com/jobs/900001-senior-backend-engineer"


# --- processing ----------------------------------------------------------------------------------------------

def test_process_arbeitnow_keeps_only_english_tech_jobs():
    jobs, stats = process_raw("arbeitnow", ARBEITNOW["data"])
    assert stats.fetched == 9 and stats.kept == 3
    assert (stats.not_english, stats.not_tech, stats.duplicates, stats.malformed) == (3, 1, 1, 1)
    titles = {j["job_title"] for j in jobs}
    assert "Tech Lead (m/w/d) Mobility Startup" not in titles  # German text
    assert "Data Security Expert (m/w/d)" in titles
    assert all("_tags" not in j for j in jobs)


def test_process_jobicy_drops_non_tech_and_unsafe_records():
    jobs, stats = process_raw("jobicy", JOBICY["jobs"])
    assert [j["job_id"] for j in jobs] == ["jobicy-900001", "jobicy-900002"]
    assert stats.not_tech == 1 and stats.malformed == 1


# --- fetching (with a fake network) -----------------------------------------------------------------------------

def test_fetch_arbeitnow_follows_pages_and_stops_when_empty():
    calls = []

    def fake_get(url, params=None):
        calls.append(params["page"])
        return ARBEITNOW if params["page"] == 1 else {"data": [], "links": {}}

    records = fetch_arbeitnow(fake_get, pages=5, sleep=NO_SLEEP)
    assert calls == [1, 2] and len(records) == len(ARBEITNOW["data"])


def test_fetch_arbeitnow_rejects_unexpected_response():
    with pytest.raises(SourceError):
        fetch_arbeitnow(lambda url, params=None: {"oops": True}, pages=1, sleep=NO_SLEEP)


def test_fetch_jobicy_queries_each_industry_and_follows_cursor():
    seen = []

    def fake_get(url, params=None):
        seen.append(dict(params))
        if params["industry"] == "engineering" and "cursor" not in params:
            return {"success": True, "jobs": JOBICY["jobs"][:1], "hasMore": True, "nextCursor": "abc"}
        return {"success": True, "jobs": JOBICY["jobs"][1:2], "hasMore": False, "nextCursor": None}

    records = fetch_jobicy(fake_get, industries=["engineering", "data-science"], sleep=NO_SLEEP)
    assert len(records) == 3
    assert seen[1]["cursor"] == "abc"  # second request continued from the cursor
    assert [s["industry"] for s in seen] == ["engineering", "engineering", "data-science"]
    assert all(s["count"] == 100 for s in seen)


def test_fetch_jobicy_reports_api_errors():
    with pytest.raises(SourceError, match="rate limited"):
        fetch_jobicy(lambda url, params=None: {"success": False, "error": "rate limited"}, sleep=NO_SLEEP)


def test_fetch_and_process_rejects_unknown_source():
    with pytest.raises(SourceError, match="Unknown"):
        fetch_and_process("nope")
