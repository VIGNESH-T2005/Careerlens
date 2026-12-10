"""Tests for src/data_loader.py (Phase 1)."""

import pytest

from src import config
from src.data_loader import (
    DataValidationError,
    derive_job_role,
    load_jobs,
    normalize_experience,
    normalize_work_mode,
    parse_skills,
)

HEADER = ",".join(config.REQUIRED_COLUMNS)


def write_csv(tmp_path, *rows, header=HEADER, encoding="utf-8"):
    """Helper: write a small CSV file and return its path."""
    path = tmp_path / "jobs.csv"
    path.write_text("\n".join([header, *rows]) + "\n", encoding=encoding)
    return path


GOOD_ROW = 'J1,Python Developer,Acme,Builds APIs,"Python, SQL",Fresher,Chennai,Hybrid,Full-time'


# --- helper functions -------------------------------------------------------------

def test_parse_skills_splits_cleans_and_dedupes():
    assert parse_skills("Python, sql ; Git|python,  ") == ["Python", "sql", "Git"]


def test_parse_skills_handles_empty_values():
    assert parse_skills("") == []
    assert parse_skills(None) == []


def test_normalize_experience_variants():
    assert normalize_experience("Fresher") == "Fresher"
    assert normalize_experience("0\u20131 years") == "0-1 years"  # en dash
    assert normalize_experience("1-3 Years") == "1-3 years"
    assert normalize_experience("5-8 years") is None
    assert normalize_experience("") is None


def test_normalize_work_mode_variants():
    assert normalize_work_mode("On-site") == "Onsite"
    assert normalize_work_mode("HYBRID") == "Hybrid"
    assert normalize_work_mode("Work From Home") is None
    assert normalize_work_mode("wfh") == "Remote"


def test_derive_job_role_strips_seniority_and_intern():
    assert derive_job_role("Junior Python Developer") == "Python Developer"
    assert derive_job_role("Data Analyst Intern") == "Data Analyst"
    assert derive_job_role("Backend Developer") == "Backend Developer"


# --- loading the real dataset --------------------------------------------------------

def test_real_dataset_loads_cleanly():
    jobs, warnings = load_jobs(config.JOBS_CSV_PATH)
    assert 60 <= len(jobs) <= 100
    assert warnings == []
    assert jobs["job_id"].is_unique
    assert set(jobs["experience_level"]) <= set(config.EXPERIENCE_LEVELS)
    assert set(jobs["work_mode"]) <= set(config.WORK_MODES)
    assert all(len(skills) > 0 for skills in jobs["skills_list"])
    assert jobs["job_id"].str.startswith("DEMO-").all()  # clearly marked as sample data


# --- error handling -------------------------------------------------------------------

def test_missing_file_raises(tmp_path):
    with pytest.raises(DataValidationError, match="not found"):
        load_jobs(tmp_path / "nope.csv")


def test_empty_file_raises(tmp_path):
    path = tmp_path / "jobs.csv"
    path.write_text("")
    with pytest.raises(DataValidationError):
        load_jobs(path)


def test_missing_columns_raises(tmp_path):
    path = write_csv(tmp_path, "J1,Dev", header="job_id,job_title")
    with pytest.raises(DataValidationError, match="missing required columns"):
        load_jobs(path)


def test_header_only_file_raises(tmp_path):
    with pytest.raises(DataValidationError, match="No valid"):
        load_jobs(write_csv(tmp_path))


def test_bad_rows_are_dropped_with_warnings(tmp_path):
    path = write_csv(
        tmp_path,
        GOOD_ROW,
        'J2,,Acme,No title,"Python",Fresher,Chennai,Hybrid,Full-time',          # missing title
        'J1,Duplicate,Acme,Same id,"Python",Fresher,Chennai,Hybrid,Full-time',  # duplicate id
        'J3,Dev,Acme,Bad level,"Python",10 years,Chennai,Hybrid,Full-time',     # bad experience
        'J4,Dev,Acme,Bad mode,"Python",Fresher,Chennai,Space,Full-time',        # bad work mode
    )
    jobs, warnings = load_jobs(path)
    assert list(jobs["job_id"]) == ["J1"]
    # One warning each for: missing title, duplicate ID, and the two unrecognised values.
    assert len(warnings) == 3
    assert any("unrecognised" in w and "2 row" in w for w in warnings)


def test_optional_fields_are_filled_and_headers_normalised(tmp_path):
    header = "Job ID, Job Title ,Company Name,Job Description,Required Skills,Experience Level,Location,Work Mode,Employment Type"
    path = write_csv(tmp_path, "J1,Dev,,Does things,,0\u20131 years,,Remote,", header=header)
    jobs, warnings = load_jobs(path)
    row = jobs.iloc[0]
    assert row["company_name"] == config.DEFAULT_COMPANY
    assert row["location"] == config.DEFAULT_LOCATION
    assert row["experience_level"] == "0-1 years"
    assert row["skills_list"] == []
    assert warnings == []


def test_utf8_bom_is_handled(tmp_path):
    path = write_csv(tmp_path, GOOD_ROW, encoding="utf-8-sig")
    jobs, _ = load_jobs(path)
    assert list(jobs["job_id"]) == ["J1"]


# --- Day 1 upgrade: optional source columns and the 3+ years level -------------------------------------

def test_demo_data_gets_default_source_columns():
    jobs, _ = load_jobs(config.JOBS_CSV_PATH)
    assert (jobs["source"] == "demo").all()
    assert (jobs["source_url"] == "").all()
    assert jobs["attribution"].str.contains("demo", case=False).all()


def test_source_columns_are_kept_when_present(tmp_path):
    header = HEADER + ",source,source_url,posted_at,attribution"
    row = GOOD_ROW + ",Jobicy,https://jobicy.com/jobs/1,2026-12-09,Jobs courtesy of Jobicy"
    jobs, _ = load_jobs(write_csv(tmp_path, row, header=header))
    first = jobs.iloc[0]
    assert first["source"] == "jobicy" and first["source_url"] == "https://jobicy.com/jobs/1"
    assert first["attribution"] == "Jobs courtesy of Jobicy"


def test_three_plus_years_is_a_valid_level():
    assert normalize_experience("3+ years") == "3+ years"
    assert normalize_experience("3+") == "3+ years"
    assert "3+ years" in config.EXPERIENCE_LEVELS
