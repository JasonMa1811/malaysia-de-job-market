"""JSearch ingestion for the Malaysia data engineering job market project.

Bronze: every API response saved as raw JSON under data/raw/jsearch/<date>/
Silver: flattened, deduped jobs in data/processed/jobs.csv (upsert on job_uid)

Run from the project root:
    python ingestion/ingest_jsearch.py                       # default: last week
    python ingestion/ingest_jsearch.py --date-posted month   # backfill
    python ingestion/ingest_jsearch.py --max-pages 5 --max-calls 60
    python ingestion/ingest_jsearch.py --query "data engineer in Malaysia"
"""
import argparse
import csv
import json
import os
import re
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests

# ---------- config ----------
# Key lives outside the repo: C:\Users\<you>\Documents\config\rapid-api-key.json
KEY_FILE = Path(os.getenv("RAPIDAPI_KEY_FILE", Path.home() / "Documents" / "config" / "rapid-api-key.json"))

URL = "https://jsearch.p.rapidapi.com/search-v2"
HEADERS = {"x-rapidapi-host": "jsearch.p.rapidapi.com"}  # key added in main()

# Keep queries tool-neutral (no "GCP/Azure data engineer") so skill counts aren't biased.
QUERIES = [
    "data engineer in Malaysia",
    "senior data engineer in Malaysia",
    "data engineer in Kuala Lumpur",
    "data engineer in Penang",
    "analytics engineer in Malaysia",
    "ETL developer in Malaysia",
    "big data engineer in Malaysia",
    "data platform engineer in Malaysia",
    # adjacent data roles, tagged later with role_family in the transform step
    "data analyst in Malaysia",
    "BI developer in Malaysia",
    "data scientist in Malaysia",
    # Dec 2026: ML / AI engineering and data architecture (uses spare monthly quota)
    "machine learning engineer in Malaysia",
    "AI engineer in Malaysia",
    "data architect in Malaysia",
    "MLOps engineer in Malaysia",
    "head of data in Malaysia",
]
BASE_PARAMS = {"country": "my", "language": "en", "date_posted": "week", "num_pages": 1}
# Paging stops early when: no cursor, a page has < PAGE_SIZE jobs (last page),
# or a page brings no job we haven't already got. These caps are only safety limits.
PAGE_SIZE = 10
MAX_PAGES_PER_QUERY = 3
MAX_PAGES_OVERRIDE = {  # broadest queries get more pages
    "data engineer in Malaysia": 5,
    "data analyst in Malaysia": 5,
}
# Worst case per run: 2 x 5 + 9 x 3 = 37 calls (real runs use far fewer, ~20)
SLEEP_SECONDS = 2

RAW_DIR = Path("data/raw/jsearch")
SILVER_CSV = Path("data/processed/jobs.csv")

COLUMNS = [
    "job_uid", "job_title", "employer_name", "job_publisher", "job_employment_type",
    "job_is_remote", "job_city", "job_state", "job_country", "job_posted_at_utc",
    "job_min_salary", "job_max_salary", "job_salary_period", "job_apply_link",
    "desc_chars", "job_description", "dedup_key", "search_query",
    "first_seen_at", "last_seen_at",
]


# ---------- helpers ----------
def norm(text):
    return re.sub(r"[^a-z0-9]+", " ", (text or "").lower()).strip()


def dedup_key(job):
    # Same role reposted by different publishers gets a different job_uid,
    # so keep a title+employer key to spot cross-publisher duplicates later.
    return f"{norm(job.get('job_title'))}|{norm(job.get('employer_name'))}"


class QuotaExhausted(Exception):
    """RapidAPI keeps answering 429: the plan's monthly quota (or rate limit) is used up."""


def fetch(params):
    for attempt in range(1, 4):
        r = requests.get(URL, headers=HEADERS, params=params, timeout=60)
        if r.status_code == 200:
            return r.json()
        if r.status_code == 429 and "quota" in r.text.lower():
            raise QuotaExhausted(r.text[:200])   # monthly quota: retrying won't help
        if r.status_code in (429, 500, 502, 503, 504):
            wait = 5 * attempt
            print(f"  HTTP {r.status_code}, retry {attempt}/3 in {wait}s")
            time.sleep(wait)
            continue
        raise SystemExit(f"HTTP {r.status_code}: {r.text[:300]}")
    if r.status_code == 429:
        raise QuotaExhausted(r.text[:200])
    raise SystemExit("Gave up after 3 retries")


AGO = re.compile(r"(\d+)\+?\s*(minute|hour|day|week|month)s?\s+ago", re.I)
AGO_DAYS = {"minute": 1 / 1440, "hour": 1 / 24, "day": 1, "week": 7, "month": 30}


def posted_utc(job, run_ts):
    """Posting time in UTC. JSearch sometimes leaves job_posted_at_datetime_utc empty (seen on JobLeads
    listings), so fall back to the unix timestamp, then to the human text like "7 days ago"."""
    if job.get("job_posted_at_datetime_utc"):
        return job["job_posted_at_datetime_utc"]
    if job.get("job_posted_at_timestamp"):
        return datetime.fromtimestamp(int(job["job_posted_at_timestamp"]), timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")
    m = AGO.search(job.get("job_posted_at") or "")
    if m:
        run = datetime.strptime(run_ts, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
        when = run - timedelta(days=int(m.group(1)) * AGO_DAYS[m.group(2).lower()])
        return when.strftime("%Y-%m-%dT%H:%M:%S.000Z")
    return None


def flatten(job, query, run_ts):
    desc = job.get("job_description") or ""
    return {
        "job_uid": job.get("job_uid"),
        "job_title": job.get("job_title"),
        "employer_name": job.get("employer_name"),
        "job_publisher": job.get("job_publisher"),
        "job_employment_type": job.get("job_employment_type"),
        "job_is_remote": job.get("job_is_remote"),
        "job_city": job.get("job_city"),
        "job_state": job.get("job_state"),
        "job_country": job.get("job_country"),
        "job_posted_at_utc": posted_utc(job, run_ts),
        "job_min_salary": job.get("job_min_salary"),
        "job_max_salary": job.get("job_max_salary"),
        "job_salary_period": job.get("job_salary_period"),
        "job_apply_link": job.get("job_apply_link"),
        "desc_chars": len(desc),
        "job_description": desc,
        "dedup_key": dedup_key(job),
        "search_query": query,
        "first_seen_at": run_ts,
        "last_seen_at": run_ts,
    }


def load_silver():
    if not SILVER_CSV.exists():
        return {}
    with SILVER_CSV.open(newline="", encoding="utf-8-sig") as f:
        return {row["job_uid"]: row for row in csv.DictReader(f)}


def write_silver(rows):
    SILVER_CSV.parent.mkdir(parents=True, exist_ok=True)
    with SILVER_CSV.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=COLUMNS)
        writer.writeheader()
        writer.writerows(rows.values())


# ---------- main ----------
def parse_args(argv=None):
    ap = argparse.ArgumentParser(description="JSearch ingestion (bronze + silver)")
    ap.add_argument("--date-posted", default=BASE_PARAMS["date_posted"],
                    choices=["today", "3days", "week", "month", "all"],
                    help="JSearch posting-date window (default: %(default)s)")
    ap.add_argument("--max-pages", type=int, default=None,
                    help="page cap for every query; overrides the per-query defaults")
    ap.add_argument("--max-calls", type=int, default=40,
                    help="hard stop for the whole run, protects the monthly quota (default: %(default)s)")
    ap.add_argument("--query", action="append", default=None,
                    help="run only this query; repeat for several (default: all QUERIES)")
    return ap.parse_args(argv)


def load_api_key():
    # GitHub Actions / any server: key comes from the RAPIDAPI_KEY env var (a repo secret)
    if os.getenv("RAPIDAPI_KEY"):
        return os.environ["RAPIDAPI_KEY"].strip()
    if not KEY_FILE.exists():
        raise SystemExit(f"Key file not found: {KEY_FILE}")
    return json.loads(KEY_FILE.read_text(encoding="utf-8"))["token"]


def main(argv=None):
    args = parse_args(argv)
    HEADERS["x-rapidapi-key"] = load_api_key()
    queries = args.query or QUERIES
    base_params = {**BASE_PARAMS, "date_posted": args.date_posted}
    print(f"date_posted={args.date_posted}  max_pages={args.max_pages or 'default'}  "
          f"max_calls={args.max_calls}  queries={len(queries)}")

    run_ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    run_dir = RAW_DIR / run_ts[:10]
    run_dir.mkdir(parents=True, exist_ok=True)

    silver = load_silver()
    before = len(silver)
    seen_this_run = set()
    new_per_query = {q: 0 for q in queries}
    calls = 0

    budget_hit = False
    for query in queries:
        if budget_hit:
            break
        cursor = None
        slug = norm(query).replace(" ", "_")
        page_cap = args.max_pages or MAX_PAGES_OVERRIDE.get(query, MAX_PAGES_PER_QUERY)
        for page in range(1, page_cap + 1):
            if calls >= args.max_calls:
                print(f"  max_calls={args.max_calls} reached, stopping run")
                budget_hit = True
                break
            params = {**base_params, "query": query}
            if cursor:
                params["cursor"] = cursor

            try:
                body = fetch(params)
            except QuotaExhausted as e:
                # keep what this run already fetched and let the pipeline carry on with Headcount
                print(f"  JSearch quota used up (HTTP 429), stopping and saving what we have. {e}")
                budget_hit = True
                break
            calls += 1

            # bronze: keep the untouched response
            raw_file = run_dir / f"{slug}_p{page}_{run_ts[11:19].replace(':', '')}.json"
            raw_file.write_text(json.dumps(body, ensure_ascii=False, indent=2), encoding="utf-8")

            data = body.get("data") or {}
            jobs = data.get("jobs", []) if isinstance(data, dict) else data
            cursor = data.get("cursor") if isinstance(data, dict) else None
            print(f"{query!r} page {page}: {len(jobs)} jobs")

            # silver: upsert on job_uid, keep original first_seen_at
            new_in_page = 0
            for job in jobs:
                uid = job.get("job_uid")
                if not uid:
                    continue
                row = flatten(job, query, run_ts)
                if uid in silver:
                    old = silver[uid]
                    row["first_seen_at"] = old["first_seen_at"]
                    row["job_posted_at_utc"] = old.get("job_posted_at_utc") or row["job_posted_at_utc"]   # first value wins
                    # keep every query that ever matched this job, not just the last one
                    matched = [q for q in (old.get("search_query") or "").split(";") if q]
                    if query not in matched:
                        matched.append(query)
                    row["search_query"] = ";".join(matched)
                else:
                    new_per_query[query] += 1
                if uid not in seen_this_run and uid not in silver:
                    new_in_page += 1
                silver[uid] = row
                seen_this_run.add(uid)

            if not cursor or len(jobs) < PAGE_SIZE:
                break  # last page
            if new_in_page == 0:
                print("  nothing new on this page, stopping this query")
                break
            time.sleep(SLEEP_SECONDS)

    write_silver(silver)

    keys = [r["dedup_key"] for r in silver.values()]
    dup_groups = len(keys) - len(set(keys))
    print("-" * 50)
    print(f"API calls this run:        {calls}")
    print(f"Unique jobs this run:      {len(seen_this_run)}")
    print(f"New jobs added:            {len(silver) - before}")
    print(f"Total jobs in silver:      {len(silver)}")
    print(f"Possible cross-publisher duplicates: {dup_groups}")
    print(f"Raw JSON saved under:      {run_dir}")
    print(f"Silver CSV:                {SILVER_CSV}")
    print("New jobs per query (drop queries that keep adding 0):")
    for q, n in new_per_query.items():
        print(f"  {n:>3}  {q}")


if __name__ == "__main__":
    main()
