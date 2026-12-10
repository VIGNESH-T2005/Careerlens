"""Download live jobs into the local database (or preview them with --dry-run).

Run from the project root:
    python -m scripts.refresh_jobs --dry-run        # fetch and show results, write nothing
    python -m scripts.refresh_jobs                  # fetch and store in data/careerlens.db
    python -m scripts.refresh_jobs --sources jobicy --force

The job feeds ask for automated syncs at most once per hour, so a source refreshed
recently is skipped unless you pass --force (use it sparingly).
"""

import argparse
from contextlib import closing

from src import config
from src.job_sources import SourceError, fetch_and_process
from src.job_store import connect, count_jobs, refresh_jobs


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Refresh live job listings.")
    parser.add_argument("--sources", nargs="+", choices=config.LIVE_SOURCES, default=config.LIVE_SOURCES)
    parser.add_argument("--dry-run", action="store_true", help="fetch and print, but do not write to the database")
    parser.add_argument("--force", action="store_true", help="ignore the once-per-hour limit")
    parser.add_argument("--pages", type=int, default=config.ARBEITNOW_PAGES, help="Arbeitnow pages to fetch")
    args = parser.parse_args(argv)
    options = {"arbeitnow": {"pages": args.pages}}

    if args.dry_run:
        for source in args.sources:
            try:
                jobs, stats = fetch_and_process(source, **options.get(source, {}))
            except SourceError as exc:
                print(f"[{source}] ERROR: {exc}")
                continue
            print(f"[{source}] {stats.summary()}")
            for job in jobs[:8]:
                print(f"   {job['job_title'][:60]:60} | {job['company_name'][:22]:22} | {job['experience_level']:9} | "
                      f"{job['work_mode']:6} | {job['required_skills'][:50]}")
        return 0

    with closing(connect()) as conn:
        for result in refresh_jobs(conn, args.sources, force=args.force, **options):
            print(f"[{result.source}] {result.status}: {result.message}")
            if result.status == "updated":
                print(f"   stored {result.kept} jobs ({result.inserted} new, {result.updated} updated)")
        print(f"\nDatabase now holds {count_jobs(conn)} jobs ({config.DB_PATH})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
