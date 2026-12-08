"""Run the whole weekly pipeline in order: ingest -> transform -> publish.

Same entry point for GitHub Actions, your laptop, and (later) Airflow.
Each step runs as its own Python process, so one failing step stops the run with its error.

Run from the project root:
    python run_pipeline.py                     # full weekly run
    python run_pipeline.py --skip-jsearch      # Headcount only (saves JSearch quota)
    python run_pipeline.py --trend-date-field first_seen_at   # once a few weeks of history exist
"""
import argparse
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def step(name, script, *args, optional=False):
    print(f"\n=== {name} ===", flush=True)
    start = time.time()
    result = subprocess.run([sys.executable, str(ROOT / script), *args], cwd=ROOT)
    if result.returncode != 0:
        if optional:   # e.g. JSearch quota gone: still publish this week's Headcount data
            print(f"!!! Step '{name}' failed (exit {result.returncode}). Continuing without it.", flush=True)
            return
        raise SystemExit(f"Step '{name}' failed (exit {result.returncode}). Stopping.")
    print(f"--- {name} done in {time.time() - start:.0f}s", flush=True)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Weekly pipeline: ingest, transform, publish")
    ap.add_argument("--skip-jsearch", action="store_true", help="skip JSearch (200 requests/month quota)")
    ap.add_argument("--jsearch-date-posted", default="week", choices=["today", "3days", "week", "month", "all"])
    ap.add_argument("--jsearch-max-calls", default="30", help="hard cap per run (default: %(default)s)")
    ap.add_argument("--headcount-max-records", default="1500")
    ap.add_argument("--trend-date-field", default="job_posted_at_utc", choices=["job_posted_at_utc", "first_seen_at"])
    args = ap.parse_args(argv)

    # full Headcount pull every week: it's the only mode that detects closed jobs
    step("Ingest Headcount Labs", "ingestion/ingest_headcount.py", "--max-records", args.headcount_max_records)
    if not args.skip_jsearch:
        step("Ingest JSearch", "ingestion/ingest_jsearch.py",
             "--date-posted", args.jsearch_date_posted, "--max-calls", args.jsearch_max_calls, optional=True)
    step("Transform", "transform/transform_jobs.py")
    step("Publish dashboard data", "transform/publish.py", "--date-field", args.trend_date_field)
    print("\nPipeline finished.")


if __name__ == "__main__":
    main()
