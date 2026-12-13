"""Tests for backend/schemas.py (needs pydantic; skipped if it is not installed)."""

import typing

import pytest

pytest.importorskip("pydantic")

from pydantic import ValidationError  # noqa: E402

from backend import schemas  # noqa: E402
from src import config  # noqa: E402


def test_literals_match_the_core_configuration():
    assert list(typing.get_args(schemas.ExperienceLevel)) == config.EXPERIENCE_LEVELS
    assert list(typing.get_args(schemas.WorkPreference)) == config.CANDIDATE_WORK_PREFERENCES
    assert list(typing.get_args(schemas.WorkMode)) == config.WORK_MODES


def test_profile_defaults_and_skill_cleaning():
    profile = schemas.ProfileIn(skills=[" Python ", "python", "", "SQL"])
    assert profile.skills == ["Python", "SQL"]
    assert profile.experience_level == "Fresher" and profile.work_preference == "Any"


def test_search_request_defaults():
    request = schemas.SearchRequest(profile={})
    assert request.top_n == 10 and request.data_source == "auto" and request.filters.include_remote is True


@pytest.mark.parametrize("bad", [{"top_n": 0}, {"top_n": 26}, {"data_source": "x"}, {"profile": {"experience_level": "10 years"}}])
def test_bad_values_raise(bad):
    with pytest.raises(ValidationError):
        schemas.SearchRequest(**{"profile": {}, **bad})
