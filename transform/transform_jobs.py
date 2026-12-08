"""Transform silver jobs into analysis-ready (gold) tables.

Input : data/processed/jobs.csv            (silver, from ingest_jsearch.py)
        data/processed/jobs_headcount.csv   (silver, from ingest_headcount.py, if present)
Output: data/processed/jobs_clean.csv       one row per deduped job, with role_family,
                                            relevance, salary and skill columns
        data/processed/job_skills.csv       long format: one row per job x skill
        data/processed/skill_summary.csv    % of jobs asking for each skill, per role family

Run from the project root:
    python transform/transform_jobs.py                 # Malaysia (JSearch + Headcount)
    python transform/transform_jobs.py --country JP    # reads jobs_headcount_jp.csv, writes data/processed/jp/

Regexes are compiled with re.ASCII so \b works next to Japanese text ("SQLの経験" still matches SQL).
"""
import argparse
import csv
import hashlib
import re
from datetime import datetime, timedelta, timezone
from collections import Counter, defaultdict
from pathlib import Path

# ---------- role classification (by title, first match wins) ----------
# Order matters: noise is checked first, then the most specific roles.
ROLE_RULES = [
    ("noise", r"data\s*cent(er|re)|facilit|chargeman|electrical engineer|civil|structural|commissioning"
              r"|cabling|\belv\b|field service|hardware engineer|failure analysis|\bfa engineer"
              r"|metrology|epitaxy|yield|process engineer|quality engineer|reliability engineer"
              r"|chemical|laborator|costing engineer|equipment|signal integrity|\behs\b"
              r"|product engineer|\bnpi\b|reservoir|sales engineer|\boem\b|field deployment|warranty|field quality"
              r"|training|participant|\bhrd[cf]\b|データセンター"),
    ("other", r"backend|full[- ]?stack|software engineer|software / ai|identity|cloud (platform )?engineer"
              r"|site reliability|application support|application engineer|security engineer"
              r"|team manager|engineering support|engineering data|data services|database"
              r"|business operations intern|service platform|digital solutions"
              r"|sales manager|head of sales|business development|transcript|task creator"
              r"|data protection|supply planner|compensation analyst|clinical data manag|data entry"),
    # ML / AI engineering roles are grouped with data science ("Data Scientist / ML" on the dashboard).
    # "Data & AI Engineer" is excluded here so it stays a data engineer role.
    ("data_scientist", r"data scien|scientist|machine learning|\bml engineer|mlops|\bml ops"
                       r"|(?<!& )(?<!and )(?<!data )\bai engineer|\bai/ml\b|\bml/ai\b|\bllm engineer|\bgenai engineer"
                       r"|artificial intelligence engineer|データサイエンティスト|機械学習"),
    ("analytics_engineer", r"analytics engineer|analytical engineer|analytics engineering|アナリティクスエンジニア"),
    ("data_engineer", r"data engineer|data engineering|\betl\b|data platform|data warehouse|\bedw\b"
                      r"|big data|databricks|informatica|snowflake|data architect|data ingestion"
                      r"|data pipeline|data factory|data (?:(?:&|and) )?ai engineer|data devops|データエンジニア|データ基盤"),
    # "dashboard" only as a job type ("Dashboard Developer"): "Data Analyst: Insights & Dashboards" stays an analyst
    ("bi", r"business intelligence|\bbi\b|power bi|dashboard (?:developer|engineer|specialist|designer)|\bsac\b"),
    ("data_analyst", r"data analy|analyst|analytics manager|data governance|data steward|data quality|master data"
                     r"|データアナリスト|データ分析|アナリスト"),
    # Generic data leadership titles that name no single function ("Head of Data", "Data Lead").
    # Function-specific leads ("Data Engineering Lead") are caught by the rules above.
    ("data_leadership", r"head of (?:data|analytics|ai\b)|\bhead,? data|chief data|\bcdo\b"
                        r"|director[^|]{0,25}(?:data|analytics)|(?:data|analytics)[^|]{0,25}director"
                        r"|\bvp[^|]{0,15}(?:data|analytics)|\bdata (?:&|and )?(?:analytics |ai )?lead\b"
                        r"|\banalytics lead\b|\bdata manager\b|data management lead"),
]
ROLE_RULES = [(name, re.compile(pat, re.I | re.A)) for name, pat in ROLE_RULES]
RELEVANT_ROLES = {"data_engineer", "analytics_engineer", "bi", "data_analyst", "data_scientist", "data_leadership"}

# Seniority from the title, first match wins (so "Senior Manager" is Manager/Head, "Senior Lead" is Lead).
# Malaysian "Assistant Manager" is usually a senior individual contributor, so it maps to Senior.
SENIORITY_RULES = [
    ("Intern/Junior", r"\binterns?\b|internship|\bjunior\b|\bjr\.?\b|graduate|trainee|entry[- ]level|\bfresh"),
    ("Senior", r"assistant manager|\basst\.? manager"),
    ("Manager/Head", r"\bhead\b|director|\bchief\b|\bvp\b|vice president|\bmanager\b|\bmgr\b|\bcdo\b"),
    ("Lead/Principal", r"\blead\b|principal|\bstaff\b|\barchitects?\b"),
    ("Senior", r"\bsenior\b|\bsr\.?\b|\bsnr\b"),
]
SENIORITY_RULES = [(name, re.compile(pat, re.I | re.A)) for name, pat in SENIORITY_RULES]
SENIORITY_ORDER = ["Intern/Junior", "Mid", "Senior", "Lead/Principal", "Manager/Head"]

# Aggregators send rewritten summaries instead of the full ad.
# Jooble is not here: its long texts are the original ad word for word (its short AI summaries
# are still caught by SUMMARY_CHARS below).
AGGREGATORS = {"jobleads", "trabajo.org", "talent.com", "expertini", "malaysia jobs expertini"}
SUMMARY_CHARS = 800

# Agency ads: a recruiter or outsourcing firm posting for a client (e.g. Fuku posting Hytech's job).
# Kept in all stats (they are real jobs), flagged so the explorer can show / hide them.
AGENCY_NAME = re.compile(r"agensi pekerjaan|recruit|staffing|headhunt|executive search|talent (?:search|solutions)"
                         r"|\b(?:randstad|hays|michael page|robert walters|adecco|manpower|kelly services|persol"
                         r"|two95|fuku|links international|charterhouse|ambition|morgan mckinley|kerry consulting"
                         r"|antal|monroe consulting)\b", re.I)
AGENCY_TEXT = re.compile(r"\bour client\b|on behalf of (?:our|a) client|for one of our clients", re.I)
# Stale ads: still listed 180+ days after posting (evergreen / CV-collecting ads).
# Left out of skill shares so the stats reflect live demand; still shown in the explorer behind a toggle.
STALE_DAYS = 180

# ---------- skills dictionary: name -> (category, regex) ----------
SKILLS = {
    # languages
    "SQL": ("language", r"\bsql\b|t-sql"),
    "Python": ("language", r"\bpython\b"),
    "R": ("language", r"\b(?:python|sql|statistics|sas|stata|spss|matlab)\s*(?:,|/|and|or)\s*r\b"
                      r"|\br\s*(?:,|/|and|or)\s*(?:python|sql)\b|\br programming\b|\brstudio\b"),
    "JavaScript / TypeScript": ("language", r"\bjavascript\b|\btypescript\b|\bnode\.?js\b"),
    "C# / .NET": ("language", r"(?<![a-z])c#|(?<![a-z])\.net\b|\bdotnet\b"),
    # skill phrasing only: "Degree in Statistics" is a degree requirement, not a skill
    "Statistics": ("concept", r"statistical (?:analysis|model|method|technique|testing|inference)"
                              r"|hypothesis test|\ba/b test|(?:knowledge|understanding|background) (?:of|in) statistics"
                              r"|applied statistics|statistics knowledge"),
    "Scala": ("language", r"\bscala\b"),
    "SAS": ("language", r"\bsas\b"),
    "Java": ("language", r"\bjava\b(?!script)"),
    # processing / big data
    "Spark / PySpark": ("processing", r"\b(?:py)?spark\b"),
    "Hadoop": ("processing", r"\bhadoop\b"),
    "Hive / Presto / Trino": ("processing", r"\bhive\b|\bpresto\b|\btrino\b|\bathena\b"),
    "Kafka": ("processing", r"\bkafka\b"),
    "Flink": ("processing", r"\bflink\b"),
    # platforms / warehouses
    "Databricks": ("platform", r"\bdatabricks\b"),
    "Snowflake": ("platform", r"\bsnowflake\b(?!\s*schemas?)"),   # "snowflake schema" is a modelling term
    "BigQuery": ("platform", r"\bbig\s?query\b"),
    "Redshift": ("platform", r"\bredshift\b"),
    "Azure SQL / Synapse": ("platform", r"\bsynapse\b|azure sql"),
    "Microsoft Fabric": ("platform", r"\bmicrosoft fabric\b|\bfabric\b"),
    "Delta Lake": ("platform", r"\bdelta lake\b|\bdelta tables?\b|delta live tables|\bdlt\b"),
    # orchestration / ETL tools
    "Airflow": ("orchestration", r"\bairflow\b"),
    "dbt": ("orchestration", r"\bdbt\b"),
    "Azure Data Factory": ("orchestration", r"\bdata factory\b|\badf\b"),
    "AWS Glue": ("orchestration", r"\bglue\b"),
    "Informatica": ("orchestration", r"\binformatica\b"),
    "Talend": ("orchestration", r"\btalend\b"),
    "SSIS": ("orchestration", r"\bssis\b"),
    "NiFi": ("orchestration", r"\bnifi\b"),
    "Prefect": ("orchestration", r"\bprefect\b"),
    # cloud
    "AWS": ("cloud", r"\baws\b|amazon web services"),
    "Azure": ("cloud", r"\bazure\b"),
    "GCP": ("cloud", r"\bgcp\b|google cloud"),
    # BI
    "Power BI": ("bi", r"\bpower\s?bi\b|\bdax\b"),
    "Tableau": ("bi", r"\btableau\b"),
    "Looker": ("bi", r"\blooker\b"),
    "Google Analytics / GA4": ("bi", r"\bga4\b|google analytics"),
    "Qlik": ("bi", r"\bqlik"),
    "Excel": ("bi", r"(?<!to )\bexcel\b(?! in\b| at\b)"),
    # devops
    "Git": ("devops", r"\bgit\b|github|gitlab"),
    "PowerShell": ("devops", r"\bpowershell\b"),
    "CI/CD": ("devops", r"ci\s*[/&-]\s*cd|\bci\s+and\s+cd\b|continuous integration|continuous deployment|continuous delivery"),
    "Docker": ("devops", r"\bdocker\b|container"),
    "Kubernetes": ("devops", r"kubernetes|\bk8s\b"),
    "Terraform": ("devops", r"\bterraform\b|infrastructure[- ]as[- ]code|\biac\b"),
    # ML / AI
    # algorithm names roll up into Machine Learning instead of being tracked one by one
    "Machine Learning": ("ml_ai", r"machine learning|\bml\b|deep learning|neural net|random forest|xgboost|lightgbm"
                                  r"|gradient boost|decision trees?|scikit|sklearn|(?:linear|logistic) regression"
                                  r"|regression models?|classification models?|classifiers?|k-means|clustering algorithms?"
                                  r"|機械学習"),
    "GenAI / LLM": ("ml_ai", r"\bllms?\b|generative ai|\bgen\s?ai\b|\brag\b|large language|copilot|openai|\bchatgpt\b|\bclaude\b|\bgemini\b|生成ai"),
    "TensorFlow / PyTorch": ("ml_ai", r"tensorflow|pytorch|keras"),
    "MLflow": ("ml_ai", r"\bmlflow\b"),
    "NLP": ("ml_ai", r"\bnlp\b|natural language processing"),
    "RPA / Power Platform": ("ml_ai", r"\brpa\b|uipath|power automate|robotic process|power ?apps|power platform"),
    # databases
    "PostgreSQL": ("database", r"postgre|\bpsql\b"),
    "MySQL / MariaDB": ("database", r"\bmysql\b|mariadb"),
    "Oracle": ("database", r"\boracle\b|pl/sql"),
    "SQL Server": ("database", r"sql server|\bmssql\b|t-sql|\btsql\b|\bssis\b|\bssms\b"),
    "Teradata": ("database", r"teradata"),
    "SAP HANA": ("database", r"\bhana\b"),
    "DB2": ("database", r"\bdb2\b"),
    "NoSQL / MongoDB": ("database", r"nosql|mongodb|cassandra|dynamodb|couchbase"),
    "Redis": ("database", r"\bredis\b"),
    "Elasticsearch": ("database", r"elasticsearch|opensearch"),
    # concepts
    "ETL / ELT": ("concept", r"\betl\b|\belt\b"),
    "Data Modelling": ("concept", r"data model|dimensional model|star schema|snowflake schema|データモデリング"),
    "Data Warehouse": ("concept", r"data warehous|\bedw\b|データウェアハウス"),
    "Data Lake / Lakehouse": ("concept", r"data lake|lakehouse|medallion"),
    "Data Quality": ("concept", r"data quality|data validation|データ品質"),
    "Data Governance": ("concept", r"data governance|data lineage|data catalog|unity catalog|\bgdpr\b|\bpdpa\b|データガバナンス"),
    # "real-time" alone is usually BI talk ("real-time dashboards / monitoring / insights"), so only count it
    # next to data-engineering words or as "real-time and batch"
    "Streaming / Real-time": ("concept", r"\bstreaming\b|real[- ]time (?:data|streaming|pipelines?|processing|ingestion"
                                         r"|analytics|events?|integration|systems?|inference|apis?)"
                                         r"|real[- ]time\)?\s*(?:and|or|/|&)\s*(?:batch|offline)"
                                         r"|batch\s*(?:and|or|/|&|\()\s*(?:near[- ])?real[- ]time"),
    "APIs / REST": ("concept", r"\bapis?\b|\brestful\b"),
    "FastAPI": ("language", r"\bfastapi\b"),
    "Master Data (MDM)": ("concept", r"\bmdm\b|master data"),
    # business systems (added from new_terms review, Dec 2026)
    "Salesforce": ("business_system", r"\bsalesforce\b"),
    "SAP / ERP": ("business_system", r"\bsap\b|\berp\b"),
    "CRM": ("business_system", r"\bcrm\b"),
}
SKILLS = {name: (cat, re.compile(pat, re.I | re.A)) for name, (cat, pat) in SKILLS.items()}

# ---------- salary parsing ----------
NUM = r"(\d{1,3}(?:\.\d{3})+(?:,\d{2})?|\d{1,3}(?:,\d{3})+(?:\.\d{2})?|\d+(?:\.\d+)?)\s?(k)?"
SALARY_RANGE = re.compile(rf"(?:rm|myr)\s?{NUM}\s*(?:-|–|to|and)\s*(?:rm|myr)?\s?{NUM}", re.I)
SALARY_SINGLE = re.compile(rf"(?:rm|myr)\s?{NUM}", re.I)
ANNUAL_HINT = re.compile(r"annum|annual|per year|a year|yearly|p\.a\.|/year", re.I)
MONTHLY_HINT = re.compile(r"month|/mth|\bmonthly\b", re.I)
JUNK = re.compile(r"#J-\d+-Ljbffr|\[HIDDEN TEXT\]", re.I)


def to_number(num, k):
    if re.fullmatch(r"\d{1,3}(?:\.\d{3})+(?:,\d{2})?", num):  # European style: 4.200,00
        num = num.split(",")[0].replace(".", "")
    value = float(num.replace(",", ""))
    return value * 1000 if k else value


def structured_salary(r):
    """Headcount pay object -> monthly MYR. Only MYR is used (no currency conversion)."""
    lo, hi = r.get("job_min_salary") or "", r.get("job_max_salary") or ""
    if not lo or (r.get("job_salary_currency") or "").upper() != "MYR":
        return None
    per_month = {"month": 1, "year": 1 / 12, "hour": 173.33}.get((r.get("job_salary_period") or "").lower())
    if per_month is None:
        return None
    low = float(lo) * per_month
    high = float(hi or lo) * per_month
    if not (1500 <= low <= 80000):
        return None
    return round(low), round(high), "structured", f"{lo}-{hi or lo} MYR/{r['job_salary_period']}"


def parse_salary(text):
    """Return (min_monthly, max_monthly, salary_type, matched_text) or Nones."""
    for pattern, kind in ((SALARY_RANGE, "range"), (SALARY_SINGLE, "single")):
        for m in pattern.finditer(text):
            after = text[m.end():m.end() + 40]
            if re.match(r"\s*(?:billion|million|mil\b|bil\b)", after, re.I):
                continue  # company revenue, not salary
            groups = m.groups()
            low = to_number(groups[0], groups[1])
            high = to_number(groups[2], groups[3]) if kind == "range" else low
            if kind == "range" and groups[3] and not groups[1]:
                low *= 1000  # "RM 8 - 12k"
            context = text[max(0, m.start() - 15):m.end() + 40]
            annual = bool(ANNUAL_HINT.search(context)) or (not MONTHLY_HINT.search(context) and high >= 40000)
            if annual:
                low, high = low / 12, high / 12
            if not (1500 <= low <= 80000 and 1500 <= high <= 80000):
                continue  # not a plausible monthly salary
            before = text[max(0, m.start() - 12):m.start()].lower()
            salary_type = "cap" if kind == "single" and "up to" in before else kind
            return round(low), round(high), salary_type, m.group(0)
    return None, None, None, None


# ---------- helpers ----------
DEGREE_NOTE = re.compile(r"\((?:bachelor|degree|diploma)[^)]*\)", re.I)


def classify(title):
    # "Internship ... (Bachelor in Computer Science/Data Science)" is about the degree, not the role
    title = DEGREE_NOTE.sub("", title or "")
    for name, pattern in ROLE_RULES:
        if pattern.search(title):
            return name
    return "other"


def role_family(title, description=""):
    """classify() by title, then drop gig / AI-training task work posted as data jobs."""
    role = classify(title)
    if role in RELEVANT_ROLES and GIG_WORK.search(f"{title}\n{description or ''}"):
        return "other"
    return role


def seniority(title):
    title = DEGREE_NOTE.sub("", title or "")
    return next((name for name, pattern in SENIORITY_RULES if pattern.search(title)), "Mid")


# ---------- requirements: years of experience, degree, industry ----------
YEARS = re.compile(r"(?<![\d.])(\d{1,2})\s*(?:\+|plus)?\s*(?:(?:-|–|to)\s*(\d{1,2})\s*)?(?:\+\s*)?years?(?:'s|’s)?"
                   r"\s*(?:of\s+)?(?:[\w/&,-]+\s+){0,5}?(?:experience|exp\b)", re.I)
# years stated AFTER the word experience, in the same bullet:
# "Experience in a SOC ... (minimum 3 years)", "Experience: 5+ years", "experience of at least 4 years"
YEARS_AFTER = re.compile(r"\bexperience\b(?:[^\n•;.]{0,200}?(?:minimum|min\.?|at least)\s*(?:of\s*)?|\s*[:–-]\s*)"
                         r"(\d{1,2})\s*\+?\s*(?:years?|yrs?)\b", re.I)
FRESH = re.compile(r"fresh graduates?(?: are)? (?:welcome|encouraged|may|are welcome)|no (?:prior )?experience (?:required|needed)",
                   re.I)
# an education clause: from a degree word to the end of that bullet / sentence, cut before "experience"
# "degree of accuracy" and "master data" are not education
_DEGREE = r"\bdegree\b(?!\s+of\s+(?!(?:science|computer|engineering|information|mathem|statist|business)))"
_MASTER = r"\bmaster'?s?\b(?!\s*data)"
EDU_CLAUSE = re.compile(rf"(?:bachelor|{_MASTER}|{_DEGREE}|diploma|ph\.?\s?d|doctorate|postgraduate|undergraduate|\bmba\b|\bb\.?sc|\bm\.?sc)"
                        r"[^\n•;]{0,220}", re.I)
DEGREE_LEVELS = [  # lowest first; the lowest level an ad mentions is its minimum
    ("Diploma", r"\bdiploma\b"),
    ("Bachelor", rf"bachelor|{_DEGREE}|\bb\.?sc\b|\bbs\b|undergraduate"),
    ("Master", rf"{_MASTER}|\bm\.?sc\b|\bmba\b|postgraduate"),
    ("PhD", r"\bph\.?\s?d\b|doctorate"),
]
DEGREE_LEVELS = [(n, re.compile(p, re.I)) for n, p in DEGREE_LEVELS]
DEGREE_FIELDS = {
    "Computer Science": r"computer science|computing",
    "IT / Information Systems": r"information technology|information systems|\bict\b|\bit\b(?=\s*(?:,|/|or|and|degree))",
    "Data Science / Analytics": r"data science|data analytics|business analytics|analytics\b(?=\s*(?:,|/|or|and))",
    "Statistics": r"statistic",
    "Mathematics": r"mathemat|\bmaths?\b|actuarial",
    "Engineering": r"engineering",
    "Economics": r"econom",
    "Business / Finance": r"business (?:administration|studies|management)|\bbusiness\b(?=\s*(?:,|/|or\b|and\b))"
                          r"|finance|accounting|commerce",
    "Physics / Natural Science": r"physics|natural sciences?|(?<!computer )(?<!data )(?<!information )(?<!actuarial )"
                                 r"(?<!computing )\bsciences?\b(?=\s*(?:,|/|or\b|and\b|\)))",
}
DEGREE_FIELDS = {n: re.compile(p, re.I) for n, p in DEGREE_FIELDS.items()}
# Gig / AI-training task work titled "Data Analyst" (map raters, search evaluators, AI-training "SMEs"):
# paid per task as contractors, not data jobs. Checked on title + description.
GIG_WORK = re.compile(r"online data analyst|task-based (?:opportunity|work|position)"
                      r"|rate based on its estimated completion time|qualification exam|evaluate (?:english )?"
                      r"(?:language )?search results|ai training (?:and evaluation )?(?:data|project)|crowd ?work"
                      r"|help (?:train|improve) ai (?:models|systems)|web-based evaluation tasks", re.I)
MANUFACTURING = re.compile(r"semiconductor|manufactur|\bwafer|\bfab\b|\bmes\b|manufacturing execution|\boee\b", re.I)


def min_years(text):
    """Lowest years-of-experience number the ad asks for ("3-5 years" -> 3); 0 if fresh grads welcome."""
    found = [int(a) for a, _ in YEARS.findall(text) if int(a) <= 20]
    if not found:   # fallback only: "10 years experience, with at least 4 in a lead role" must stay 10
        found = [int(a) for a in YEARS_AFTER.findall(text) if int(a) <= 20]
    if found:
        return min(found)
    return 0 if FRESH.search(text) else None


def education(text):
    """(min_degree, master_preferred, fields) from the education clauses only."""
    clauses = [re.split(r"experience", m.group(0), maxsplit=1, flags=re.I)[0] for m in EDU_CLAUSE.finditer(text)]
    joined = " | ".join(clauses)
    levels = [n for n, p in DEGREE_LEVELS if p.search(joined)]
    fields = sorted(n for n, p in DEGREE_FIELDS.items() if p.search(joined))
    if not levels:
        return "", "0", fields
    master_pref = "1" if "Master" in levels and levels[0] in ("Diploma", "Bachelor") else "0"
    return levels[0], master_pref, fields


# ---------- soft skills: tracked separately from the tech skills above ----------
# Shown as their own chart; never mixed into tech skill shares, match scores or trends.
SOFT_SKILLS = {
    "Communication": r"communication skills?|communicat(?:e|ing) (?:clearly|effectively|with)|verbal and written"
                     r"|written and verbal|(?:excellent|strong|good) communication",
    "Presentation / storytelling": r"presentation skills?|\bpresent(?:ing)? (?:findings|insights|results|to)|storytelling"
                                   r"|story-telling|data stor(?:y|ies)|powerpoint",
    "Stakeholder management": r"stakeholder",
    "Problem solving": r"problem[- ]solv|critical thinking|analytical (?:thinking|mind)",
    "Teamwork / collaboration": r"team ?player|teamwork|collaborat",
    "Leadership / mentoring": r"\bmentor|coaching|people management|lead(?:ing)? (?:a |the )?team|team lead",
    "Attention to detail": r"attention to detail|detail[- ]oriented|meticulous",
    "Business acumen": r"business acumen|business understanding|commercial awareness|business sense",
}
SOFT_SKILLS = {name: re.compile(pat, re.I | re.A) for name, pat in SOFT_SKILLS.items()}


def extract_soft_skills(text):
    return sorted(name for name, pattern in SOFT_SKILLS.items() if pattern.search(text))


def extract_skills(text):
    return sorted(name for name, (_, pattern) in SKILLS.items() if pattern.search(text))


def compact_key(key):
    """title|employer with spaces and punctuation removed, so "Advanced Energy" and "AdvancedEnergy" match."""
    title, _, employer = (key or "").partition("|")
    return re.sub(r"[^a-z0-9]", "", title.lower()) + "|" + re.sub(r"[^a-z0-9]", "", employer.lower())


def pick_best(group):
    # prefer full ads over aggregator summaries, then the longest description
    return max(group, key=lambda r: (r["is_summary"] == "0", int(r["desc_chars"] or 0)))


def read_csv(path):
    with path.open(newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def write_csv(path, rows, columns):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


# ---------- main ----------
def main(argv=None):
    ap = argparse.ArgumentParser(description="Silver jobs -> gold tables")
    ap.add_argument("--country", default="MY", type=str.upper,
                    help="MY uses both sources; other countries use jobs_headcount_<cc>.csv (default: %(default)s)")
    ap.add_argument("--input", nargs="+",
                    help="one or more silver CSVs; missing files are skipped (default depends on --country)")
    ap.add_argument("--outdir", help="default: data/processed for MY, data/processed/<cc> otherwise")
    args = ap.parse_args(argv)
    cc = args.country.lower()
    if not args.input:
        args.input = (["data/processed/jobs.csv", "data/processed/jobs_headcount.csv"] if cc == "my"
                      else [f"data/processed/jobs_headcount_{cc}.csv"])
    args.outdir = args.outdir or ("data/processed" if cc == "my" else f"data/processed/{cc}")

    rows = []
    for path in map(Path, args.input):
        if not path.exists():
            print(f"skip (not found): {path}")
            continue
        part = read_csv(path)
        for r in part:
            r.setdefault("source_name", "jsearch")
            r["source_name"] = r["source_name"] or "jsearch"
            # Headcount jobs the latest full run no longer returned are likely closed.
            # Keep them (skill_trends needs history), but leave them out of skill_summary.
            r["is_open"] = "0" if r.get("hc_status") == "not_seen" else "1"
        print(f"read {len(part)} rows from {path}")
        rows.extend(part)
    outdir = Path(args.outdir)

    # 1. clean + enrich every row
    for r in rows:
        r["job_description"] = JUNK.sub("", r["job_description"] or "").strip()
        r["desc_chars"] = str(len(r["job_description"]))
        r["role_family"] = role_family(r["job_title"], r["job_description"])
        r["seniority"] = seniority(r["job_title"])
        r["is_relevant"] = "1" if r["role_family"] in RELEVANT_ROLES else "0"
        is_agg = (r["job_publisher"] or "").strip().lower() in AGGREGATORS
        r["is_summary"] = "1" if is_agg or int(r["desc_chars"]) < SUMMARY_CHARS else "0"

    # 2. dedup across publishers, keep the best copy. Two rows are the same job if they share
    #    dedup_key (title|employer, spacing ignored) OR the same title + identical full description: the second
    #    catches employer-name variants ("EY" / "Ernst & Young" / blank, "DXC" / "Dxctechnology").
    parent = list(range(len(rows)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    first_of = {}
    for i, r in enumerate(rows):
        keys = [("k", compact_key(r["dedup_key"]))]
        desc = r["job_description"] or ""
        if len(desc) >= SUMMARY_CHARS:
            # same full ad text = same job, even when an aggregator renames the title or employer
            # (e.g. Fuku's "Data Engineer" re-listed on Jooble as "Remote Data Engineer - AWS, Data Lakes & BI"
            # by "Fuku by Momofuku"). Letters and digits only, so markdown escapes and spacing don't matter.
            keys.append(("d", hashlib.md5(re.sub(r"[^a-z0-9]", "", desc.lower()).encode()).hexdigest()))
        for k in keys:
            if k in first_of:
                parent[find(i)] = find(first_of[k])
            else:
                first_of[k] = i
    groups = defaultdict(list)
    for i, r in enumerate(rows):
        groups[find(i)].append(r)
    stale_before = (datetime.now(timezone.utc) - timedelta(days=STALE_DAYS)).strftime("%Y-%m-%d")
    clean = []
    for key, group in groups.items():
        best = dict(pick_best(group))
        best["n_copies"] = len(group)
        best["all_publishers"] = ";".join(sorted({g["job_publisher"] for g in group if g["job_publisher"]}))
        best["all_sources"] = ";".join(sorted({g["source_name"] for g in group}))
        best["first_seen_at"] = min(g["first_seen_at"] for g in group)
        best["is_open"] = "1" if any(g["is_open"] == "1" for g in group) else "0"
        best["is_agency"] = "1" if (AGENCY_NAME.search(best["employer_name"] or "")
                                    or AGENCY_TEXT.search(best["job_description"] or "")) else "0"
        posted = (best["job_posted_at_utc"] or "")[:10]
        best["is_stale"] = "1" if posted and posted < stale_before else "0"
        clean.append(best)

    # 3. salary + skills
    skill_rows = []
    for r in clean:
        text = f"{r['job_title']}\n{r['job_description']}"
        lo, hi, kind, matched = structured_salary(r) or parse_salary(r["job_title"])
        if lo is None:
            lo, hi, kind, matched = parse_salary(r["job_description"])
        r["salary_min_month"], r["salary_max_month"] = lo or "", hi or ""
        r["salary_type"], r["salary_text"] = kind or "", matched or ""
        skills = extract_skills(text)
        r["skills"] = ";".join(skills)
        r["n_skills"] = len(skills)
        # requirements: only meaningful on full ads (summaries cut them off)
        if r["is_summary"] == "0":
            yrs = min_years(r["job_description"])
            r["min_years_exp"] = "" if yrs is None else yrs
            r["min_degree"], r["master_preferred"], fields = education(r["job_description"])
            r["degree_fields"] = ";".join(fields)
            r["soft_skills"] = ";".join(extract_soft_skills(r["job_description"]))
        else:
            r["min_years_exp"], r["min_degree"], r["master_preferred"], r["degree_fields"] = "", "", "", ""
            r["soft_skills"] = ""
        r["is_manufacturing"] = "1" if MANUFACTURING.search(text) else "0"
        if r["is_relevant"] == "1":
            for s in skills:
                skill_rows.append({"job_uid": r["job_uid"], "role_family": r["role_family"],
                                   "skill": s, "category": SKILLS[s][0], "is_open": r["is_open"]})

    # 4. skill summary: share of LIVE relevant jobs (open, not stale) per role family asking for each skill
    open_relevant = [r for r in clean if r["is_relevant"] == "1" and r["is_open"] == "1"]
    relevant = [r for r in open_relevant if r["is_stale"] == "0"]
    # Aggregator summaries rarely list tools, so pct_full_ads (full job ads only) is the
    # more reliable number; pct (all jobs) is a lower bound.
    summary_flag = {r["job_uid"]: r["is_summary"] == "1" for r in relevant}
    family_totals, family_full = defaultdict(int), defaultdict(int)
    for r in relevant:
        for fam in (r["role_family"], "all"):
            family_totals[fam] += 1
            family_full[fam] += r["is_summary"] == "0"
    counts, counts_full = defaultdict(int), defaultdict(int)
    for s in skill_rows:
        if s["job_uid"] not in summary_flag:   # closed, stale or not relevant
            continue
        for fam in (s["role_family"], "all"):
            counts[(fam, s["skill"])] += 1
            counts_full[(fam, s["skill"])] += not summary_flag[s["job_uid"]]
    summary = []
    for (family, skill), n in counts.items():
        full_n, full_total = counts_full[(family, skill)], family_full[family]
        summary.append({"role_family": family, "skill": skill, "category": SKILLS[skill][0],
                        "jobs_with_skill": n, "jobs_in_family": family_totals[family],
                        "pct": round(100 * n / family_totals[family], 1),
                        "full_ads_with_skill": full_n, "full_ads_in_family": full_total,
                        "pct_full_ads": round(100 * full_n / full_total, 1) if full_total else ""})
    summary.sort(key=lambda s: (s["role_family"], -s["jobs_with_skill"]))

    # 4b. skill share by seniority (open relevant full ads), e.g. what lead roles ask for vs juniors
    full_open = [r for r in relevant if r["is_summary"] == "0"]
    level_totals = Counter(r["seniority"] for r in full_open)
    level_counts = Counter((r["seniority"], sk) for r in full_open for sk in filter(None, r["skills"].split(";")))
    by_level = [{"seniority": lvl, "skill": sk, "category": SKILLS[sk][0], "full_ads_with_skill": n,
                 "full_ads_at_level": level_totals[lvl], "pct_full_ads": round(100 * n / level_totals[lvl], 1)}
                for (lvl, sk), n in level_counts.items()]
    by_level.sort(key=lambda x: (SENIORITY_ORDER.index(x["seniority"]), -x["full_ads_with_skill"]))

    # 5. write gold tables
    clean_cols = ["job_uid", "job_title", "employer_name", "role_family", "seniority", "is_relevant", "is_summary", "is_open",
                  "is_stale", "is_agency",
                  "source_name", "all_sources", "job_publisher", "all_publishers", "n_copies", "job_city", "job_state", "job_country",
                  "job_is_remote", "job_employment_type", "job_posted_at_utc", "first_seen_at",
                  "salary_min_month", "salary_max_month", "salary_type", "salary_text",
                  "n_skills", "skills", "soft_skills", "min_years_exp", "min_degree", "master_preferred", "degree_fields",
                  "is_manufacturing", "desc_chars", "job_apply_link", "search_query", "job_description"]
    write_csv(outdir / "jobs_clean.csv", clean, clean_cols)
    write_csv(outdir / "job_skills.csv", skill_rows, ["job_uid", "role_family", "skill", "category", "is_open"])
    write_csv(outdir / "skill_summary.csv", summary,
              ["role_family", "skill", "category", "jobs_with_skill", "jobs_in_family", "pct",
               "full_ads_with_skill", "full_ads_in_family", "pct_full_ads"])
    write_csv(outdir / "skill_by_seniority.csv", by_level,
              ["seniority", "skill", "category", "full_ads_with_skill", "full_ads_at_level", "pct_full_ads"])

    # 6. console report
    print(f"silver rows:            {len(rows)}")
    print(f"after dedup:            {len(clean)}  (removed {len(rows) - len(clean)} duplicates)")
    n_closed = sum(r["is_open"] == "0" for r in clean)
    print(f"closed (not_seen), kept for trends only: {n_closed}")
    n_stale = len(open_relevant) - len(relevant)
    print(f"relevant open data jobs: {len(open_relevant)}  (live {len(relevant)}, stale {STALE_DAYS}+ days {n_stale})")
    print(f"  agency ads (recruiter / outsourcing): {sum(r['is_agency'] == '1' for r in open_relevant)}")
    by_source = defaultdict(int)
    for r in relevant:
        by_source[r["all_sources"]] += 1
    print("  by source: " + ", ".join(f"{k} {v}" for k, v in sorted(by_source.items())))
    lv = Counter(r["seniority"] for r in relevant)
    print("  by seniority: " + ", ".join(f"{k} {lv[k]}" for k in SENIORITY_ORDER))
    by_family = defaultdict(int)
    for r in clean:
        by_family[r["role_family"]] += 1
    for family, n in sorted(by_family.items(), key=lambda x: -x[1]):
        print(f"  {family:20} {n}")
    with_salary = [r for r in relevant if r["salary_min_month"] != ""]
    print(f"relevant jobs with salary: {len(with_salary)} ({100 * len(with_salary) / max(len(relevant), 1):.0f}%)")
    n_full = sum(r["is_summary"] == "0" for r in relevant)
    print(f"full ads (not summaries): {n_full} of {len(relevant)}")
    print("\nTop 15 skills, all relevant jobs   (all jobs % | full ads %):")
    for s in [x for x in summary if x["role_family"] == "all"][:15]:
        print(f"  {s['pct']:5.1f}% | {s['pct_full_ads']:5.1f}%  {s['skill']}")
    print(f"\nWrote jobs_clean.csv, job_skills.csv, skill_summary.csv, skill_by_seniority.csv to {outdir}")


if __name__ == "__main__":
    main()
