"""Headcount Labs count check: how many Malaysian data jobs exist? Uses 0 records.

Counts each role two ways:
  phrase = title="..."          exact phrase, e.g. misses "Data Engineering Lead"
  broad  = title_advanced=...   Boolean with prefixes, wider (also catches some noise,
                                e.g. "Data Center Engineer"; the transform filter removes that)

Run from the project root:  python ingestion/count_headcount.py
"""
import json
import os
import time
from datetime import date, timedelta
from pathlib import Path

import requests

BASE = "https://api.headcountlabs.com"
KEY_FILE = Path(os.getenv("HEADCOUNTLABS_KEY_FILE",
                          Path.home() / "Documents" / "config" / "headcountlabs-api-key.json"))

# role: (phrase for title, Boolean expression for title_advanced)
ROLES = {
    "data engineer": ("data engineer", "data AND engineer:*"),
    "analytics engineer": ("analytics engineer", "analytics AND engineer:*"),
    "data analyst": ("data analyst", "data AND analyst:*"),
    "data scientist": ("data scientist", "data AND scien:*"),
    "BI": ("business intelligence", '"business intelligence" | bi'),
    "ETL": ("etl developer", "etl | informatica"),
    "data platform / big data": ("data platform", '"data platform" | "big data" | databricks'),
}
ALL_DATA = ('(data AND (engineer:* | analyst:* | scien:*)) | (analytics AND engineer:*)'
            ' | "business intelligence" | etl')
SINCE_30D = (date.today() - timedelta(days=30)).isoformat()


def count(session, params):
    r = session.get(f"{BASE}/v1/jobs/count", params=params, timeout=95)
    if r.status_code == 200:
        return r.json()["count"]
    # 400 bad filter, 503 query too broad: both use 0 records
    return f"HTTP {r.status_code}"


def main():
    if not KEY_FILE.exists():
        raise SystemExit(f"Key file not found: {KEY_FILE}")
    key = json.loads(KEY_FILE.read_text(encoding="utf-8"))["token"].strip()
    session = requests.Session()
    session.headers["Authorization"] = f"Bearer {key}"
    base = {"country": "MY", "currentness": "current"}

    print(f"All current Malaysian jobs:         {count(session, base)}")
    print(f"All data roles (broad, combined):   {count(session, {**base, 'title_advanced': ALL_DATA})}")
    print(f"  ...posted since {SINCE_30D}:      "
          f"{count(session, {**base, 'title_advanced': ALL_DATA, 'posted_since': SINCE_30D})}\n")

    print(f"{'role':26}{'phrase':>8}{'broad':>8}{'broad, last 30d':>18}")
    for role, (phrase, expr) in ROLES.items():
        p = count(session, {**base, "title": phrase})
        time.sleep(1)
        b = count(session, {**base, "title_advanced": expr})
        time.sleep(1)
        r = count(session, {**base, "title_advanced": expr, "posted_since": SINCE_30D})
        time.sleep(1)
        print(f"{role:26}{str(p):>8}{str(b):>8}{str(r):>18}")
    print("\nCounts use 0 records. The Usage page should still show 0 records used.")


if __name__ == "__main__":
    main()
