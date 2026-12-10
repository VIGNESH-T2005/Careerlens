"""Store live jobs in a local SQLite file and refresh them from the job feeds.

SQLite is part of Python's standard library, so there is nothing to install and
no server to run. The file lives at config.DB_PATH and is not committed to Git.
"""

from __future__ import annotations

import sqlite3
import time
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

from src import config
from src.data_loader import DataValidationError, clean_jobs
from src.job_sources import SourceError, fetch_and_process, http_get_json

JOB_COLUMNS = config.REQUIRED_COLUMNS + config.OPTIONAL_COLUMNS

_COLUMN_DEFS = ", ".join(f"{c} TEXT NOT NULL DEFAULT ''" for c in JOB_COLUMNS if c != "job_id")
_SCHEMA = (
    "CREATE TABLE IF NOT EXISTS jobs ("
    f"job_id TEXT PRIMARY KEY, {_COLUMN_DEFS}, fetched_at TEXT NOT NULL);"
    "CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);"
)


def connect(path: str | Path = config.DB_PATH) -> sqlite3.Connection:
    """Open (and if needed create) the jobs database."""
    path = Path(path)
    if str(path) != ":memory:":
        path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path))
    conn.executescript(_SCHEMA)
    return conn


def _now() -> datetime:
    return datetime.now(timezone.utc)


# --- Meta (last refresh times) ---------------------------------------------------------------------------

def get_meta(conn: sqlite3.Connection, key: str) -> str | None:
    row = conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
    return row[0] if row else None


def set_meta(conn: sqlite3.Connection, key: str, value: str) -> None:
    conn.execute(
        "INSERT INTO meta(key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (key, value),
    )
    conn.commit()


# --- Jobs -----------------------------------------------------------------------------------------------------

def upsert_jobs(conn: sqlite3.Connection, jobs: list[dict], now: datetime | None = None) -> tuple[int, int]:
    """Insert new jobs and update existing ones. Returns (inserted, updated)."""
    if not jobs:
        return 0, 0
    stamp = (now or _now()).isoformat()
    ids = [j["job_id"] for j in jobs]
    placeholders = ",".join("?" * len(ids))
    existing = {r[0] for r in conn.execute(f"SELECT job_id FROM jobs WHERE job_id IN ({placeholders})", ids)}

    columns = JOB_COLUMNS + ["fetched_at"]
    updates = ", ".join(f"{c} = excluded.{c}" for c in columns if c != "job_id")
    sql = (
        f"INSERT INTO jobs ({', '.join(columns)}) VALUES ({', '.join('?' * len(columns))}) "
        f"ON CONFLICT(job_id) DO UPDATE SET {updates}"
    )
    rows = [tuple(str(job.get(c, "") or "") for c in JOB_COLUMNS) + (stamp,) for job in jobs]
    with conn:
        conn.executemany(sql, rows)
    updated = sum(1 for i in set(ids) if i in existing)
    return len(set(ids)) - updated, updated


def delete_stale(conn: sqlite3.Connection, days: int = config.STALE_AFTER_DAYS, now: datetime | None = None) -> int:
    """Remove jobs that no refresh has seen for `days` days. Returns how many were removed."""
    cutoff = ((now or _now()) - timedelta(days=days)).isoformat()
    with conn:
        cursor = conn.execute("DELETE FROM jobs WHERE fetched_at < ?", (cutoff,))
    return cursor.rowcount


def count_jobs(conn: sqlite3.Connection) -> int:
    return conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]


def load_live_jobs(path: str | Path = config.DB_PATH) -> tuple[pd.DataFrame, list[str]] | None:
    """Read stored jobs as a validated DataFrame (same shape as data_loader.load_jobs).

    Returns None when there is no database or it holds no jobs, so callers can
    fall back to the demo dataset.
    """
    path = Path(path)
    if not path.exists():
        return None
    try:
        with closing(connect(path)) as conn:
            frame = pd.read_sql_query(
                f"SELECT {', '.join(JOB_COLUMNS)} FROM jobs ORDER BY posted_at DESC, job_id", conn
            )
        if frame.empty:
            return None
        return clean_jobs(frame)
    except (sqlite3.Error, DataValidationError):
        return None


def last_refresh_time(path: str | Path = config.DB_PATH) -> str:
    """Most recent successful refresh across sources, as an ISO string ('' if never)."""
    path = Path(path)
    if not path.exists():
        return ""
    try:
        with closing(connect(path)) as conn:
            rows = conn.execute("SELECT value FROM meta WHERE key LIKE 'last_refresh_%'").fetchall()
        return max((r[0] for r in rows), default="")
    except sqlite3.Error:
        return ""


# --- Refresh ------------------------------------------------------------------------------------------------------------

@dataclass
class SourceResult:
    source: str
    status: str  # "updated", "skipped" or "error"
    message: str = ""
    kept: int = 0
    inserted: int = 0
    updated: int = 0


def refresh_jobs(
    conn: sqlite3.Connection,
    sources: list[str] | None = None,
    http_get=http_get_json,
    now: datetime | None = None,
    force: bool = False,
    sleep=time.sleep,
    **fetch_options,
) -> list[SourceResult]:
    """Fetch each source, store its jobs and clean up stale ones.

    A source refreshed less than REFRESH_MIN_INTERVAL_SECONDS ago is skipped
    (the feeds ask for automated syncs at most once an hour) unless `force` is set.
    One failing source never stops the others.
    """
    now = now or _now()
    results: list[SourceResult] = []
    for source in sources or config.LIVE_SOURCES:
        key = f"last_refresh_{source}"
        last = get_meta(conn, key)
        if last and not force:
            try:
                age = (now - datetime.fromisoformat(last)).total_seconds()
            except ValueError:
                age = config.REFRESH_MIN_INTERVAL_SECONDS
            if age < config.REFRESH_MIN_INTERVAL_SECONDS:
                minutes = int((config.REFRESH_MIN_INTERVAL_SECONDS - age) // 60) + 1
                results.append(SourceResult(source, "skipped", f"refreshed recently; try again in about {minutes} min"))
                continue
        try:
            jobs, stats = fetch_and_process(source, http_get, sleep=sleep, **fetch_options.get(source, {}))
        except SourceError as exc:
            results.append(SourceResult(source, "error", str(exc)))
            continue
        inserted, updated = upsert_jobs(conn, jobs, now)
        set_meta(conn, key, now.isoformat())
        results.append(SourceResult(source, "updated", stats.summary(), len(jobs), inserted, updated))

    delete_stale(conn, now=now)
    return results
