"""Headcount Labs ingestion for the Malaysia data job market project.

Bronze: every API page saved as raw JSON under data/raw/headcount/<date>/
        (files are prefixed with the country, e.g. my_all_data_roles_p1_*.json)
Silver: flattened jobs in data/processed/jobs_headcount.csv for MY,
        data/processed/jobs_headcount_<cc>.csv for other countries (upsert on job_uid),
        same core columns as jobs.csv from JSearch, plus source_name and hc_status.

Each run pulls ALL current Malaysian data jobs (one Boolean title query, ~600 jobs,
~600 records of the 100k free monthly allowance). Jobs in silver that the run no
longer returns are marked hc_status=not_seen (closed or no longer matching).

Run from the project root:
    python ingestion/ingest_headcount.py                 # count first, then pull
    python ingestion/ingest_headcount.py --count-only    # free, no records used
    python ingestion/ingest_headcount.py --max-records 1000
    python ingestion/ingest_headcount.py --date-posted week   # only jobs posted in last 7 days
    python ingestion/ingest_headcount.py --country JP --count-only   # another country, own silver file

--date-posted all (default) is the full pull and the only mode that marks not_seen,
because a partial window can't tell a closed job from an older one.
"""
import argparse
import csv
import json
import os
import re
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import requests

BASE = "https://api.headcountlabs.com"
KEY_FILE = Path(os.getenv("HEADCOUNTLABS_KEY_FILE",
                          Path.home() / "Documents" / "config" / "headcountlabs-api-key.json"))

# Same role families as the JSearch queries. Broad on purpose: transform_jobs.py
# removes the noise (data centre, fab roles, ...).
# API limits per title_advanced query: at most 400 characters and 64 "words or operators"
# (a quoted phrase counts as one, AND / | / parentheses each count). So the search is split into
# several queries; each is pulled separately and merged by job_id.
TITLE_QUERIES = [
    # core data roles
    '(data AND (engineer:* | analyst:* | scien:* | architect:* | governance | steward:*))'
    ' | (analytics AND engineer:*) | "business intelligence" | bi | etl | "big data" | databricks',
    # leadership + ML / AI engineering
    '(data AND (lead | manager:* | director:* | head | chief)) | (analytics AND (lead | director:* | head))'
    ' | ((ai | ml | mlops) AND engineer:*) | "machine learning" | mlops',
]
TITLE_MAX_CHARS = 400
TITLE_MAX_TOKENS = 64


def query_tokens(query):
    """Words + operators the way the API counts them: a quoted phrase is one, parentheses count."""
    return len(re.findall(r'"[^"]*"|\(|\)|\||[^\s()|"]+', query))
# Local-language titles, OR-ed onto TITLE_QUERY for that country.
# Many Japanese ads use katakana titles, so English terms alone would miss them.
EXTRA_TITLE_TERMS = {
    "JP": ['"データエンジニア"', '"データアナリスト"', '"データサイエンティスト"',
           '"アナリティクスエンジニア"', '"BIエンジニア"', '"データ基盤"', '"データ分析"'],
}
BASE_PARAMS = {"currentness": "current"}


def title_queries(country):
    """TITLE_QUERIES plus any local-language terms (appended while they fit), each within the API limits."""
    queries = list(TITLE_QUERIES)
    for term in EXTRA_TITLE_TERMS.get(country, []):
        candidate = f"{queries[-1]} | {term}"
        if len(candidate) <= TITLE_MAX_CHARS and query_tokens(candidate) <= TITLE_MAX_TOKENS:
            queries[-1] = candidate
        else:
            queries.append(term)
    for q in queries:
        if len(q) > TITLE_MAX_CHARS or query_tokens(q) > TITLE_MAX_TOKENS:
            raise SystemExit(f"title query over the API limit ({len(q)} chars, {query_tokens(q)} words/operators; "
                             f"limits {TITLE_MAX_CHARS} / {TITLE_MAX_TOKENS}): {q[:80]}...")
    return queries


def silver_path(country):
    return SILVER_CSV if country == "MY" else SILVER_CSV.with_name(f"jobs_headcount_{country.lower()}.csv")
# --date-posted names match ingest_jsearch.py; value = days back for posted_since
DATE_POSTED_DAYS = {"today": 1, "3days": 3, "week": 7, "month": 30}

PAGE_SIZE = 250
SLEEP_SECONDS = 1.1  # free plan: 1 request per second

RAW_DIR = Path("data/raw/headcount")
SILVER_CSV = Path("data/processed/jobs_headcount.csv")

COLUMNS = [
    "job_uid", "job_title", "employer_name", "job_publisher", "job_employment_type",
    "job_is_remote", "job_city", "job_state", "job_country", "job_posted_at_utc",
    "job_min_salary", "job_max_salary", "job_salary_period", "job_salary_currency",
    "job_apply_link", "desc_chars", "job_description", "dedup_key", "search_query",
    "first_seen_at", "last_seen_at", "source_name", "hc_status",
]


# ISO 3166-2:MY codes -> names as JSearch writes them, so both sources group together
MY_STATES = {
    "01": "Johor", "02": "Kedah", "03": "Kelantan", "04": "Malacca", "05": "Negeri Sembilan",
    "06": "Pahang", "07": "Penang", "08": "Perak", "09": "Perlis", "10": "Selangor",
    "11": "Terengganu", "12": "Sabah", "13": "Sarawak", "14": "Federal Territory of Kuala Lumpur",
    "15": "Labuan", "16": "Putrajaya",
}

# Live data: region is often empty or free text ("Wilayah Persekutuan Kuala Lumpur",
# "AIA Digital+ Malaysia"), so match region + city text. Order matters (first hit wins).
KL = "Federal Territory of Kuala Lumpur"
STATE_KEYWORDS = [
    ("putrajaya", "Putrajaya"), ("labuan", "Labuan"),
    ("bukit damansara", KL), ("kuala lumpur", KL), ("kl eco city", KL), ("bangsar", KL),
    ("trx", KL), ("mont kiara", KL), ("cheras", KL), ("kepong", KL), ("bukit jalil", KL),
    ("selangor", "Selangor"), ("petaling jaya", "Selangor"), ("shah alam", "Selangor"),
    ("subang", "Selangor"), ("puchong", "Selangor"), ("sunway", "Selangor"),
    ("cyberjaya", "Selangor"), ("klang", "Selangor"), ("damansara", "Selangor"),
    ("kajang", "Selangor"), ("bangi", "Selangor"), ("seri kembangan", "Selangor"),
    ("penang", "Penang"), ("pinang", "Penang"), ("batu kawan", "Penang"),
    ("bayan lepas", "Penang"), ("george town", "Penang"), ("butterworth", "Penang"),
    ("johor", "Johor"), ("iskandar", "Johor"), ("ipoh", "Perak"), ("perak", "Perak"),
    ("kuching", "Sarawak"), ("sarawak", "Sarawak"), ("kota kinabalu", "Sabah"), ("sabah", "Sabah"),
    ("nilai", "Negeri Sembilan"), ("seremban", "Negeri Sembilan"), ("negeri sembilan", "Negeri Sembilan"),
    ("melaka", "Malacca"), ("malacca", "Malacca"), ("kedah", "Kedah"), ("kulim", "Kedah"),
    ("terengganu", "Terengganu"), ("kelantan", "Kelantan"), ("pahang", "Pahang"),
    ("kuantan", "Pahang"), ("perlis", "Perlis"),
]


def job_state(loc, country):
    """MY: clean state name. Other countries: the region as given (e.g. JP-13 or Tokyo)."""
    return my_state(loc) if country == "MY" else (loc.get("region") or "")


def my_state(loc):
    region = loc.get("region") or ""
    if region.upper().startswith("MY-") and region[3:] in MY_STATES:
        return MY_STATES[region[3:]]
    text = f" {norm(region)} {norm(loc.get('city'))} "
    return next((state for key, state in STATE_KEYWORDS if f" {key} " in text), "")


# ---------- helpers ----------
def norm(text):
    return re.sub(r"[^a-z0-9]+", " ", (text or "").lower()).strip()


def val(field):
    """Read a Headcount field-state wrapper: only known/derived states carry a usable value."""
    if isinstance(field, dict) and field.get("state") in ("known", "derived"):
        return field.get("value")
    return None


def load_key():
    # GitHub Actions / any server: key comes from the HEADCOUNTLABS_API_KEY env var (a repo secret)
    if os.getenv("HEADCOUNTLABS_API_KEY"):
        return os.environ["HEADCOUNTLABS_API_KEY"].strip()
    if not KEY_FILE.exists():
        raise SystemExit(f"Key file not found: {KEY_FILE}")
    return json.loads(KEY_FILE.read_text(encoding="utf-8"))["token"].strip()


def call(session, path, params, soft_too_slow=False):
    for attempt in range(1, 4):
        r = session.get(BASE + path, params=params, timeout=95)
        if r.status_code == 200:
            return r
        if soft_too_slow and r.status_code == 400 and "too slow" in r.text:
            return None
        if r.status_code in (429, 503, 504) and attempt < 3:
            wait = int(r.headers.get("Retry-After", 10 * attempt))
            if wait <= 120:
                print(f"  HTTP {r.status_code}, retry {attempt}/2 in {wait}s")
                time.sleep(wait)
                continue
        raise SystemExit(f"HTTP {r.status_code}: {r.text[:600]}")


def count_jobs(session, params, queries):
    """Total matches across the queries, or None when Headcount refuses to count title_advanced
    ("too slow here without a company filter"). The count is only a safety check, so we can live without it."""
    total = 0
    for q in queries:
        r = call(session, "/v1/jobs/count", {**params, "title_advanced": q}, soft_too_slow=True)
        if r is None:
            return None
        total += r.json()["count"]
    return total


def flatten(job, run_ts, country="MY"):
    title = val(job.get("title")) or ""
    employer = val(job.get("employer_name")) or ""
    desc = val(job.get("description")) or ""

    # prefer the location in the country we queried (multi-country jobs list US/SG/IN too)
    locs = [val(l) for l in job.get("locations") or [] if val(l)]
    loc = next((l for l in locs if l.get("country") == country), locs[0] if locs else {})
    postings = job.get("postings") or []
    listed = [p for p in postings if p.get("posting_status") == "listed"] or postings
    first = listed[0] if listed else {}

    pay = None
    for p in listed:
        pay = val(p.get("pay"))
        if pay:
            if not pay.get("min") and pay.get("ranges"):
                pay = pay["ranges"][0]
            break
    pay = pay or {}

    posted = sorted(p["source_posted_at"] for p in postings if p.get("source_posted_at"))
    emp_type = next(((p.get("source_data") or {}).get("employment_type")
                     for p in listed if (p.get("source_data") or {}).get("employment_type")), None)

    return {
        "job_uid": f"hc_{job['job_id']}",
        "job_title": title,
        "employer_name": employer,
        "job_publisher": first.get("source") or "",
        "job_employment_type": emp_type or "",
        "job_is_remote": val(job.get("work_arrangement")) == "remote",
        "job_city": loc.get("city") or "",
        "job_state": job_state(loc, country),
        "job_country": loc.get("country") or "",
        "job_posted_at_utc": posted[0] if posted else "",
        "job_min_salary": pay.get("min") or "",
        "job_max_salary": pay.get("max") or "",
        "job_salary_period": pay.get("interval") or "",
        "job_salary_currency": pay.get("currency") or "",
        "job_apply_link": val(first.get("application_url")) or val(first.get("posting_url")) or "",
        "desc_chars": len(desc),
        "job_description": desc,
        "dedup_key": f"{norm(title)}|{norm(employer)}",
        "search_query": "all_data_roles",
        "first_seen_at": run_ts,
        "last_seen_at": run_ts,
        "source_name": "headcount",
        "hc_status": job.get("currentness") or "current",
    }


def load_silver(path):
    if not path.exists():
        return {}
    with path.open(newline="", encoding="utf-8-sig") as f:
        return {row["job_uid"]: row for row in csv.DictReader(f)}


def write_silver(rows, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=COLUMNS, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows.values())


# ---------- main ----------
def main(argv=None):
    ap = argparse.ArgumentParser(description="Headcount Labs ingestion (bronze + silver)")
    ap.add_argument("--count-only", action="store_true", help="only count, uses 0 records")
    ap.add_argument("--max-records", type=int, default=1500,
                    help="abort if the count is above this, protects the allowance (default: %(default)s)")
    ap.add_argument("--date-posted", choices=list(DATE_POSTED_DAYS) + ["all"], default="all",
                    help="posted window, same names as the JSearch script (default: %(default)s = full pull)")
    ap.add_argument("--country", default="MY", type=str.upper,
                    help="ISO 2-letter country code, e.g. MY, JP, SG (default: %(default)s)")
    args = ap.parse_args(argv)
    cc = args.country
    silver_csv = silver_path(cc)

    queries = title_queries(cc)
    base_params = {**BASE_PARAMS, "country": cc}
    if args.date_posted != "all":
        since = date.today() - timedelta(days=DATE_POSTED_DAYS[args.date_posted])
        base_params["posted_since"] = since.isoformat()
    window = "all current" if args.date_posted == "all" else f"posted since {base_params['posted_since']}"

    session = requests.Session()
    session.headers["Authorization"] = f"Bearer {load_key()}"

    total = count_jobs(session, base_params, queries)
    if total is None:
        print(f"Matching {cc} data jobs ({window}): count not available (API: too slow for title_advanced). "
              f"Using --max-records {args.max_records} as a hard stop while paging.")
    else:
        print(f"Matching {cc} data jobs ({window}): {total}" + (f" across {len(queries)} queries" if len(queries) > 1 else ""))
    if args.count_only:
        return
    if total is not None and total > args.max_records:
        raise SystemExit(f"Count {total} > --max-records {args.max_records}. Raise it if this is expected.")

    run_ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    run_dir = RAW_DIR / run_ts[:10]
    run_dir.mkdir(parents=True, exist_ok=True)

    silver = load_silver(silver_csv)
    before = len(silver)
    seen, records, page, cursor = set(), 0, 0, None

    for qi, query in enumerate(queries, start=1):
        # sort=updated keeps the cursor valid while new data is published
        params = {**base_params, "title_advanced": query, "limit": PAGE_SIZE, "sort": "updated",
                  "include": "source_data"}
        cursor = None
        while True:
            time.sleep(SLEEP_SECONDS)
            page += 1
            r = call(session, "/v1/jobs", {**params, **({"cursor": cursor} if cursor else {})})
            body = r.json()
            jobs = body.get("data") or []
            records += int(r.headers.get("X-Data-Records-Charged", len(jobs)))
            if records > args.max_records:   # safety stop when the up-front count wasn't available
                raise SystemExit(f"Used {records} records, over --max-records {args.max_records}. "
                                 "Stopped before saving anything; raise the limit if this is expected.")

            tag = f"q{qi}_" if len(queries) > 1 else ""
            raw_file = run_dir / f"{cc.lower()}_all_data_roles_{tag}p{page}_{run_ts[11:19].replace(':', '')}.json"
            raw_file.write_text(json.dumps(body, ensure_ascii=False, indent=2), encoding="utf-8")
            print(f"page {page}: {len(jobs)} jobs")

            for job in jobs:
                row = flatten(job, run_ts, cc)
                uid = row["job_uid"]
                if uid in silver:
                    row["first_seen_at"] = silver[uid]["first_seen_at"]
                silver[uid] = row
                seen.add(uid)

            cursor = body.get("next_cursor")
            if not cursor or not jobs:
                break

    # jobs we had before but this run no longer returned (full pull only)
    not_seen = 0
    if args.date_posted == "all":
        for uid, row in silver.items():
            if uid not in seen and row.get("hc_status") != "not_seen":
                row["hc_status"] = "not_seen"
                not_seen += 1

    write_silver(silver, silver_csv)
    used = r.headers.get("X-Data-Records-Used")
    print("-" * 50)
    print(f"Pages / records this run:  {page} / {records}")
    print(f"Jobs this run:             {len(seen)}")
    print(f"New jobs added:            {len(silver) - before}")
    print(f"Marked not_seen (closed?): {not_seen if args.date_posted == 'all' else 'skipped (partial window)'}")
    print(f"Total jobs in silver:      {len(silver)}")
    if used:
        print(f"Records used this month:   {used} of 100,000")
    print(f"Raw JSON saved under:      {run_dir}")
    print(f"Silver CSV:                {silver_csv}")


if __name__ == "__main__":
    main()
