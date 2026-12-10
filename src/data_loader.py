"""Load, clean and validate the job listings CSV.

The main entry point is `load_jobs()`. It returns a clean DataFrame plus a list
of human-readable warnings (for example "dropped 2 rows with a missing title"),
so the app can show problems instead of crashing.
"""

from __future__ import annotations

import re
from pathlib import Path

import pandas as pd

from src import config


class DataValidationError(Exception):
    """Raised when the jobs file is missing, unreadable or unusable."""


# --- Small cleaning helpers (each does one job and is easy to test) -------------

def parse_skills(value) -> list[str]:
    """Split a skills string like "Python, SQL; Git" into ["Python", "SQL", "Git"].

    Accepts commas, semicolons or pipes, removes blanks and removes duplicates
    (ignoring case) while keeping the original order.
    """
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return []
    skills, seen = [], set()
    for part in re.split(r"[,;|]", str(value)):
        skill = part.strip()
        if skill and skill.lower() not in seen:
            seen.add(skill.lower())
            skills.append(skill)
    return skills


def normalize_experience(value) -> str | None:
    """Map messy experience text to one of config.EXPERIENCE_LEVELS, or None."""
    text = str(value or "").lower().strip()
    # Excel and Word often turn "-" into an en dash or em dash.
    text = text.replace("\u2013", "-").replace("\u2014", "-")
    text = re.sub(r"\s*(years?|yrs?)\s*$", "", text).replace(" ", "")
    mapping = {"fresher": "Fresher", "0-1": "0-1 years", "1-3": "1-3 years", "3+": "3+ years"}
    return mapping.get(text)


def normalize_work_mode(value) -> str | None:
    """Map messy work-mode text to one of config.WORK_MODES, or None."""
    text = re.sub(r"[\s\-_]", "", str(value or "").lower())
    mapping = {
        "onsite": "Onsite",
        "office": "Onsite",
        "hybrid": "Hybrid",
        "remote": "Remote",
        "wfh": "Remote",
    }
    return mapping.get(text)


def derive_job_role(title: str) -> str:
    """Turn "Junior Python Developer" or "Python Developer Intern" into "Python Developer".

    Used by the "Job role" filter so seniority variants of one role group together.
    """
    role = re.sub(r"^(junior|associate|senior)\s+", "", title.strip(), flags=re.IGNORECASE)
    role = re.sub(r"\s+(intern|trainee)$", "", role, flags=re.IGNORECASE)
    return role.strip()


# --- Main loader -----------------------------------------------------------------

def _read_csv(path: Path) -> pd.DataFrame:
    """Read the CSV as text, turning every low-level problem into DataValidationError."""
    if not path.exists():
        raise DataValidationError(f"Jobs file not found: {path}")
    try:
        # utf-8-sig silently removes the BOM that Excel adds on Windows.
        return pd.read_csv(path, dtype=str, keep_default_na=False, encoding="utf-8-sig")
    except pd.errors.EmptyDataError as exc:
        raise DataValidationError("The jobs file is empty.") from exc
    except (pd.errors.ParserError, UnicodeDecodeError) as exc:
        raise DataValidationError(f"The jobs file could not be read as a valid CSV: {exc}") from exc


def load_jobs(path: str | Path = config.JOBS_CSV_PATH) -> tuple[pd.DataFrame, list[str]]:
    """Load and validate job listings from a CSV file.

    Returns (jobs, warnings); see `clean_jobs` for what is added and checked.
    Raises DataValidationError if the file is missing, unreadable or unusable.
    """
    return clean_jobs(_read_csv(Path(path)))


def clean_jobs(df: pd.DataFrame) -> tuple[pd.DataFrame, list[str]]:
    """Validate and normalise a table of jobs (from a CSV file or the SQLite store).

    Returns:
        (jobs, warnings). `jobs` has the required columns, the optional source
        columns (`source`, `source_url`, `posted_at`, `attribution`), plus
        `skills_list` (a list of skills) and `job_role` (normalised title).
        `warnings` lists every row that was dropped or repaired.

    Raises:
        DataValidationError: required columns missing, or no valid rows left.
    """
    warnings: list[str] = []
    df = df.copy().fillna("")

    # Tolerate "Job Title" / " job_title " style headers.
    df.columns = [str(c).strip().lower().replace(" ", "_") for c in df.columns]
    missing = [c for c in config.REQUIRED_COLUMNS if c not in df.columns]
    if missing:
        raise DataValidationError(f"The jobs file is missing required columns: {', '.join(missing)}")

    # Optional columns (live jobs carry a source and a link); demo data gets defaults.
    for col in config.OPTIONAL_COLUMNS:
        if col not in df.columns:
            df[col] = ""
    df = df[config.REQUIRED_COLUMNS + config.OPTIONAL_COLUMNS].copy()
    for col in df.columns:
        df[col] = df[col].astype(str).str.strip()

    # 1. Drop rows that lack the essentials.
    blank = (df[config.MUST_HAVE_VALUES] == "").any(axis=1)
    if blank.any():
        warnings.append(f"Dropped {int(blank.sum())} row(s) missing a job ID, title or description.")
        df = df[~blank]

    # 2. Drop duplicate job IDs (keep the first).
    duplicated = df["job_id"].duplicated()
    if duplicated.any():
        warnings.append(f"Dropped {int(duplicated.sum())} row(s) with a duplicate job ID.")
        df = df[~duplicated]

    # 3. Normalise experience level and work mode; drop rows we cannot understand.
    df["experience_level"] = df["experience_level"].map(normalize_experience)
    df["work_mode"] = df["work_mode"].map(normalize_work_mode)
    invalid = df["experience_level"].isna() | df["work_mode"].isna()
    if invalid.any():
        warnings.append(
            f"Dropped {int(invalid.sum())} row(s) with an unrecognised experience level or work mode."
        )
        df = df[~invalid]

    # 4. Fill optional text fields.
    fill = {
        "company_name": config.DEFAULT_COMPANY,
        "location": config.DEFAULT_LOCATION,
        "employment_type": config.DEFAULT_EMPLOYMENT_TYPE,
    }
    for col, default in fill.items():
        df[col] = df[col].replace("", default)
    df["source"] = df["source"].str.lower().replace("", config.DEFAULT_SOURCE)
    df["attribution"] = [
        a or config.SOURCE_ATTRIBUTION.get(src, "") for a, src in zip(df["attribution"], df["source"])
    ]

    if df.empty:
        raise DataValidationError("No valid job listings were found in the jobs file.")

    # 5. Add helper columns used by later phases.
    df["skills_list"] = df["required_skills"].map(parse_skills)
    df["job_role"] = df["job_title"].map(derive_job_role)

    return df.reset_index(drop=True), warnings
