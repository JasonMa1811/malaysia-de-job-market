# Malaysia Data Job Market

![Weekly refresh](https://github.com/JasonMa1811/malaysia-de-job-market/actions/workflows/weekly.yml/badge.svg)

**What do Malaysian employers actually ask for in data roles?** A weekly pipeline that collects open data
engineering, analytics engineering, data analyst, BI and data science job ads, cleans and deduplicates them,
and measures which skills are in demand and which are rising.

**Live dashboard:** [https://malaysia-de-job-market-3q9tbqelarmtbmdun5pogk.streamlit.app/](https://malaysia-data-jobs.streamlit.app/)

<!-- Add a screenshot: save it as docs/dashboard.png and uncomment the line below -->
<!-- ![Dashboard](docs/dashboard.png) -->

---

## Key findings (December 2026 snapshot)

| | |
|---|---|
| Open data jobs | **439** across 270 employers (338 with a full job description) |
| Role mix | Data Engineer 168 (38%), Data Analyst 122, Data Scientist 85, BI 41, Analytics Engineer 23 |
| Data Engineer stack | SQL 76%, ETL/ELT 74%, Python 62%, Data Modelling 60%, Azure 50%, Databricks 41%, AWS 38% |
| Cloud (all roles) | Azure 24% of ads, AWS 18%, GCP 14% |
| GenAI / LLM | Mentioned in 20% of full ads; 40% of data scientist ads |
| Location | 81% of jobs with a stated location are in Kuala Lumpur or Selangor |
| Salary | Only 4% of ads state pay, so salary is shown as illustrative only |

Early trend signals (recent ads vs older ads still open): Data Quality +14 pts, GenAI +13 pts, Databricks +11 pts.
None passes a multiple-testing correction yet; these become reliable as weekly history builds up.

---

## Architecture

```mermaid
flowchart LR
    A[Headcount Labs Jobs API<br/>company career sites / ATS] --> C
    B[JSearch on RapidAPI<br/>Google for Jobs] --> C
    C[Bronze<br/>raw API JSON, append-only] --> D[Silver<br/>one row per job, incremental upsert<br/>first_seen_at / last_seen_at / closed]
    D --> E[Gold<br/>dedup, role classification,<br/>skill extraction, salary]
    E --> F[Trends<br/>recent vs older ads,<br/>new-term detection]
    E --> G[Publish<br/>small tables, no descriptions]
    F --> G
    G --> H[Streamlit dashboard]
    S[GitHub Actions<br/>every Monday 09:17 MYT] -.runs.-> C
```

- **Bronze**: every API response saved as raw JSON (gzipped), so any step can be rebuilt.
- **Silver**: one row per job per source, upserted on a stable job ID. Keeps `first_seen_at`, and marks jobs
  that disappear from a full pull as `not_seen` (closed), so history survives across runs.
- **Gold**: cross-source deduplication, role classification, skill extraction, salary normalisation.
- **Storage**: code and published tables live in this repo; bronze and silver live in a separate private repo
  (job descriptions are the employers' text and are not republished).

---

## Method

**Sources.** Headcount Labs (jobs from company career sites and ATS systems such as Workday, SuccessFactors,
Greenhouse) and JSearch (Google for Jobs). Only 14 of 439 jobs appear in both, so the sources are complementary.
JobStreet, LinkedIn and MyFutureJobs are not used: their terms and robots.txt do not allow automated collection.

**Deduplication.** Two rows are the same job if they share title + employer, or title + an identical full
description (catches employer-name variants such as "EY" / "Ernst & Young"). 833 silver rows become 619 jobs.

**Role classification.** Ordered title rules: noise (data centre, field engineering, training courses) first,
then data scientist / ML (including ML, MLOps and AI engineers), analytics engineer, data engineer (including
data architects), BI, data analyst (including data governance and stewardship), and data leadership for generic titles such as
"Head of Data" or "Data Lead". Each job also gets a seniority level from its title. Japanese titles are supported for
multi-country runs. A manual sample check found about 93% precision.

**Skill shares.** About 60 skills matched with regex on **full ads only**: aggregator summaries rarely list
tools, so including them would understate every skill. Shares are recomputed by hand in validation.

**Trends.** Skill share in ads posted in the last 60 days vs 60 to 365 days ago:
- all-roles trends re-weight older ads to the recent role mix, so a shift in role mix is not mistaken for a skill trend;
- ~60 skills are tested at once, so a trend is only marked "likely real" after a Benjamini-Hochberg correction (q < 0.10);
- older ads that are still open skew toward hard-to-fill roles; once weekly history exists, trends switch to the
  date each job was first seen (`--date-field first_seen_at`).

**Requirements.** Read from full ads with regex: years of experience = the lowest number asked ("3-5 years" counts
as 3, "fresh graduates welcome" as 0); degree = the lowest level in the education sentence ("Bachelor's or Master's"
counts as Bachelor with Master's preferred); degree fields only from that sentence, so "experience in data analytics"
is not read as a degree. "Degree of accuracy" and "master data" are excluded.

**New terms.** Tool-like words in recent ads that the skill dictionary doesn't know yet, seen at 3+ employers.
Reviewed by hand each week: real tools are added as skills (this is how Copilot, FastAPI, MDM and others were added),
the rest go to an ignore list.

---

## Dashboard

- **Overview**: KPIs, auto-generated key findings, jobs by role, state and employer
- **Check my skills**: pick your skills, get a match score per role, the top skills to learn next, and the jobs that fit
  you best (filter by your level and years of experience)
- **Requirements**: years of experience asked (by role and by level), minimum degree, Master's-preferred share,
  and the degree fields employers list
- **Skills by role**: top skills per role, a role-by-skill heatmap, a two-role comparison, and skills by seniority
  (Intern/Junior to Manager/Head, from the job title)
- **Rising skills**: recent vs older ads, with significance marking
- **Job explorer**: filter by role, level, state, required skills, keyword or manufacturing/semiconductor, with apply links
- **Salary**: the few ads that state pay, as monthly MYR ranges

---

## Repo structure

```
ingestion/
  ingest_headcount.py   Headcount Labs -> bronze + silver (--country, --date-posted, record guard)
  ingest_jsearch.py     JSearch -> bronze + silver (--date-posted, --max-calls quota guard)
  count_headcount.py    free count check before pulling
transform/
  transform_jobs.py     silver -> gold: dedup, classify, skills, salary
  skill_trends.py       rising skills + new-term detection
  publish.py            gold -> dashboard_data/ (no descriptions)
run_pipeline.py         runs all steps in order (used by GitHub Actions)
app.py                  Streamlit dashboard
dashboard_data/         published tables the dashboard reads
.github/workflows/      weekly refresh
```

---

## Run it locally

```bash
pip install -r requirements.txt

# API keys: put {"token": "..."} JSON files in ~/Documents/config/
#   rapid-api-key.json, headcountlabs-api-key.json
# or set RAPIDAPI_KEY and HEADCOUNTLABS_API_KEY environment variables

python run_pipeline.py              # ingest -> transform -> publish
streamlit run app.py
```

Useful options:

```bash
python ingestion/ingest_headcount.py --count-only            # free, check volume first
python ingestion/ingest_headcount.py --country JP            # another country, own silver file
python transform/skill_trends.py --family data_engineer      # trends for one role
python run_pipeline.py --skip-jsearch                        # save JSearch quota
```

---

## Limitations

- No JobStreet or LinkedIn, which carry a large share of Malaysian listings; coverage leans toward companies with
  their own career sites and jobs indexed by Google for Jobs.
- 23% of relevant jobs are short aggregator summaries; they count as jobs but not in skill shares.
- Salary: only 4% of ads state pay.
- Trends are early until several weeks of history exist; small roles (Analytics Engineer, BI) have small samples.
- Regex skill matching can miss unusual phrasing; the new-term review keeps the dictionary current.

---

## Tech

Python (requests, pandas), Streamlit + Altair, GitHub Actions, Headcount Labs Jobs API, JSearch (RapidAPI).
