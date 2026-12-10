"""Central configuration for CareerLens.

Keeping paths, column names and allowed values in one place means the rest of
the code never hard-codes them. Phase 2 will add the model name and the
ranking weights here as well.
"""

from pathlib import Path

# --- Paths -------------------------------------------------------------------
PROJECT_ROOT = Path(__file__).resolve().parent.parent
JOBS_CSV_PATH = PROJECT_ROOT / "data" / "jobs.csv"

# --- Job dataset schema --------------------------------------------------------
# Every column that must exist in jobs.csv (names are lower-case snake_case).
REQUIRED_COLUMNS = [
    "job_id",
    "job_title",
    "company_name",
    "job_description",
    "required_skills",
    "experience_level",
    "location",
    "work_mode",
    "employment_type",
]

# Rows missing one of these cannot be used at all and are dropped.
MUST_HAVE_VALUES = ["job_id", "job_title", "job_description"]

# Text used when an optional field is empty.
DEFAULT_COMPANY = "Not specified"
DEFAULT_LOCATION = "Not specified"
DEFAULT_EMPLOYMENT_TYPE = "Not specified"

# --- Allowed values ----------------------------------------------------------------
EXPERIENCE_LEVELS = ["Fresher", "0-1 years", "1-3 years", "3+ years"]
WORK_MODES = ["Onsite", "Hybrid", "Remote"]
CANDIDATE_WORK_PREFERENCES = WORK_MODES + ["Any"]

# --- Phase 2: embeddings and ranking -----------------------------------------------------
MODEL_NAME = "sentence-transformers/all-MiniLM-L6-v2"

# Hybrid ranking weights. They must add up to 1.0 (checked in matcher.check_weights).
RANKING_WEIGHTS = {
    "semantic": 0.70,       # meaning-based similarity (embeddings + cosine)
    "skills": 0.20,         # share of the job's required skills the candidate has
    "compatibility": 0.10,  # experience level + work-mode fit
}

# Inside the 10% "compatibility" part: how much each sub-score counts.
COMPATIBILITY_WEIGHTS = {"experience": 0.5, "work_mode": 0.5}

# MiniLM cosine scores for a good match are usually around 0.4-0.7, not 1.0.
# We rescale raw cosine from [FLOOR, CEILING] to [0, 1] so match scores are readable.
# These two numbers are starting guesses: print the raw scores and tune them.
SEMANTIC_FLOOR = 0.10
SEMANTIC_CEILING = 0.70

# Wording thresholds for the "why recommended" text (on the rescaled 0-1 semantic score).
STRONG_SEMANTIC = 0.65
GOOD_SEMANTIC = 0.40

DEFAULT_TOP_N = 10
MAX_INTRO_LENGTH = 2000

# Common spellings mapped to one standard name, so "ReactJS" matches "React".
SKILL_ALIASES = {
    "js": "javascript",
    "reactjs": "react",
    "react.js": "react",
    "node": "node.js",
    "nodejs": "node.js",
    "ts": "typescript",
    "py": "python",
    "postgres": "postgresql",
    "ml": "machine learning",
    "sklearn": "scikit-learn",
    "scikit learn": "scikit-learn",
    "powerbi": "power bi",
    "k8s": "kubernetes",
    "ci cd": "ci/cd",
    "tailwind": "tailwind css",
    "springboot": "spring boot",
    "spring": "spring boot",
    "nlp": "nlp",
}

# --- Phase 4: evaluation ---------------------------------------------------------------------
EVAL_QUERIES_PATH = PROJECT_ROOT / "data" / "eval_queries.json"
EVAL_K = 5  # Precision@5

# Used to compare the full hybrid ranking against semantic similarity alone.
SEMANTIC_ONLY_WEIGHTS = {"semantic": 1.0, "skills": 0.0, "compatibility": 0.0}

# --- Day 1 upgrade: live job data ----------------------------------------------------------
DB_PATH = PROJECT_ROOT / "data" / "careerlens.db"  # SQLite file, created by scripts/refresh_jobs.py

# Extra columns kept when present (live jobs carry a source and a link back to the original).
OPTIONAL_COLUMNS = ["source", "source_url", "posted_at", "attribution"]
DEFAULT_SOURCE = "demo"

LIVE_SOURCES = ["arbeitnow", "jobicy"]
SOURCE_NAMES = {"demo": "Demo", "arbeitnow": "Arbeitnow", "jobicy": "Jobicy"}
SOURCE_ATTRIBUTION = {
    "demo": "Sample demo listing, not a real job opening.",
    "arbeitnow": "Job via Arbeitnow (https://www.arbeitnow.com)",
    "jobicy": "Jobs courtesy of Jobicy (https://jobicy.com)",
}

# Public, keyless job feeds (checked against each provider's own documentation).
ARBEITNOW_URL = "https://www.arbeitnow.com/api/job-board-api"
ARBEITNOW_PAGES = 3  # pages per refresh; be polite
JOBICY_URL = "https://jobicy.com/api/jobs"
JOBICY_INDUSTRIES = ["engineering", "data-science"]
JOBICY_MAX_PAGES = 2

# Jobicy asks that automated syncs run at most once per hour; we apply the same
# minimum gap to every source.
REFRESH_MIN_INTERVAL_SECONDS = 3600
STALE_AFTER_DAYS = 14  # jobs not seen in any refresh for this long are removed
HTTP_TIMEOUT_SECONDS = 20
MAX_DESCRIPTION_CHARS = 6000
USER_AGENT = "CareerLens/0.2 (open-source portfolio project)"
