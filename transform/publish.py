"""Publish small, shareable tables for the Streamlit dashboard.

Reads the gold tables in data/processed (local, git-ignored) and writes trimmed copies to
dashboard_data/<cc>/ (committed, so Streamlit Cloud can read them):

    jobs.csv          open relevant jobs: title, employer, role, location, skills, apply link.
                      NO job descriptions (employers' text; keep raw data private).
    skill_summary.csv share of open jobs asking for each skill, per role family
    skill_trend.csv   recent vs baseline share per skill, for "all" and each role family
    new_terms.csv     top candidate new terms (all roles)
    meta.json         run date, counts, trend settings

Run from the project root, after transform_jobs.py:
    python transform/publish.py
    python transform/publish.py --country JP
"""
import argparse
import contextlib
import csv
import io
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import skill_trends  # noqa: E402

MIN_COHORT = 15   # min ads in both recent and older groups before a role's trend is published
FAMILIES = ["data_engineer", "analytics_engineer", "data_analyst", "bi", "data_scientist", "data_leadership"]
JOB_COLUMNS = ["job_uid", "job_title", "employer_name", "role_family", "seniority", "is_summary", "all_sources",
               "job_state", "job_city", "job_employment_type", "job_posted_at_utc", "first_seen_at",
               "salary_min_month", "salary_max_month", "salary_type", "skills", "soft_skills", "n_skills",
               "min_years_exp", "min_degree", "master_preferred", "degree_fields", "is_manufacturing",
               "is_stale", "is_agency", "job_apply_link"]


def read_csv(path):
    with path.open(newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def write_csv(path, rows, columns):
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=columns, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


def run_trends(input_csv, family, args):
    """Call skill_trends quietly; None if a cohort is empty."""
    argv = ["--input", str(input_csv), "--recent-days", str(args.recent_days),
            "--baseline-days", str(args.baseline_days), "--date-field", args.date_field]
    if family:
        argv += ["--family", family]
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            return skill_trends.main(argv)
    except SystemExit:
        return None


def main(argv=None):
    ap = argparse.ArgumentParser(description="Gold tables -> dashboard_data/<cc>/")
    ap.add_argument("--country", default="MY", type=str.upper)
    ap.add_argument("--date-field", default="job_posted_at_utc",
                    choices=["job_posted_at_utc", "first_seen_at"])
    ap.add_argument("--recent-days", type=int, default=60)
    ap.add_argument("--baseline-days", type=int, default=365)
    args = ap.parse_args(argv)

    cc = args.country.lower()
    src = Path("data/processed") if cc == "my" else Path("data/processed") / cc
    out = Path("dashboard_data") / cc
    out.mkdir(parents=True, exist_ok=True)

    clean = read_csv(src / "jobs_clean.csv")
    jobs = [r for r in clean if r["is_relevant"] == "1" and r.get("is_open", "1") == "1"]
    write_csv(out / "jobs.csv", jobs, JOB_COLUMNS)

    summary = read_csv(src / "skill_summary.csv")
    write_csv(out / "skill_summary.csv", summary, list(summary[0]))
    if (src / "skill_by_seniority.csv").exists():
        levels = read_csv(src / "skill_by_seniority.csv")
        write_csv(out / "skill_by_seniority.csv", levels, list(levels[0]))

    trend_rows, cohorts, new_terms = [], {}, []
    for fam in [None] + FAMILIES:
        res = run_trends(src / "jobs_clean.csv", fam, args)
        name = fam or "all"
        # a trend needs enough ads on both sides; "8 recent vs 1 older ad" would show +100 pts nonsense
        if not res or min(res["n_recent"], res["n_baseline"]) < MIN_COHORT:
            continue
        cohorts[name] = {"recent": res["n_recent"], "baseline": res["n_baseline"]}
        trend_rows += [{"role_family": name, **t} for t in res["trend"]]
        if fam is None:
            # only surface terms that are actually rising; the full list stays in data/processed
            new_terms = [t for t in res["new_terms"]
                         if t["change_pts"] >= 2 and t["z"] >= 2 and t["recent_employers"] >= 5][:30]
    if trend_rows:
        write_csv(out / "skill_trend.csv", trend_rows, list(trend_rows[0]))
    if new_terms:
        write_csv(out / "new_terms.csv", new_terms, list(new_terms[0]))
    else:
        (out / "new_terms.csv").unlink(missing_ok=True)   # don't leave last week's list behind

    full = [r for r in jobs if r["is_summary"] == "0"]
    meta = {
        "country": cc.upper(),
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "open_relevant_jobs": len(jobs),
        "live_jobs": sum(r.get("is_stale") != "1" for r in jobs),
        "stale_jobs": sum(r.get("is_stale") == "1" for r in jobs),
        "agency_jobs": sum(r.get("is_agency") == "1" for r in jobs),
        "full_ads": len(full),
        "employers": len({r["employer_name"].strip().lower() for r in jobs if r["employer_name"]}),
        "with_salary": sum(1 for r in jobs if r["salary_min_month"]),
        "sources": dict(Counter(r["all_sources"] for r in jobs)),
        "trend": {"date_field": args.date_field, "recent_days": args.recent_days,
                  "baseline_days": args.baseline_days, "source": "headcount", "cohorts": cohorts},
    }
    (out / "meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")

    print(f"Published to {out}: {len(jobs)} jobs ({len(full)} full ads), "
          f"{len(summary)} skill rows, {len(trend_rows)} trend rows, {len(new_terms)} new terms")
    for name, c in cohorts.items():
        print(f"  trend cohort {name:20} recent {c['recent']:4}  baseline {c['baseline']:4}")


if __name__ == "__main__":
    main()
