"""Tests for src/matcher.py and src/embeddings.py (Phase 2).

A tiny FakeModel replaces the real Sentence Transformers model so these tests
run instantly and offline. It turns words into hashed counts, so it only checks
the *plumbing* (scoring, ranking, validation). Whether the real model finds
semantically similar jobs is checked in the evaluation module (Phase 4).
"""

import numpy as np
import pytest

from src import config
from src.data_loader import load_jobs
from src.embeddings import build_job_text, embed_jobs, encode_texts
from tests.fakes import FakeModel
from src.matcher import (
    CandidateProfile,
    InvalidProfileError,
    JobFilters,
    apply_filters,
    build_candidate_text,
    calibrate_semantic,
    check_weights,
    compatibility_score,
    experience_compatibility,
    get_filter_options,
    normalize_skill,
    rank_jobs,
    recommend,
    score_jobs,
    skills_overlap,
    validate_profile,
    work_mode_compatibility,
)


@pytest.fixture(scope="module")
def jobs():
    return load_jobs()[0]


@pytest.fixture(scope="module")
def model():
    return FakeModel()


@pytest.fixture(scope="module")
def job_embeddings(jobs, model):
    return embed_jobs(model, jobs)


def python_profile(**overrides):
    values = dict(
        skills=["Python", "Flask", "SQL"],
        preferred_role="Python Developer",
        experience_level="Fresher",
        work_preference="Any",
    )
    values.update(overrides)
    return CandidateProfile(**values)


# --- configuration -------------------------------------------------------------------

def test_default_weights_are_valid_and_match_the_spec():
    check_weights(config.RANKING_WEIGHTS)
    assert config.RANKING_WEIGHTS == {"semantic": 0.70, "skills": 0.20, "compatibility": 0.10}


def test_bad_weights_are_rejected():
    with pytest.raises(ValueError):
        check_weights({"semantic": 0.5, "skills": 0.5, "compatibility": 0.5})  # sums to 1.5
    with pytest.raises(ValueError):
        check_weights({"semantic": 1.0})  # wrong keys
    with pytest.raises(ValueError):
        check_weights({"semantic": 1.2, "skills": -0.2, "compatibility": 0.0})  # negative


# --- text building ------------------------------------------------------------------------

def test_job_text_contains_title_skills_and_description(jobs):
    text = build_job_text(jobs.iloc[0].to_dict())
    assert jobs.iloc[0]["job_title"] in text
    assert jobs.iloc[0]["skills_list"][0] in text
    assert jobs.iloc[0]["job_description"][:30] in text


def test_candidate_text_includes_profile_parts():
    text = build_candidate_text(python_profile(search_query="I want to build APIs", introduction="Final-year student."))
    for expected in ["I want to build APIs.", "Python Developer", "Python, Flask, SQL", "Fresher", "Final-year student."]:
        assert expected in text


def test_encode_texts_returns_unit_vectors(model):
    vectors = encode_texts(model, ["python developer", "data analyst"])
    assert vectors.shape == (2, FakeModel.DIMS)
    assert np.allclose(np.linalg.norm(vectors, axis=1), 1.0, atol=1e-5)


# --- validation -----------------------------------------------------------------------------

def test_empty_profile_is_invalid():
    assert validate_profile(CandidateProfile())


def test_valid_profile_has_no_errors():
    assert validate_profile(python_profile()) == []
    assert validate_profile(CandidateProfile(search_query="react developer")) == []


def test_invalid_choices_are_reported():
    errors = validate_profile(python_profile(experience_level="10 years", work_preference="Moon"))
    assert len(errors) == 2


# --- score components --------------------------------------------------------------------------

def test_calibrate_semantic_is_clipped_to_0_1():
    assert calibrate_semantic(config.SEMANTIC_FLOOR) == 0.0
    assert calibrate_semantic(config.SEMANTIC_CEILING) == 1.0
    assert calibrate_semantic(-0.5) == 0.0
    assert calibrate_semantic(0.99) == 1.0


def test_skill_aliases_match():
    assert normalize_skill("  ReactJS ") == "react"
    assert normalize_skill("Postgres") == "postgresql"


def test_skills_overlap_matching_missing_extra():
    score, matching, missing, extra = skills_overlap(
        ["python", "ReactJS", "Photoshop"], ["Python", "React", "SQL", "Git"]
    )
    assert matching == ["Python", "React"]
    assert missing == ["SQL", "Git"]
    assert extra == ["Photoshop"]
    assert score == 0.5


def test_skills_overlap_handles_empty_lists():
    assert skills_overlap([], ["Python"])[0] == 0.0
    assert skills_overlap(["Python"], [])[0] == 0.0


def test_experience_compatibility():
    assert experience_compatibility("Fresher", "Fresher") == 1.0
    assert experience_compatibility("Fresher", "0-1 years") == 0.5
    assert experience_compatibility("Fresher", "1-3 years") == 0.0


def test_work_mode_compatibility():
    assert work_mode_compatibility("Any", "Onsite") == 1.0
    assert work_mode_compatibility("Remote", "Remote") == 1.0
    assert work_mode_compatibility("Remote", "Hybrid") == 0.5
    assert work_mode_compatibility("Remote", "Onsite") == 0.0


def test_compatibility_score_blends_both_parts():
    profile = python_profile(experience_level="Fresher", work_preference="Remote")
    # experience: same level (1.0); work mode: Remote vs Onsite (0.0) -> 0.5*1 + 0.5*0
    assert compatibility_score(profile, "Fresher", "Onsite") == pytest.approx(0.5)


# --- scoring and ranking ----------------------------------------------------------------------------

def test_score_jobs_follows_the_weighted_formula(jobs, model, job_embeddings):
    profile = python_profile(work_preference="Remote")
    candidate_vec = encode_texts(model, [build_candidate_text(profile)])[0]
    scored = score_jobs(profile, jobs, job_embeddings, candidate_vec)
    w = config.RANKING_WEIGHTS
    row = scored.iloc[5]
    expected = w["semantic"] * row["semantic_score"] + w["skills"] * row["skills_score"] + w["compatibility"] * row["compatibility_score"]
    assert row["match_score"] == pytest.approx(expected)
    assert scored["match_score"].between(0, 1).all()
    assert len(scored) == len(jobs)


def test_custom_weights_change_the_scores(jobs, model, job_embeddings):
    profile = python_profile()
    vec = encode_texts(model, [build_candidate_text(profile)])[0]
    default = score_jobs(profile, jobs, job_embeddings, vec)
    skills_only = score_jobs(profile, jobs, job_embeddings, vec, {"semantic": 0.0, "skills": 1.0, "compatibility": 0.0})
    assert not np.allclose(default["match_score"], skills_only["match_score"])
    assert np.allclose(skills_only["match_score"], skills_only["skills_score"])


def test_score_jobs_rejects_stale_embeddings(jobs, model, job_embeddings):
    profile = python_profile()
    vec = encode_texts(model, [build_candidate_text(profile)])[0]
    with pytest.raises(ValueError, match="out of date"):
        score_jobs(profile, jobs, job_embeddings[:-1], vec)


def test_recommend_returns_descending_scores_with_explanations(jobs, model, job_embeddings):
    results = recommend(python_profile(), jobs, job_embeddings, model, top_n=7)
    assert len(results) == 7
    assert results["match_score"].is_monotonic_decreasing
    assert results["explanation"].str.len().gt(20).all()
    for column in ["matching_skills", "missing_skills", "extra_skills", "match_score"]:
        assert column in results.columns


def test_recommend_puts_relevant_jobs_first(jobs, model, job_embeddings):
    results = recommend(python_profile(), jobs, job_embeddings, model, top_n=5)
    assert results["job_role"].isin(["Python Developer", "Software Engineer", "Backend Developer"]).any()
    assert "Python Developer" in set(results["job_role"])


def test_ranking_is_deterministic(jobs, model, job_embeddings):
    first = recommend(python_profile(), jobs, job_embeddings, model)
    second = recommend(python_profile(), jobs, job_embeddings, model)
    assert list(first["job_id"]) == list(second["job_id"])


def test_recommend_rejects_invalid_profile(jobs, model, job_embeddings):
    with pytest.raises(InvalidProfileError):
        recommend(CandidateProfile(), jobs, job_embeddings, model)


def test_rank_jobs_handles_empty_input(jobs, model, job_embeddings):
    profile = python_profile()
    vec = encode_texts(model, [build_candidate_text(profile)])[0]
    scored = score_jobs(profile, jobs, job_embeddings, vec)
    assert rank_jobs(profile, scored.iloc[0:0]).empty


def test_explanation_mentions_real_profile_and_job_data(jobs, model, job_embeddings):
    profile = python_profile(work_preference="Remote")
    top = recommend(profile, jobs, job_embeddings, model, top_n=1).iloc[0]
    assert top["experience_level"] in top["explanation"]
    assert any(skill in top["explanation"] for skill in top["matching_skills"])


# --- filters (Phase 3) -----------------------------------------------------------------------------------

@pytest.fixture(scope="module")
def scored(jobs, model, job_embeddings):
    profile = python_profile()
    vec = encode_texts(model, [build_candidate_text(profile)])[0]
    return score_jobs(profile, jobs, job_embeddings, vec)


def test_no_filters_keeps_everything(scored):
    assert len(apply_filters(scored, None)) == len(scored)
    assert len(apply_filters(scored, JobFilters())) == len(scored)
    assert len(apply_filters(scored, JobFilters(location="Any"))) == len(scored)


def test_each_filter_restricts_results(scored):
    by_level = apply_filters(scored, JobFilters(experience_levels=["Fresher"]))
    assert 0 < len(by_level) < len(scored) and set(by_level["experience_level"]) == {"Fresher"}

    by_mode = apply_filters(scored, JobFilters(work_modes=["Remote", "Hybrid"]))
    assert set(by_mode["work_mode"]) <= {"Remote", "Hybrid"}

    by_role = apply_filters(scored, JobFilters(roles=["Data Analyst"]))
    assert len(by_role) == 5 and set(by_role["job_role"]) == {"Data Analyst"}


def test_location_filter_can_include_or_exclude_remote(scored):
    with_remote = apply_filters(scored, JobFilters(location="Chennai", include_remote=True))
    without_remote = apply_filters(scored, JobFilters(location="chennai", include_remote=False))  # case-insensitive
    assert set(without_remote["location"]) == {"Chennai"}
    assert set(with_remote["location"]) <= {"Chennai", "Anywhere in India"}
    assert len(with_remote) > len(without_remote)


def test_filters_combine_with_and(scored):
    combined = apply_filters(
        scored, JobFilters(location="Chennai", include_remote=False, experience_levels=["Fresher"], work_modes=["Hybrid", "Onsite"])
    )
    assert (combined["location"] == "Chennai").all()
    assert (combined["experience_level"] == "Fresher").all()
    assert combined["work_mode"].isin(["Hybrid", "Onsite"]).all()


def test_filters_can_remove_everything(scored):
    nothing = apply_filters(scored, JobFilters(roles=["Data Analyst"], experience_levels=["Fresher"], work_modes=["Remote"], location="Pune", include_remote=False))
    assert nothing.empty


def test_filter_options_come_from_the_data(jobs):
    options = get_filter_options(jobs)
    assert "Anywhere in India" not in options["locations"]  # remote label is not a city
    # Only levels that actually occur in the data are offered (demo jobs have no "3+ years").
    assert options["experience_levels"] == [l for l in config.EXPERIENCE_LEVELS if l in set(jobs["experience_level"])]
    assert options["experience_levels"] == ["Fresher", "0-1 years", "1-3 years"]
    assert "Python Developer" in options["roles"] and "Junior Python Developer" not in options["roles"]


def test_recommend_applies_filters_before_ranking(jobs, model, job_embeddings):
    filters = JobFilters(experience_levels=["1-3 years"], work_modes=["Remote"])
    results = recommend(python_profile(), jobs, job_embeddings, model, top_n=10, filters=filters)
    assert not results.empty
    assert set(results["experience_level"]) == {"1-3 years"} and set(results["work_mode"]) == {"Remote"}
    assert results["match_score"].is_monotonic_decreasing


def test_recommend_with_impossible_filters_returns_empty(jobs, model, job_embeddings):
    filters = JobFilters(roles=["Data Analyst"], work_modes=["Remote"], experience_levels=["Fresher"], location="Pune", include_remote=False)
    assert recommend(python_profile(), jobs, job_embeddings, model, filters=filters).empty


def test_explanation_mentions_preferred_location(jobs, model, job_embeddings):
    profile = python_profile(location="Chennai")
    results = recommend(profile, jobs, job_embeddings, model, top_n=10, filters=JobFilters(location="Chennai", include_remote=False))
    assert results["explanation"].str.contains("Chennai").all()


# --- postings that list no skills (common in live data) ----------------------------------------------------

def _scored_with_one_skillless_job(jobs, model, job_embeddings):
    modified = jobs.copy()
    modified["skills_list"] = [[] if i == 0 else skills for i, skills in enumerate(jobs["skills_list"])]
    profile = python_profile(work_preference="Remote")
    vec = encode_texts(model, [build_candidate_text(profile)])[0]
    return profile, score_jobs(profile, modified, job_embeddings, vec)


def test_a_job_without_skills_is_scored_on_the_other_two_parts(jobs, model, job_embeddings):
    _, scored = _scored_with_one_skillless_job(jobs, model, job_embeddings)
    w = config.RANKING_WEIGHTS
    row = scored.iloc[0]
    assert bool(row["skills_comparable"]) is False and bool(scored.iloc[1]["skills_comparable"]) is True
    other = w["semantic"] + w["compatibility"]
    expected = (w["semantic"] * row["semantic_score"] + w["compatibility"] * row["compatibility_score"]) / other
    assert row["match_score"] == pytest.approx(expected)
    # ... which is never lower than scoring the missing skills part as zero would have been
    assert row["match_score"] >= w["semantic"] * row["semantic_score"] + w["compatibility"] * row["compatibility_score"]


def test_other_jobs_keep_the_normal_formula(jobs, model, job_embeddings):
    _, scored = _scored_with_one_skillless_job(jobs, model, job_embeddings)
    w = config.RANKING_WEIGHTS
    row = scored.iloc[3]
    expected = w["semantic"] * row["semantic_score"] + w["skills"] * row["skills_score"] + w["compatibility"] * row["compatibility_score"]
    assert row["match_score"] == pytest.approx(expected)


def test_explanation_does_not_claim_missing_skills_for_a_skillless_job(jobs, model, job_embeddings):
    from src.matcher import explain_match

    profile, scored = _scored_with_one_skillless_job(jobs, model, job_embeddings)
    text = explain_match(profile, scored.iloc[0])
    assert "does not list specific skills" in text
    assert "None of your listed skills" not in text and "Skills to build" not in text
