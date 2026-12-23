# Malaysia Data Job Market

![Weekly refresh](https://github.com/JasonMa1811/malaysia-de-job-market/actions/workflows/weekly.yml/badge.svg)

Built by **Ma Chi Hong (Jason)**, data engineer in Kuala Lumpur.

**What do Malaysian employers actually ask for in data roles?** A weekly pipeline that collects open data
engineering, analytics engineering, data analyst, BI and data science job ads, cleans and deduplicates them,
and measures which skills are in demand and which are rising.

**Live dashboard:** https://malaysia-data-jobs.streamlit.app/
(Free hosting puts the app to sleep after ~12 hours without visitors. If you see "This app has gone to sleep",
click the wake-up button and give it about a minute.)

![Dashboard overview](docs/dashboard.png)

---

## Key findings (8 December 2026 snapshot)

| | |
|---|---|
| Live data jobs | **598** across 386 employers (403 with a full job description); stale ads (open 180+ days) excluded |
| Role mix | Data Engineer 193 (32%), Data Scientist / ML 178, Data Analyst 143, BI 51, Analytics Engineer 23, Data Leadership 10 |
| Data Engineer stack | ETL/ELT 76%, SQL 74%, Python 63%, Data Quality 62%, Data Modelling 59%, Data Governance 52%, Azure 51%, AWS 42%, Databricks 41% |
| Cloud (all roles) | Azure 25% of ads, AWS 22%, GCP 14% |
| GenAI / LLM | Mentioned in 29% of full ads; 60% of data scientist / ML ads |
| Experience asked | Typical ask is 3 years; Data Engineer 5 years, and only 1 of 64 DE ads accepts 0 to 1 years |
| Education | A Bachelor's is the minimum in 96% of ads that state a degree; Computer Science is the most named field |
| Location | 82% of jobs with a stated location are in Kuala Lumpur or Selangor |
| Salary | Only 4% of ads state pay, so salary is shown as illustrative only |

Early trend signals (all roles, recent vs older ads): Databricks +10 pts, GenAI / LLM +10 pts, AWS +8 pts,
Data Warehouse -10 pts. None passes a multiple-testing correction yet; these become reliable as weekly history builds up.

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
    E --> W[BigQuery raw<br/>load job]
    W --> M[dbt: staging -> star schema<br/>fct_job_posting, dim_employer,<br/>dim_skill, bridge_job_skill]
    M -.tests must pass.-> G
    T[Regression tests<br/>pytest] -.must pass.-> C
    S[GitHub Actions<br/>every Monday 09:17 MYT] -.runs.-> T
```

- **Bronze**: every API response saved as raw JSON (gzipped), so any step can be rebuilt.
- **Silver**: one row per job per source, upserted on a stable job ID. Keeps `first_seen_at`, and marks jobs
  that disappear from a full pull as `not_seen` (closed), so history survives across runs.
- **Gold**: cross-source deduplication, role classification, skill extraction, salary normalisation,
  ad-quality flags (agency, stale).
- **Warehouse**: gold is loaded into BigQuery and modelled with dbt into a star schema, with 37 data tests.
  A failed test stops the run before publishing, so a broken week never reaches the dashboard (see below).
- **CI**: the weekly Action runs the test suite first; if any rule breaks, nothing is published. If JSearch fails
  (e.g. monthly quota used up), the run carries on with Headcount data instead of stopping.
- **Storage**: code and published tables live in this repo; bronze and silver live in a separate private repo
  (job descriptions are the employers' text and are not republished).

---

## Method

**Sources.** Headcount Labs (jobs from company career sites and ATS systems such as Workday, SuccessFactors,
Greenhouse) and JSearch (Google for Jobs). Under 5% of jobs appear in both, so the sources are complementary.
JobStreet, LinkedIn and MyFutureJobs are not used: their terms and robots.txt do not allow automated collection.

**Deduplication.** Two rows are the same job if they share title + employer, or the same full ad text (letters and
digits only, 800+ characters), whatever the title or employer says. That catches aggregators that rename a job
(e.g. a Workable "Data Engineer" re-listed on Jooble as "Remote Data Engineer - AWS, Data Lakes & BI" under a
different employer name). The company's own copy is kept. 1,574 silver rows become 1,156 jobs.

**Role classification.** Ordered title rules: noise (data centre, field engineering, training courses) first,
then data scientist / ML (including ML, MLOps and AI engineers), analytics engineer, data engineer (including
data architects), BI, data analyst (including data governance and stewardship), and data leadership for generic titles such as
"Head of Data" or "Data Lead". Each job also gets a seniority level from its title. Japanese titles are supported for
multi-country runs. Every misclassified ad found by hand becomes a regression test (see `test/`).

**Accuracy check (AI-assisted, human-reviewed, Dec 2026).** 50 live jobs were picked at random. Claude did a first
pass on the ads it could open, then every row was checked by hand against the ad.
- *Role:* 36 of 43 checkable jobs marked correct (84%). Three of the "wrong" ones were roles grouped on purpose
  (Data Architect and Informatica developer count as Data Engineer, AI Engineer as Data Scientist / ML); counting
  those as correct and removing one duplicate ad gives **38 of 42 (90%)**.
- *Skills:* 30 of 37 marked correct (81%). This is a lower bound: the review also counted missing soft skills and
  office tools (communication, PowerPoint, PDF), which are not part of the tech skill list.
- *Fixed after the check:* a duplicate ad that differed only in employer spacing ("Advanced Energy" /
  "AdvancedEnergy"), and "Data Analyst: ... Dashboards" titles that were labelled BI. Both are now regression tests.
- *Not checked:* 7 of the 50 ads (closed, or the page showed no job text).

**Ad-quality rules.**
- *Gig / AI-training work* titled "Data Analyst" (map and search raters, per-task contractors) is excluded.
- *Agency ads* (recruiters and outsourcing firms posting for a client, found by name or "our client" in the text,
  about 8% of jobs) are kept in all stats but flagged, and left out of the "top hiring employers" chart.
- *Stale ads* still listed 180+ days after posting (evergreen or CV-collecting ads) are left out of every chart
  and shown in the job explorer only on request.
- *Posting dates*: when JSearch gives no date, it is read from "N days ago"; failing that, the explorer shows the
  date the ad was first seen (only for ads found after the initial backfill, so old ads never look new).
- *Added date*: the job explorer sorts by the day the pipeline first saw an ad, so each week's new finds come first even
  if the employer posted them earlier. When copies of a job are merged, the earliest first-seen date is kept.

**Soft skills.** Communication, presentation / storytelling, stakeholder management, problem solving, teamwork,
leadership, attention to detail and business acumen are read from full ads into their own column and chart. They
are kept apart from the tech skills, so they never change tech skill shares, match scores or trends. Machine-learning
algorithm names (random forest, XGBoost, regression models ...) count under Machine Learning rather than one by one.

**Skill shares.** About 70 skills matched with regex on **full ads only**: aggregator summaries rarely list
tools, so including them would understate every skill. Shares are recomputed by hand in validation.

**Trends.** Skill share in ads posted in the last 60 days vs 60 to 365 days ago:
- all-roles trends re-weight older ads to the recent role mix, so a shift in role mix is not mistaken for a skill trend;
- ~70 skills are tested at once, so a trend is only marked "likely real" after a Benjamini-Hochberg correction (q < 0.10);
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

## Warehouse (BigQuery + dbt)

Python collects and cleans the ads; SQL owns the model. After the transform step,
`warehouse/load_bigquery.py` loads the gold tables into a raw BigQuery dataset as-is (all STRING), and dbt
types, models and tests them:

```
raw (load job)             staging (views)          marts (tables)
jobs_clean      ───────►   stg_jobs        ───────► fct_job_posting    one row per deduplicated job ad
                           stg_job_skills  ──┐      dim_employer       one row per employer (name variants merged)
skills          ───────►   stg_skills      ──┼────► dim_skill          one row per skill in the dictionary
                                             └────► bridge_job_skill   job x skill (many-to-many)
skill_summary   ───────►   stg_skill_summary        mart_skill_demand  skill share of live jobs, per role
```

- **Staging** casts types, turns `1`/`0` flags into booleans and normalises 30+ spellings of employment type
  ("Full time", "FULL_TIME", "Full-time, Permanent" ...) into five values.
- **`fct_job_posting.is_live`** (relevant role, still open, not stale) is the filter behind every dashboard number.
- **Tests** (37): keys unique and not null, foreign keys between fact, dimensions and bridge, accepted values for
  role and seniority, and no rows lost in the skill join. Two custom checks:
  - *Reconciliation*: `mart_skill_demand`, rebuilt in SQL from the star schema, must match the Python
    pipeline's skill counts exactly, for every role and skill.
  - *Volume gate*: fail if live jobs drop below 300 (a normal week has about 600), which usually means an API changed.
- **Freshness**: `dbt source freshness` warns if no new ad has been seen for 8 days, which catches a pipeline
  that runs green but has quietly stopped finding jobs.
- Uses only load jobs, views and `CREATE OR REPLACE TABLE`, so it runs in the free BigQuery sandbox.

**Setup (once).** Create a GCP project, a service account with *BigQuery Data Editor* and *BigQuery Job User*,
and add its JSON key as the `GCP_SA_KEY` Actions secret. Until that secret exists the warehouse steps are skipped
and the rest of the pipeline runs as before.

---

## Dashboard

- **Overview**: KPIs, auto-generated key findings, jobs by role, state and employer
- **Check my skills**: pick your skills, get a match score per role, the top skills to learn next, and the jobs that fit
  you best (filter by your level and years of experience)
- **Requirements**: years of experience asked (by role and by level), minimum degree, Master's-preferred share,
  the degree fields employers list, and the soft skills ads ask for
- **Skills by role**: top skills per role, a role-by-skill heatmap, a two-role comparison, and skills by seniority
  (Intern/Junior to Manager/Head, from the job title)
- **Rising skills**: recent vs older ads, with significance marking
- **Job explorer**: filter by role, level, state, required skills, keyword or manufacturing/semiconductor;
  hide agency ads or show stale ones; apply links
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
warehouse/
  load_bigquery.py      gold CSVs -> BigQuery raw dataset
dbt/
  models/staging/       sources, typing and cleaning (views)
  models/marts/         fct_job_posting, dim_employer, dim_skill, bridge_job_skill, mart_skill_demand
  tests/                reconciliation and volume checks, plus small generic tests
test/
  test_transform_jobs.py  regression tests for the classification, skill and requirement rules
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

python -m pytest -q                 # regression tests
python run_pipeline.py              # ingest -> transform -> publish
streamlit run app.py
```

Warehouse (optional, needs a GCP project):

```bash
pip install -r requirements-warehouse.txt
gcloud auth application-default login
export GOOGLE_CLOUD_PROJECT=your-project-id

python warehouse/load_bigquery.py   # gold -> BigQuery (job_market_raw dataset)
cd dbt && dbt build --profiles-dir .  # models + tests (job_market dataset)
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
- Recruiter ads list the agency as employer, not the client company (flagged as agency ads).
- JSearch's free plan allows 200 calls a month; when it runs out the weekly run uses Headcount only.
- GitHub's scheduled runs can start hours late on busy days.

---

## Tech

Python (requests, pandas), BigQuery, dbt, Streamlit + Altair, GitHub Actions, Headcount Labs Jobs API, JSearch (RapidAPI).
