"""Load the gold tables into BigQuery, where dbt models them (see dbt/).

Python stays in charge of collecting and cleaning the ads. This step copies its output into a raw
BigQuery dataset, untouched and all STRING, so that typing, modelling and data tests live in SQL:

    data/processed/jobs_clean.csv     -> <raw dataset>.jobs_clean      (job_description left out)
    data/processed/skill_summary.csv  -> <raw dataset>.skill_summary   (Python's numbers, for a dbt reconciliation test)
    SKILLS in transform_jobs.py       -> <raw dataset>.skills          (skill dictionary: skill, category)

Every table is replaced on each run (WRITE_TRUNCATE) and gets a _loaded_at timestamp (lineage:
which run wrote it). Load jobs and CREATE OR REPLACE work in the free BigQuery sandbox.

Settings (environment variables, or the flags below):
    GOOGLE_CLOUD_PROJECT    GCP project id (set by google-github-actions/auth in CI)
    BQ_RAW_DATASET          raw dataset name (default: job_market_raw)
    BQ_LOCATION             dataset location (default: asia-southeast1, Singapore)
    GOOGLE_APPLICATION_CREDENTIALS   path to a service account key, if not using gcloud login

Run from the project root, after transform_jobs.py:
    python warehouse/load_bigquery.py
    python warehouse/load_bigquery.py --dry-run     # read and check the files, load nothing
"""
import argparse
import csv
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "transform"))
import transform_jobs as tj  # noqa: E402

DROP_COLUMNS = {"job_description"}   # employers' text: not needed for modelling, kept out of the warehouse


def read_csv(path):
    with path.open(newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        return reader.fieldnames, list(reader)


def tables(src):
    """Yield (table name, column names, rows) for every table to load."""
    cols, rows = read_csv(src / "jobs_clean.csv")
    cols = [c for c in cols if c not in DROP_COLUMNS]
    yield "jobs_clean", cols, [{c: r[c] for c in cols} for r in rows]

    cols, rows = read_csv(src / "skill_summary.csv")
    yield "skill_summary", cols, rows

    yield "skills", ["skill", "category"], [{"skill": s, "category": cat} for s, (cat, _) in tj.SKILLS.items()]


def main(argv=None):
    ap = argparse.ArgumentParser(description="Gold CSVs -> BigQuery raw dataset")
    ap.add_argument("--src", default="data/processed", help="folder with the gold CSVs (default: %(default)s)")
    ap.add_argument("--project", default=os.environ.get("GOOGLE_CLOUD_PROJECT"))
    ap.add_argument("--dataset", default=os.environ.get("BQ_RAW_DATASET", "job_market_raw"))
    ap.add_argument("--location", default=os.environ.get("BQ_LOCATION", "asia-southeast1"))
    ap.add_argument("--dry-run", action="store_true", help="read the files and print counts, load nothing")
    args = ap.parse_args(argv)

    loaded_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    batches = list(tables(ROOT / args.src))
    for name, cols, rows in batches:
        if not rows:
            raise SystemExit(f"{name}: no rows, refusing to replace the BigQuery table with an empty one")
        for r in rows:
            r["_loaded_at"] = loaded_at

    if args.dry_run:
        for name, cols, rows in batches:
            print(f"[dry run] {name:15} {len(rows):6} rows, {len(cols)} columns")
        return

    from google.cloud import bigquery   # only needed for a real load

    client = bigquery.Client(project=args.project, location=args.location)
    dataset = bigquery.Dataset(f"{client.project}.{args.dataset}")
    dataset.location = args.location
    client.create_dataset(dataset, exists_ok=True)

    for name, cols, rows in batches:
        schema = [bigquery.SchemaField(c, "STRING") for c in cols]
        schema.append(bigquery.SchemaField("_loaded_at", "TIMESTAMP"))
        job = client.load_table_from_json(
            rows, f"{client.project}.{args.dataset}.{name}",
            job_config=bigquery.LoadJobConfig(schema=schema, write_disposition="WRITE_TRUNCATE"))
        job.result()
        print(f"loaded {name:15} {job.output_rows:6} rows -> {client.project}.{args.dataset}.{name}")


if __name__ == "__main__":
    main()
