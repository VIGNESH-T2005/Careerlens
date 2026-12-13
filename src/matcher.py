"""Semantic search + hybrid ranking.

Final match score = 70% semantic similarity
                  + 20% skills overlap
                  + 10% experience / work-mode compatibility
(the weights live in config.RANKING_WEIGHTS).

The flow is:  recommend() -> score_jobs() -> rank_jobs()
Filters are applied to the output of score_jobs() before rank_jobs(), so they
work together with semantic search (the top N come from the filtered jobs).
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd
from sklearn.metrics.pairwise import cosine_similarity

from src import config
from src.embeddings import embed_query


class InvalidProfileError(ValueError):
    """Raised when the candidate profile cannot be used for a search."""


@dataclass
class CandidateProfile:
    """Everything the candidate enters in the sidebar form."""

    name: str = ""
    skills: list[str] = field(default_factory=list)
    preferred_role: str = ""
    experience_level: str = "Fresher"
    location: str = ""
    work_preference: str = "Any"
    introduction: str = ""
    search_query: str = ""  # e.g. "I want to build web apps with React"


# --- Validation -----------------------------------------------------------------------

def validate_profile(profile: CandidateProfile) -> list[str]:
    """Return a list of problems (an empty list means the profile is fine)."""
    errors = []
    has_content = any(
        [profile.skills, profile.preferred_role.strip(), profile.introduction.strip(), profile.search_query.strip()]
    )
    if not has_content:
        errors.append("Enter at least your skills, a preferred role, or a short introduction.")
    if profile.experience_level not in config.EXPERIENCE_LEVELS:
        errors.append(f"Experience level must be one of: {', '.join(config.EXPERIENCE_LEVELS)}.")
    if profile.work_preference not in config.CANDIDATE_WORK_PREFERENCES:
        errors.append(f"Work preference must be one of: {', '.join(config.CANDIDATE_WORK_PREFERENCES)}.")
    if len(profile.introduction) > config.MAX_INTRO_LENGTH:
        errors.append(f"The introduction is too long (maximum {config.MAX_INTRO_LENGTH} characters).")
    return errors


def check_weights(weights: dict[str, float]) -> None:
    """Raise ValueError unless the ranking weights are valid and add up to 1."""
    expected = set(config.RANKING_WEIGHTS)
    if set(weights) != expected:
        raise ValueError(f"Ranking weights must have exactly these keys: {sorted(expected)}")
    if any(w < 0 for w in weights.values()):
        raise ValueError("Ranking weights cannot be negative.")
    if abs(sum(weights.values()) - 1.0) > 1e-6:
        raise ValueError(f"Ranking weights must add up to 1.0 (got {sum(weights.values()):.3f}).")


# --- Candidate text -----------------------------------------------------------------------

def build_candidate_text(profile: CandidateProfile) -> str:
    """Write the candidate profile as a short paragraph for the embedding model."""
    parts = []
    if profile.search_query.strip():
        parts.append(profile.search_query.strip().rstrip(".") + ".")
    if profile.preferred_role.strip():
        parts.append(f"Looking for a {profile.preferred_role.strip()} job.")
    if profile.skills:
        parts.append(f"Skills: {', '.join(profile.skills)}.")
    parts.append(f"Experience level: {profile.experience_level}.")
    if profile.introduction.strip():
        parts.append(profile.introduction.strip())
    return " ".join(parts)


# --- The three score components -----------------------------------------------------------------

def calibrate_semantic(raw_similarity: np.ndarray | float):
    """Rescale raw cosine similarity from [FLOOR, CEILING] to [0, 1]."""
    span = config.SEMANTIC_CEILING - config.SEMANTIC_FLOOR
    return np.clip((np.asarray(raw_similarity) - config.SEMANTIC_FLOOR) / span, 0.0, 1.0)


def normalize_skill(skill: str) -> str:
    """Lower-case a skill and map common spellings to one name ("ReactJS" -> "react")."""
    key = " ".join(str(skill).lower().split())
    return config.SKILL_ALIASES.get(key, key)


def skills_overlap(candidate_skills: list[str], job_skills: list[str]):
    """Compare the candidate's skills with a job's required skills.

    Returns (score, matching, missing, extra):
      score    - share of the job's required skills the candidate has (0-1)
      matching - required skills the candidate has (job's spelling)
      missing  - required skills the candidate does not list
      extra    - candidate skills this job does not ask for
    """
    candidate_keys = {normalize_skill(s) for s in candidate_skills}
    job_keys = {normalize_skill(s) for s in job_skills}
    matching = [s for s in job_skills if normalize_skill(s) in candidate_keys]
    missing = [s for s in job_skills if normalize_skill(s) not in candidate_keys]
    extra = [s for s in candidate_skills if normalize_skill(s) not in job_keys]
    score = len(matching) / len(job_skills) if job_skills else 0.0
    return score, matching, missing, extra


def experience_compatibility(candidate_level: str, job_level: str) -> float:
    """1.0 for the same level, 0.5 for neighbouring levels, 0.0 otherwise."""
    levels = config.EXPERIENCE_LEVELS
    if candidate_level not in levels or job_level not in levels:
        return 0.5  # unknown: stay neutral
    distance = abs(levels.index(candidate_level) - levels.index(job_level))
    return {0: 1.0, 1: 0.5}.get(distance, 0.0)


def work_mode_compatibility(preference: str, job_mode: str) -> float:
    """1.0 if it fits, 0.5 if Hybrid is on either side, 0.0 for Onsite vs Remote."""
    if preference == "Any" or preference == job_mode:
        return 1.0
    if "Hybrid" in (preference, job_mode):
        return 0.5
    return 0.0


def compatibility_score(profile: CandidateProfile, job_level: str, job_mode: str) -> float:
    """Blend experience and work-mode fit (weights in config.COMPATIBILITY_WEIGHTS)."""
    w = config.COMPATIBILITY_WEIGHTS
    return (
        w["experience"] * experience_compatibility(profile.experience_level, job_level)
        + w["work_mode"] * work_mode_compatibility(profile.work_preference, job_mode)
    )


# --- Filters -------------------------------------------------------------------------------------------

@dataclass
class JobFilters:
    """Optional restrictions applied to scored jobs. Empty means "no restriction"."""

    location: str = ""  # a city; "" or "Any" means every location
    include_remote: bool = True  # when a city is chosen, also keep Remote jobs
    experience_levels: list[str] = field(default_factory=list)
    work_modes: list[str] = field(default_factory=list)
    roles: list[str] = field(default_factory=list)


def get_filter_options(jobs: pd.DataFrame) -> dict[str, list[str]]:
    """Collect the values shown in the sidebar dropdowns, straight from the data."""
    cities = jobs.loc[jobs["work_mode"] != "Remote", "location"]
    return {
        "locations": sorted(set(cities)),
        "experience_levels": [e for e in config.EXPERIENCE_LEVELS if e in set(jobs["experience_level"])],
        "work_modes": [m for m in config.WORK_MODES if m in set(jobs["work_mode"])],
        "roles": sorted(set(jobs["job_role"])),
    }


def apply_filters(scored: pd.DataFrame, filters: JobFilters | None) -> pd.DataFrame:
    """Keep only the jobs that pass every active filter (filters combine with AND)."""
    if filters is None:
        return scored
    mask = pd.Series(True, index=scored.index)

    location = (filters.location or "").strip()
    if location and location.lower() != "any":
        in_city = scored["location"].str.lower() == location.lower()
        if filters.include_remote:
            in_city = in_city | (scored["work_mode"] == "Remote")
        mask &= in_city
    if filters.experience_levels:
        mask &= scored["experience_level"].isin(filters.experience_levels)
    if filters.work_modes:
        mask &= scored["work_mode"].isin(filters.work_modes)
    if filters.roles:
        mask &= scored["job_role"].isin(filters.roles)
    return scored[mask]


# --- Scoring and ranking ------------------------------------------------------------------------

def score_jobs(
    profile: CandidateProfile,
    jobs: pd.DataFrame,
    job_embeddings: np.ndarray,
    candidate_embedding: np.ndarray,
    weights: dict[str, float] | None = None,
) -> pd.DataFrame:
    """Score every job. Returns a copy of `jobs` with the score columns added.

    Added columns: raw_similarity, semantic_score, skills_score,
    compatibility_score, match_score, skills_comparable, matching_skills, missing_skills, extra_skills.
    """
    weights = weights or config.RANKING_WEIGHTS
    check_weights(weights)
    if len(jobs) != job_embeddings.shape[0]:
        raise ValueError(
            f"{len(jobs)} jobs but {job_embeddings.shape[0]} embeddings: "
            "the embeddings are out of date for this job list."
        )

    # Step 1: semantic similarity (cosine between candidate and every job).
    raw = cosine_similarity(candidate_embedding.reshape(1, -1), job_embeddings)[0]
    semantic = calibrate_semantic(raw)

    # Steps 2 and 3: skills overlap and compatibility, one job at a time.
    skills_scores, matching, missing, extra, compat, comparable = [], [], [], [], [], []
    for job in jobs.to_dict("records"):
        score, m, mi, ex = skills_overlap(profile.skills, job["skills_list"])
        comparable.append(bool(job["skills_list"]))
        skills_scores.append(score)
        matching.append(m)
        missing.append(mi)
        extra.append(ex)
        compat.append(compatibility_score(profile, job["experience_level"], job["work_mode"]))

    scored = jobs.copy()
    scored["raw_similarity"] = raw
    scored["semantic_score"] = semantic
    scored["skills_score"] = skills_scores
    scored["compatibility_score"] = compat
    has_skills = np.array(comparable, dtype=bool)
    full_score = (
        weights["semantic"] * scored["semantic_score"]
        + weights["skills"] * scored["skills_score"]
        + weights["compatibility"] * scored["compatibility_score"]
    )
    # A posting that lists no skills cannot be compared on skills. Scoring that part as 0 would
    # unfairly punish it, so the skills weight is shared out over the other two parts instead.
    other_weight = weights["semantic"] + weights["compatibility"]
    if other_weight > 0:
        without_skills = (
            weights["semantic"] * scored["semantic_score"] + weights["compatibility"] * scored["compatibility_score"]
        ) / other_weight
    else:
        without_skills = full_score * 0.0
    scored["match_score"] = np.where(has_skills, full_score, without_skills)
    scored["skills_comparable"] = has_skills
    scored["matching_skills"] = matching
    scored["missing_skills"] = missing
    scored["extra_skills"] = extra
    return scored


def explain_match(profile: CandidateProfile, job) -> str:
    """Write a short, rule-based explanation using only the profile and job data."""
    parts = []

    semantic = job["semantic_score"]
    if semantic >= config.STRONG_SEMANTIC:
        parts.append("The job description is a strong match for what you described.")
    elif semantic >= config.GOOD_SEMANTIC:
        parts.append("The job description is a good match for what you described.")
    else:
        parts.append("The job description is only a partial match for what you described.")

    role = profile.preferred_role.strip().lower()
    if role and (role in job["job_title"].lower() or role in job["job_role"].lower()):
        parts.append(f"The title matches your preferred role ({profile.preferred_role.strip()}).")

    preferred_city = profile.location.strip()
    if preferred_city and preferred_city.lower() != "any":
        if job["location"].lower() == preferred_city.lower():
            parts.append(f"It is based in {job['location']}, your preferred location.")
        elif job["work_mode"] == "Remote":
            parts.append("It is remote, so it can be done from your preferred location.")

    total = len(job["skills_list"])
    matched = job["matching_skills"]
    if total == 0:
        parts.append("The posting does not list specific skills, so skills could not be compared.")
    elif matched:
        shown = ", ".join(matched[:5])
        parts.append(f"You already have {len(matched)} of {total} required skills ({shown}).")
    else:
        parts.append("None of your listed skills match the required skills yet.")
    if job["missing_skills"]:
        parts.append(f"Skills to build: {', '.join(job['missing_skills'][:4])}.")

    fit = experience_compatibility(profile.experience_level, job["experience_level"])
    if fit == 1.0:
        parts.append(f"The experience requirement ({job['experience_level']}) matches your level.")
    elif fit == 0.5:
        parts.append(f"It asks for {job['experience_level']}, which is close to your level.")
    else:
        parts.append(f"It asks for {job['experience_level']}, which is different from your level.")

    if profile.work_preference != "Any":
        mode_fit = work_mode_compatibility(profile.work_preference, job["work_mode"])
        if mode_fit == 1.0:
            parts.append(f"{job['work_mode']} work matches your preference.")
        elif mode_fit == 0.5:
            parts.append(f"{job['work_mode']} work is partly compatible with your {profile.work_preference} preference.")
        else:
            parts.append(f"It is {job['work_mode']}, but you prefer {profile.work_preference}.")

    return " ".join(parts)


def rank_jobs(
    profile: CandidateProfile, scored: pd.DataFrame, top_n: int = config.DEFAULT_TOP_N
) -> pd.DataFrame:
    """Sort scored jobs from best to worst, keep the top N and add explanations.

    Ties are broken by job ID so results are always in the same order.
    """
    if scored.empty:
        return scored.assign(explanation=pd.Series(dtype=str))
    ranked = scored.sort_values(["match_score", "job_id"], ascending=[False, True]).head(max(top_n, 0))
    ranked = ranked.reset_index(drop=True)
    ranked["explanation"] = [explain_match(profile, job) for job in ranked.to_dict("records")]
    return ranked


def recommend(
    profile: CandidateProfile,
    jobs: pd.DataFrame,
    job_embeddings: np.ndarray,
    model,
    top_n: int = config.DEFAULT_TOP_N,
    weights: dict[str, float] | None = None,
    filters: JobFilters | None = None,
) -> pd.DataFrame:
    """Full pipeline: validate -> embed the candidate -> score -> filter -> rank.

    Job embeddings are passed in (computed once elsewhere), so only the short
    candidate text is embedded on each search.
    """
    errors = validate_profile(profile)
    if errors:
        raise InvalidProfileError(" ".join(errors))
    candidate_embedding = embed_query(model, build_candidate_text(profile))
    scored = score_jobs(profile, jobs, job_embeddings, candidate_embedding, weights)
    return rank_jobs(profile, apply_filters(scored, filters), top_n)
