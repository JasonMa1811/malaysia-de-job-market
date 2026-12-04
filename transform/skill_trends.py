"""Skill trends: which skills are rising, and which new terms are showing up.

Reads data/processed/jobs_clean.csv (output of transform_jobs.py), relevant full ads only.

1. skill_trend.csv  - share of each known skill in RECENT ads vs BASELINE ads,
                      the change in points, and a z-score (|z| >= 2 = probably real, not noise).
   * = likely real after correcting for testing ~50 skills at once (Benjamini-Hochberg q < 0.10).
   For all roles the baseline is re-weighted to the recent role mix, so a shift in role mix
   (e.g. fewer data scientist ads) doesn't show up as a skill trend.
2. new_terms.csv    - tool-like words/phrases in recent ads that the SKILLS dictionary
                      does NOT know yet. Review it, and add real tools to SKILLS in transform_jobs.py.

Cohorts (by --date-field):
    recent   = posted in the last --recent-days (default 60)
    baseline = posted --recent-days to --baseline-days ago (default 60 to 365)
    Older than --baseline-days is ignored (old evergreen requisitions).

Today: --date-field job_posted_at_utc (when the employer posted it).
Later, once weekly runs pile up: --date-field first_seen_at (when YOUR pipeline first saw it),
which is the cleaner time series because every job is measured the same way.
Closed jobs (is_open=0) are INCLUDED here on purpose: dropping them would leave only
long-open, hard-to-fill roles in the older cohort (survivorship bias).

Run from the project root:
    python transform/skill_trends.py
    python transform/skill_trends.py --family data_engineer
    python transform/skill_trends.py --recent-days 30 --baseline-days 180
    python transform/skill_trends.py --country JP
"""
import argparse
import csv
import math
import re
import sys
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from transform_jobs import SKILLS  # noqa: E402  same dictionary as the main transform

PROCESSED = Path("data/processed")

# words that look like proper nouns in job ads but are not skills
STOP = set("""
a an and are as at be by for from has have in is it its of on or our the this to we with you your will
about across all also any can do etc into more must not other over such their they through up use using
who within work working years year team teams role roles job company client clients business new
experience experienced strong good excellent ability knowledge skills skill understanding including
responsibilities requirements qualifications preferred required plus minimum degree bachelor master
equivalent related field computer science engineering information technology management manager senior
junior lead principal associate assistant intern internship data analyst analytics engineer scientist
malaysia malaysian kuala lumpur selangor penang johor petaling jaya asia apac singapore global regional
monday friday january february march april may june july august september october november december
english mandarin chinese malay bahasa cantonese full time part contract permanent hybrid remote office
we're you'll you're what why how where when key main core please apply benefits salary
e.g i.e description equal opportunity employer
""".split())

# Reviewed in new_terms.csv and judged NOT a skill (Six Sigma, company names, places...).
# Workflow: each review, real tools go to SKILLS in transform_jobs.py, the rest go here.
IGNORE_TERMS = {t.lower() for t in """
Microsoft AI AI-driven Type Accountabilities Economics Apps Fortune Sigma Australia Flex Jalan
PowerPoint Facebook Delta Lambda S3
CD Google LinkedIn AI-ready Twitter Instagram TikTok QC LRT SharePoint CI North Philippines BAU SOPs JSON SLAs Unity East ROI Hong Kong Germany Confluence
""".split()}

TOKEN = re.compile(r"\b[A-Za-z][A-Za-z0-9+#.\-]*[A-Za-z0-9+#]\b|\b[A-Z]\b")
# bigram of two capitalised tokens, e.g. "Unity Catalog", "Microsoft Fabric", "Vertex AI"
BIGRAM = re.compile(r"\b([A-Z][A-Za-z0-9+#]+)\s+([A-Z][A-Za-z0-9+#]+)\b")


def parse_day(value):
    try:
        return datetime.fromisoformat((value or "")[:10]).date()
    except ValueError:
        return None


def z_score(k1, n1, k2, n2):
    """Two-proportion z-test: is p1 really different from p2, or just small-sample noise?"""
    if not n1 or not n2:
        return 0.0
    p = (k1 + k2) / (n1 + n2)
    se = math.sqrt(p * (1 - p) * (1 / n1 + 1 / n2))
    return (k1 / n1 - k2 / n2) / se if se else 0.0


def known_skill(term):
    return any(pattern.search(term) for _, pattern in SKILLS.values())


SENT_START = re.compile(r"(?:^|[.!?:;•\-*\n]\s*|\s{2,})$")


def case_stats(texts):
    """Per lowercase word: how often it is written lowercase vs Capitalised mid-sentence.
    Real tools ("Kafka", "Snowflake") are Capitalised mid-sentence and rarely lowercase;
    ordinary words ("Manage", "Platform") are capitalised only at the start of bullets."""
    lower, mid_cap = Counter(), Counter()
    for text in texts:
        for m in TOKEN.finditer(text):
            tok = m.group().strip(".-")
            low = tok.lower()
            if tok == low:
                lower[low] += 1
            elif not SENT_START.search(text[max(0, m.start() - 3):m.start()]):
                mid_cap[low] += 1
    return lower, mid_cap


def looks_like_name(term, lower, mid_cap):
    for word in term.lower().split():
        total = lower[word] + mid_cap[word]
        if not total or mid_cap[word] < 3 or lower[word] / total > 0.2:
            return False
    return True


def candidate_terms(text):
    """Tool-looking terms: capitalised / camelCase / acronyms, plus capitalised bigrams."""
    terms = set()
    for tok in TOKEN.findall(text):
        low = tok.lower().strip(".-")
        if low in STOP or low in IGNORE_TERMS or len(low) < 2 or low.isdigit():
            continue
        # keep: Capitalised, ALLCAPS acronyms (2-6), camelCase, or has + # . inside (C#, Node.js)
        if tok[0].isupper() or re.search(r"[a-z][A-Z]|[+#.]", tok):
            terms.add(tok.strip(".-"))
    for a, b in BIGRAM.findall(text):
        if not {a.lower(), b.lower()} & (STOP | IGNORE_TERMS):
            terms.add(f"{a} {b}")
    return terms


def main(argv=None):
    ap = argparse.ArgumentParser(description="Rising skills and new terms")
    ap.add_argument("--country", default="MY", type=str.upper,
                    help="reads data/processed/<cc>/jobs_clean.csv for non-MY (default: %(default)s)")
    ap.add_argument("--input", help="default: jobs_clean.csv of --country; outputs go next to it")
    ap.add_argument("--date-field", default="job_posted_at_utc",
                    choices=["job_posted_at_utc", "first_seen_at"])
    ap.add_argument("--recent-days", type=int, default=60)
    ap.add_argument("--baseline-days", type=int, default=365)
    ap.add_argument("--family", help="only one role_family, e.g. data_engineer")
    ap.add_argument("--source", default="headcount", choices=["headcount", "jsearch", "all"],
                    help="default headcount: one fixed query over all ages, so recent vs baseline is "
                         "like-for-like. JSearch only has recent ads from DE-heavy queries, which "
                         "would fake a trend (default: %(default)s)")
    ap.add_argument("--min-employers", type=int, default=3,
                    help="new term must appear at >= this many employers (default: %(default)s)")
    args = ap.parse_args(argv)
    base = PROCESSED if args.country == "MY" else PROCESSED / args.country.lower()
    args.input = Path(args.input) if args.input else base / "jobs_clean.csv"
    out_dir = args.input.parent
    if not args.input.exists():
        raise SystemExit(f"{args.input} not found. Run: python transform/transform_jobs.py --country {args.country}")

    today = date.today()
    recent_from = today - timedelta(days=args.recent_days)
    base_from = today - timedelta(days=args.baseline_days)

    with open(args.input, newline="", encoding="utf-8-sig") as f:
        rows = [r for r in csv.DictReader(f)
                if r["is_relevant"] in ("1", "True") and r["is_summary"] not in ("1", "True")
                and (not args.family or r["role_family"] == args.family)
                and (args.source == "all" or args.source in r["all_sources"].split(";"))]

    cohorts = {"recent": [], "baseline": []}
    for r in rows:
        d = parse_day(r.get(args.date_field))
        if not d or d < base_from:
            continue
        cohorts["recent" if d >= recent_from else "baseline"].append(r)
    n_rec, n_base = len(cohorts["recent"]), len(cohorts["baseline"])

    label = ", ".join(x for x in (args.family, f"source={args.source}") if x)
    print(f"Full relevant ads ({label}), by {args.date_field}:")
    for name, rs in cohorts.items():
        mix = Counter(r["all_sources"] for r in rs)
        print(f"  {name:8} {len(rs):4}  sources: {dict(mix)}")
    if n_rec < 20 or n_base < 20:
        print("  Warning: a cohort has < 20 ads, trends will be noisy.")
    if not n_rec or not n_base:
        if args.date_field == "first_seen_at" and not n_base:
            raise SystemExit("All jobs were first seen in the last --recent-days, so there is no history yet. "
                             "Keep the weekly runs going, then try e.g. --recent-days 14 --baseline-days 90.")
        raise SystemExit("Need ads in both cohorts. Try a larger --recent-days or --baseline-days.")

    # ---------- 1. known skills: recent vs baseline ----------
    # All roles: the role mix shifts between cohorts (e.g. fewer data scientist ads recently), which
    # alone moves skills like R or ML. So the baseline is re-weighted to the recent role mix
    # (direct standardisation); per-role runs (--family) don't need it.
    mix = Counter(r["role_family"] for r in cohorts["recent"])
    by_fam = defaultdict(list)
    for r in cohorts["baseline"]:
        by_fam[r["role_family"]].append(r)
    adjust = not args.family and all(by_fam[f] for f in mix)

    def has(r, skill):
        return skill in r["skills"].split(";")

    trend = []
    for skill in SKILLS:
        k1 = sum(has(r, skill) for r in cohorts["recent"])
        k2 = sum(has(r, skill) for r in cohorts["baseline"])
        if k1 + k2 < 5:
            continue
        p1, p2_raw = k1 / n_rec, k2 / n_base
        p2 = (sum(mix[f] / n_rec * sum(has(r, skill) for r in by_fam[f]) / len(by_fam[f]) for f in mix)
              if adjust else p2_raw)
        trend.append({
            "skill": skill, "category": SKILLS[skill][0],
            "recent_ads": k1, "recent_pct": round(100 * p1, 1),
            "baseline_ads": k2, "baseline_raw_pct": round(100 * p2_raw, 1), "baseline_pct": round(100 * p2, 1),
            "change_pts": round(100 * (p1 - p2), 1),
            "z": round(z_score(k1, n_rec, round(p2 * n_base), n_base), 2),
        })
    # ~50 skills are tested at once, so a few |z| >= 2 hits are expected by pure chance.
    # Benjamini-Hochberg q-value: "likely real" only when q < 0.10.
    m = len(trend)
    order = sorted(range(m), key=lambda i: math.erfc(abs(trend[i]["z"]) / math.sqrt(2)))
    running = 1.0
    for rank in range(m, 0, -1):
        i = order[rank - 1]
        running = min(running, math.erfc(abs(trend[i]["z"]) / math.sqrt(2)) * m / rank)
        trend[i]["q"] = round(running, 3)
        # never "likely real" on tiny groups: the z-test isn't valid with a handful of ads
        trend[i]["likely_real"] = running < 0.10 and min(n_rec, n_base) >= 20
    trend.sort(key=lambda t: t["change_pts"], reverse=True)

    # ---------- 2. new terms the dictionary doesn't know ----------
    lower, mid_cap = case_stats(r["job_description"] for r in rows)
    term_docs = {c: Counter() for c in cohorts}
    term_emps = defaultdict(set)
    for c, rs in cohorts.items():
        for r in rs:
            for t in candidate_terms(r["job_description"]):
                term_docs[c][t] += 1
                if c == "recent":
                    term_emps[t].add(r["employer_name"].lower())
    new_terms = []
    for t, k1 in term_docs["recent"].items():
        emps = len(term_emps[t])
        if emps < args.min_employers or known_skill(t) or not looks_like_name(t, lower, mid_cap):
            continue
        k2 = term_docs["baseline"][t]
        new_terms.append({
            "term": t, "recent_ads": k1, "recent_employers": emps,
            "recent_pct": round(100 * k1 / n_rec, 1),
            "baseline_ads": k2, "baseline_pct": round(100 * k2 / n_base, 1),
            "change_pts": round(100 * (k1 / n_rec - k2 / n_base), 1),
            "z": round(z_score(k1, n_rec, k2, n_base), 2),
        })
    new_terms.sort(key=lambda t: (t["change_pts"], t["recent_ads"]), reverse=True)

    suffix = f"_{args.family}" if args.family else ""
    for name, data in (("skill_trend", trend), ("new_terms", new_terms)):
        path = out_dir / f"{name}{suffix}.csv"
        with path.open("w", newline="", encoding="utf-8-sig") as f:
            if data:
                w = csv.DictWriter(f, fieldnames=list(data[0]))
                w.writeheader()
                w.writerows(data)

    note = ", baseline re-weighted to recent role mix" if adjust else ""
    print(f"\nRising skills (recent {n_rec} vs baseline {n_base} ads{note}; * = likely real, q < 0.10):")
    for t in trend[:10]:
        print(f"  {t['change_pts']:+6.1f} pts  {t['baseline_pct']:5.1f}% -> {t['recent_pct']:5.1f}%"
              f"  {'*' if t['likely_real'] else ' '} {t['skill']}")
    print("\nFalling skills:")
    for t in trend[-5:][::-1]:
        print(f"  {t['change_pts']:+6.1f} pts  {t['baseline_pct']:5.1f}% -> {t['recent_pct']:5.1f}%"
              f"  {'*' if t['likely_real'] else ' '} {t['skill']}")
    print(f"\nTop new terms not in SKILLS (>= {args.min_employers} employers, review by eye):")
    for t in new_terms[:25]:
        print(f"  {t['recent_ads']:3} ads / {t['recent_employers']:2} employers"
              f"  ({t['change_pts']:+5.1f} pts)  {t['term']}")
    print(f"\nWrote skill_trend{suffix}.csv, new_terms{suffix}.csv to {out_dir}")
    return {"n_recent": n_rec, "n_baseline": n_base, "trend": trend, "new_terms": new_terms}


if __name__ == "__main__":
    main()
