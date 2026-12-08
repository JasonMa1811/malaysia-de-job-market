"""Regression tests for transform/transform_jobs.py.

Every case is a real ad (or a real bug) we hit while building the project.
Run from the repo root:  python -m pytest -q
"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "transform"))
import transform_jobs as tj  # noqa: E402


# ---------- role classification (title only) ----------
@pytest.mark.parametrize("title, expected", [
    ("Data Engineer", "data_engineer"),
    ("Senior Data Architect", "data_engineer"),
    ("Data & AI Engineer", "data_engineer"),
    ("Analytics Engineer", "analytics_engineer"),
    ("Business Intelligence Developer", "bi"),
    ("Data Analyst", "data_analyst"),
    ("Data Governance Analyst", "data_analyst"),
    ("T&T Analyst - Artificial Intelligence & Data - MY", "data_analyst"),   # Deloitte
    ("Machine Learning Engineer", "data_scientist"),
    ("MLOps Engineer", "data_scientist"),
    ("Head of Data", "data_leadership"),
    ("Data Manager", "data_leadership"),
    ("Data Centre Technician", "noise"),
    ("Data Entry Clerk", "other"),
    # found in the 50-job accuracy check (Dec 2026)
    ("Data Analyst: Build Dashboards & Drive Strategic Insights", "data_analyst"),
    ("Remote Data Analyst: Insights & Dashboards for Impact", "data_analyst"),
    ("Global Markets Analytics Intern - Power BI & Dashboards", "bi"),
    ("Power BI Dashboard Developer", "bi"),
    ("Data Protection Officer", "other"),
])
def test_classify(title, expected):
    assert tj.classify(title) == expected


def test_degree_note_in_title_is_not_the_role():
    # PETRONAS-style internship: the degree in brackets must not make it a DS job
    assert tj.classify("Internship (Bachelor in Computer Science/Data Science)") != "data_scientist"


# ---------- gig / AI-training task work ----------
TELUS_DESC = ("This is a task-based opportunity. Evaluate English language search results and "
              "pass a qualification exam. Rate based on its estimated completion time.")


@pytest.mark.parametrize("title, desc", [
    ("Online Data Analyst - Malaysia", TELUS_DESC),
    ("Remote Data Analyst - Maps & Geography (Malaysia)",
     "Comfort with web-based evaluation tasks. Independent contractor arrangement."),
    ("Baidu-Charon-SME-Data, Business & BI Analysts - Malaysia",
     "Contribute to an AI training and evaluation project. Engagement model: Independent Contractor."),
])
def test_gig_work_is_excluded(title, desc):
    assert tj.role_family(title, desc) == "other"


def test_real_freelance_contract_is_kept():
    # "independent contractor" alone is NOT a gig signal
    desc = "3-month project on an independent contractor basis. Build Power BI dashboards with SQL."
    assert tj.role_family("Freelance Data Analyst - 3-Month Project", desc) == "data_analyst"


# ---------- seniority (title only) ----------
@pytest.mark.parametrize("title, expected", [
    ("Data Engineer Intern", "Intern/Junior"),
    ("Graduate Data Analyst", "Intern/Junior"),
    ("International Data Analyst", "Mid"),            # not "intern"
    ("Internal Audit Data Analyst", "Mid"),           # not "intern"
    ("Data Architecture Analyst", "Mid"),             # "architecture" is not "architect"
    ("AWS Data Expert", "Mid"),
    ("Assistant Manager, Data Engineering", "Senior"),
    ("Senior Data Engineer", "Senior"),
    ("Lead Data Engineer", "Lead/Principal"),
    ("Data Architect", "Lead/Principal"),
    ("Head of Data", "Manager/Head"),
    ("Data Engineering Manager", "Manager/Head"),
    ("T&T Analyst - Artificial Intelligence & Data - MY", "Mid"),
])
def test_seniority(title, expected):
    assert tj.seniority(title) == expected


# ---------- years of experience ----------
@pytest.mark.parametrize("text, expected", [
    ("Minimum 2 years of relevant experience.", 2),
    ("3-5 years of experience in data engineering.", 3),
    ("3+ years of experience (or 5 years of experience without a degree).", 3),   # lowest ask wins
    ("Fresh graduates are welcome to apply.", 0),
    # SICPA: years come after "experience", in brackets
    ("Experience in a similar environment (SOC, CERT, CSIRT) including incident response (minimum 3 years)", 3),
    ("Experience: 8+ years in data platforms.", 8),
    # the sub-requirement must not win over the main ask
    ("10+ years of experience in data platforms, with at least 4 years in a leadership role.", 10),
    ("Strong SQL and Python skills.", None),
])
def test_min_years(text, expected):
    assert tj.min_years(text) == expected


# ---------- education ----------
DELOITTE_EDU = ("A good honors degree in Computer Science, Engineering, Statistics, Mathematics, "
                "Business Analytics, or a related discipline (postgraduate degree preferred)\n"
                "Minimum 2 years of relevant experience.")


def test_education_deloitte():
    min_degree, master_preferred, fields = tj.education(DELOITTE_EDU)
    assert min_degree == "Bachelor"
    assert master_preferred == "1"
    assert {"Computer Science", "Engineering", "Statistics", "Mathematics"} <= set(fields)


def test_master_data_is_not_a_masters_degree():
    min_degree, master_preferred, _ = tj.education("Experience with master data management (MDM).")
    assert min_degree != "Master"
    assert master_preferred != "1"


def test_degree_of_accuracy_is_not_a_degree():
    min_degree, _, _ = tj.education("Deliver reports with a high degree of accuracy.")
    assert min_degree in (None, "")


# ---------- skills ----------
@pytest.mark.parametrize("text, skill, present", [
    ("Degree in Statistics or Mathematics.", "Statistics", False),   # a degree name, not a skill
    ("Apply statistical analysis to A/B tests.", "Statistics", True),
    ("Work closely with the rest of the team.", "APIs / REST", False),
    ("Build RESTful APIs with FastAPI.", "APIs / REST", True),
    ("Design star and snowflake schemas.", "Snowflake", False),
    ("Hands-on with Snowflake and dbt.", "Snowflake", True),
    ("Own master data management for SKUs.", "Master Data (MDM)", True),
    ("Maintain CI/CD pipelines in GitHub Actions.", "CI/CD", True),
    ("Experience with LLMs and RAG.", "GenAI / LLM", True),
    # Hytech internal audit analyst: real-time dashboards are BI, not streaming
    ("Build audit metrics dashboards for real-time monitoring of key control indicators.", "Streaming / Real-time", False),
    ("Support real-time and batch data replication.", "Streaming / Real-time", True),
    ("Build Kafka streaming pipelines.", "Streaming / Real-time", True),
])
def test_skills(text, skill, present):
    assert (skill in tj.extract_skills(text)) is present


# ---------- agency ads ----------
@pytest.mark.parametrize("employer, text, expected", [
    ("Fuku", "About Hytech: a consulting firm...", True),                    # recruiter posting for Hytech
    ("Agensi Pekerjaan Penta Consultancy Sdn. Bhd", "", True),
    ("Pulse Consulting Sdn Bhd", "Our client is a regional bank.", True),
    ("Deloitte SEA", "Advise our clients on data and AI.", False),            # consultancy, not a recruiter
    ("Experian", "Build PySpark pipelines on AWS.", False),
])
def test_agency(employer, text, expected):
    assert bool(tj.AGENCY_NAME.search(employer) or tj.AGENCY_TEXT.search(text)) is expected


# ---------- deduplication ----------
def test_employer_spacing_does_not_split_a_job():
    # accuracy check: the same Advanced Energy ad came in from two sources as two jobs
    a = tj.compact_key("sr data analyst process excellence|advanced energy")
    b = tj.compact_key("sr data analyst process excellence|advancedenergy")
    assert a == b


def test_different_employers_stay_apart():
    assert tj.compact_key("data engineer|grab") != tj.compact_key("data engineer|grabfood")


# ---------- soft skills (separate from tech skills) and ML roll-up ----------
def test_soft_skills_found():
    text = ("Excellent communication skills. Able to present findings to senior stakeholders "
            "with clear data storytelling. Detail-oriented team player.")
    assert tj.extract_soft_skills(text) == ["Attention to detail", "Communication", "Presentation / storytelling",
                                            "Stakeholder management", "Teamwork / collaboration"]


def test_soft_skills_never_counted_as_tech_skills():
    assert tj.extract_skills("Excellent communication and stakeholder management") == []


@pytest.mark.parametrize("text", ["Experience with random forest and XGBoost", "Build deep learning models",
                                  "logistic regression, decision trees", "scikit-learn"])
def test_ml_algorithms_roll_up_to_machine_learning(text):
    assert "Machine Learning" in tj.extract_skills(text)


def test_regression_testing_is_not_machine_learning():
    assert "Machine Learning" not in tj.extract_skills("Perform regression testing and UAT")
