"""Malaysia data job market dashboard (Streamlit).

Reads the small published tables in dashboard_data/<cc>/ (made by transform/publish.py).
Run locally from the project root:   streamlit run app.py
"""
import json
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

DATA_ROOT = Path(__file__).parent / "dashboard_data"
BLUE, RED = "#257de0", "#ec4647"          # series / rising, falling (diverging poles)
SEQ = ["#cce3fd", "#84b9f3", "#338ced", "#1b64be", "#0e3d7e"]   # one-hue magnitude ramp
ROLE_LABELS = {
    "all": "All data roles", "data_engineer": "Data Engineer", "analytics_engineer": "Analytics Engineer",
    "data_analyst": "Data Analyst", "bi": "BI", "data_scientist": "Data Scientist / ML",
    "data_leadership": "Data Leadership",
}
COUNTRY_NAMES = {"my": "Malaysia", "jp": "Japan", "sg": "Singapore"}
# one fixed colour per role, used on every tab (categorical slots 1-5, validated; roles are always labelled)
ROLE_COLORS = {"Data Engineer": "#257de0", "Analytics Engineer": "#f47230", "Data Analyst": "#00b894",
               "BI": "#f2a600", "Data Scientist / ML": "#ee7fac", "Data Leadership": "#008a17"}
SENIORITY_ORDER = ["Intern/Junior", "Mid", "Senior", "Lead/Principal", "Manager/Head"]
# databases / SQL engines an ad can name, grouped by type for the "Which database?" chart
DB_FAMILY = {
    "Snowflake": "Cloud warehouse", "BigQuery": "Cloud warehouse", "Redshift": "Cloud warehouse",
    "Azure SQL / Synapse": "Cloud warehouse",
    "SQL Server": "Traditional database", "Oracle": "Traditional database", "PostgreSQL": "Traditional database",
    "MySQL / MariaDB": "Traditional database",
    "Teradata": "Enterprise / legacy", "SAP HANA": "Enterprise / legacy", "DB2": "Enterprise / legacy",
    "Hive / Presto / Trino": "Big-data SQL engine",
    "NoSQL / MongoDB": "NoSQL / search", "Redis": "NoSQL / search", "Elasticsearch": "NoSQL / search",
}
DB_FAMILY_ORDER = ["Cloud warehouse", "Traditional database", "Big-data SQL engine", "Enterprise / legacy", "NoSQL / search"]
DB_SCALE = alt.Scale(domain=DB_FAMILY_ORDER, range=["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac"])
ROLE_SCALE = alt.Scale(domain=list(ROLE_COLORS), range=list(ROLE_COLORS.values()))

INK, INK_SOFT = "#191919", "#3d3d3d"     # text inks: dark enough to read, never the series color

st.set_page_config(page_title="Data Job Market", page_icon=":bar_chart:", layout="wide",
                   initial_sidebar_state="collapsed")
# Streamlit's default caption grey is too faint; darken captions and chart text
st.markdown(f"""<style>
[data-testid="stCaptionContainer"] {{ opacity: 1 !important; }}
[data-testid="stCaptionContainer"], [data-testid="stCaptionContainer"] p {{ color: {INK_SOFT} !important; font-size: 0.95rem; }}
.block-container {{ padding-top: 2rem; }}
.hero {{ background: linear-gradient(120deg, #0e3d7e 0%, #1b64be 60%, #257de0 100%); color: #fff;
         border-radius: 14px; padding: 26px 30px 22px; margin-bottom: 18px; }}
.hero h1 {{ color: #fff; font-size: 2.1rem; margin: 0 0 6px; padding: 0; }}
.hero p {{ color: #e6efff; margin: 0; font-size: 1.02rem; }}
.hero .chips {{ margin-top: 12px; }}
.chip {{ display: inline-block; background: rgba(255,255,255,.16); color: #fff; border-radius: 999px;
         padding: 3px 11px; margin: 0 6px 6px 0; font-size: .85rem; }}
.kpi {{ border: 1px solid #e3e6ea; border-radius: 12px; padding: 14px 16px; background: #fff; min-height: 132px; }}
.kpi .label {{ color: {INK_SOFT}; font-size: .9rem; }}
.kpi .value {{ color: {INK}; font-size: 2rem; font-weight: 700; line-height: 1.2; }}
.kpi .sub {{ color: {INK_SOFT}; font-size: .85rem; }}
.insight {{ border-left: 4px solid #257de0; background: #f4f8fe; border-radius: 8px; padding: 12px 14px; min-height: 122px; }}
.insight .tag {{ color: #1b64be; font-size: .75rem; font-weight: 700; letter-spacing: .05em; text-transform: uppercase; }}
.insight .head {{ color: {INK}; font-size: 1.05rem; font-weight: 600; margin: 4px 0 2px; }}
.insight .detail {{ color: {INK_SOFT}; font-size: .88rem; }}
.skillchip {{ display: inline-block; border: 1px solid #c9d6e8; background: #fff; color: {INK}; border-radius: 999px;
              padding: 4px 12px; margin: 0 6px 8px 0; font-size: .92rem; }}
.skillchip b {{ color: #1b64be; }}
</style>""", unsafe_allow_html=True)


def cards(items, css):
    """Row of HTML cards; items are dicts whose keys match the card's inner classes."""
    cols = st.columns(len(items))
    for col, item in zip(cols, items):
        inner = "".join(f'<div class="{k}">{v}</div>' for k, v in item.items())
        col.markdown(f'<div class="{css}">{inner}</div>', unsafe_allow_html=True)


def show(chart):
    """Render an Altair chart with readable dark axis/legend text (own config, not the faint default theme)."""
    chart = (chart.configure(font="Source Sans Pro, sans-serif")
             .configure_axis(labelColor=INK, titleColor=INK, labelFontSize=13, titleFontSize=13,
                             titleFontWeight="normal", domainColor="#8c8c8c", tickColor="#8c8c8c",
                             gridColor="#e6e6e6")
             .configure_legend(labelColor=INK, titleColor=INK, labelFontSize=13)
             .configure_text(color=INK, fontSize=12)
             .configure_view(strokeWidth=0))
    st.altair_chart(chart, theme=None, width="stretch")


# ---------- data ----------
@st.cache_data(ttl=3600)
def load(cc, version):
    """version = the data files' last-modified time, so new published data is picked up immediately
    instead of waiting for the cache to expire."""
    d = DATA_ROOT / cc
    read = lambda name: pd.read_csv(d / name) if (d / name).exists() else pd.DataFrame()
    jobs = read("jobs.csv")
    if not jobs.empty:
        jobs["role"] = jobs["role_family"].map(ROLE_LABELS).fillna(jobs["role_family"])
        jobs["skills"] = jobs["skills"].fillna("")
        jobs["job_state"] = jobs["job_state"].fillna("Not stated").replace(
            {"Federal Territory of Kuala Lumpur": "Kuala Lumpur"})
        posted = pd.to_datetime(jobs["job_posted_at_utc"], errors="coerce", utc=True)
        seen = pd.to_datetime(jobs["first_seen_at"], errors="coerce", utc=True)
        # Some sources (lately JSearch) send no posting date. Show the date we first saw the ad instead,
        # flagged in the Note column, so "newest first" still works. Trends keep using the real posted date only.
        # Only trust first-seen for ads that appeared in a LATER weekly run: those are at most ~a week old.
        # Ads already there in the first backfill could be months old, so they stay blank (sorted last).
        backfill_end = seen.min() + pd.Timedelta(days=3)
        use_seen = posted.isna() & (seen > backfill_end)
        jobs["date_is_seen"] = use_seen.astype(int)
        jobs["posted"] = posted.where(~use_seen, seen).dt.date
        jobs["added"] = seen.dt.date   # when the pipeline first collected the ad, whatever its posting date
        if "seniority" not in jobs:
            jobs["seniority"] = "Mid"
        jobs["seniority"] = jobs["seniority"].fillna("Mid")
        for col, default in [("min_years_exp", None), ("min_degree", ""), ("master_preferred", 0),
                             ("degree_fields", ""), ("soft_skills", ""), ("is_manufacturing", 0), ("is_stale", 0), ("is_agency", 0)]:
            if col not in jobs:
                jobs[col] = default
        jobs["min_years_exp"] = pd.to_numeric(jobs["min_years_exp"], errors="coerce")
        jobs["min_degree"] = jobs["min_degree"].fillna("")
        jobs["degree_fields"] = jobs["degree_fields"].fillna("")
        jobs["soft_skills"] = jobs["soft_skills"].fillna("")
        for col in ["is_stale", "is_agency"]:
            jobs[col] = pd.to_numeric(jobs[col], errors="coerce").fillna(0).astype(int)
    meta = json.loads((d / "meta.json").read_text()) if (d / "meta.json").exists() else {}
    return (jobs, read("skill_summary.csv"), read("skill_trend.csv"), read("new_terms.csv"), meta,
            read("skill_by_seniority.csv"))


def bar_h(df, value, label, value_title, fmt=".0f", suffix="", tooltip=None, by_role=False):
    """Thin horizontal bars, rounded data-end, value label at the end of each bar."""
    df = df.copy()
    df["_label"] = df[value].map(lambda v: f"{v:{fmt}}{suffix}")
    base = alt.Chart(df).encode(
        y=alt.Y(f"{label}:N", sort=list(df.sort_values(value, ascending=False)[label]), title=None,
                axis=alt.Axis(labelLimit=260)),
        # 15% headroom so the value label at the end of the longest bar never gets cut off
        x=alt.X(f"{value}:Q", title=value_title, axis=alt.Axis(grid=False, tickCount=5),
                scale=alt.Scale(domain=[0, max(float(df[value].max()), 1) * 1.15], nice=False)),
        tooltip=tooltip or [alt.Tooltip(f"{label}:N"), alt.Tooltip(f"{value}:Q", format=fmt)],
    )
    bars = (base.mark_bar(cornerRadiusEnd=4, size=14).encode(color=alt.Color(f"{label}:N", scale=ROLE_SCALE, legend=None))
            if by_role else base.mark_bar(color=BLUE, cornerRadiusEnd=4, size=14))
    text = base.mark_text(align="left", dx=4).encode(text="_label:N")
    return (bars + text).properties(height=alt.Step(26))


countries = sorted(p.name for p in DATA_ROOT.iterdir() if (p / "jobs.csv").exists()) if DATA_ROOT.exists() else []
if not countries:
    st.error("No data found. Run transform/publish.py first, then commit dashboard_data/.")
    st.stop()

if len(countries) > 1:   # country picker only once a second country is published
    with st.sidebar:
        cc = st.selectbox("Country", countries, format_func=lambda c: COUNTRY_NAMES.get(c, c.upper()),
                          index=countries.index("my") if "my" in countries else 0)
else:
    cc = countries[0]
data_version = max((f.stat().st_mtime for f in (DATA_ROOT / cc).glob("*")), default=0)
jobs_all, summary, trend, new_terms, meta, by_level = load(cc, data_version)
# every chart uses live ads only; stale ones (still listed 180+ days after posting) stay in the Job explorer
jobs = jobs_all[jobs_all["is_stale"] == 0] if not jobs_all.empty else jobs_all
n_stale = len(jobs_all) - len(jobs)
country = COUNTRY_NAMES.get(cc, cc.upper())

st.markdown(f"""<div class="hero">
<h1>{country} data job market</h1>
<p>What employers actually ask for in data engineering, analytics, BI and data science roles, from open job ads.</p>
<div class="chips"><span class="chip">Updated {meta.get('generated_at', '?')}</span>
<span class="chip">{len(jobs):,} open jobs</span>
<span class="chip">Headcount Labs + JSearch</span><span class="chip">Refreshed weekly</span></div>
</div>""", unsafe_allow_html=True)


def insights():
    """Auto-written headline findings, so the page tells the story without the reader digging."""
    out = []
    de = summary[summary["role_family"] == "data_engineer"].nlargest(8, "pct_full_ads")
    if not de.empty:
        modern = de[~de["skill"].isin(["SQL", "Python", "ETL / ELT", "Data Modelling", "Data Quality"])].head(2)
        out.append({"tag": "Data engineer stack",
                    "head": f"{de.iloc[0]['skill']} in {de.iloc[0]['pct_full_ads']:.0f}% of DE ads",
                    "detail": "Next most asked: " + ", ".join(f"{r.skill} {r.pct_full_ads:.0f}%" for r in modern.itertuples())})
    if not trend.empty:
        t = trend[trend["role_family"] == "all"].nlargest(1, "change_pts")
        if not t.empty:
            r = t.iloc[0]
            out.append({"tag": "Rising (early signal)",
                        "head": f"{r['skill']} +{r['change_pts']:.0f} pts",
                        "detail": f"{r['baseline_pct']:.0f}% of older ads, {r['recent_pct']:.0f}% of recent ones"})
    allr = summary[summary["role_family"] == "all"].set_index("skill")["pct_full_ads"]
    clouds = {c: allr.get(c, 0) for c in ["Azure", "AWS", "GCP"]}
    lead = max(clouds, key=clouds.get)
    out.append({"tag": "Cloud", "head": f"{lead} leads at {clouds[lead]:.0f}% of ads",
                "detail": " vs ".join(f"{c} {v:.0f}%" for c, v in clouds.items() if c != lead)})
    known = jobs[jobs["job_state"] != "Not stated"]
    if len(known):
        klsel = known["job_state"].isin(["Kuala Lumpur", "Selangor"]).mean() * 100
        out.append({"tag": "Location", "head": f"{klsel:.0f}% are in KL or Selangor",
                    "detail": f"Of {len(known)} jobs with a stated location; Penang is next"})
    return out


tab_over, tab_me, tab_skills, tab_req, tab_trend, tab_jobs, tab_pay, tab_about = st.tabs(
    ["Overview", "Check my skills", "Skills by role", "Requirements", "Rising skills", "Job explorer", "Salary",
     "About the data"])

# ---------- overview ----------
with tab_over:
    n_jobs, n_full = len(jobs), int((jobs["is_summary"] == 0).sum())
    top_role = jobs["role"].value_counts()
    cards([
        {"label": "Open data jobs", "value": f"{n_jobs:,}",
         "sub": f"{top_role.index[0]}: {top_role.iloc[0]} ({100 * top_role.iloc[0] / max(n_jobs, 1):.0f}%)"},
        {"label": "Full job ads", "value": f"{n_full:,}",
         "sub": f"{100 * n_full / max(n_jobs, 1):.0f}% have the full description, used for skill shares"},
        {"label": "Employers hiring", "value": f"{meta.get('employers', 0):,}",
         "sub": "company career sites + Google for Jobs"},
        {"label": "Ads with salary", "value": f"{meta.get('with_salary', 0):,}",
         "sub": f"only {100 * meta.get('with_salary', 0) / max(n_jobs, 1):.0f}%: Malaysian ads rarely show pay"},
    ], "kpi")
    st.write("")
    st.markdown("#### Key findings")
    cards(insights(), "insight")
    st.write("")

    left, right = st.columns(2)
    with left:
        st.subheader("Jobs by role")
        by_role = jobs.groupby("role").size().reset_index(name="jobs")
        show(bar_h(by_role, "jobs", "role", "Open jobs", by_role=True))
    with right:
        st.subheader("Jobs by state")
        stated = jobs[jobs["job_state"] != "Not stated"]
        by_state = stated.groupby("job_state").size().reset_index(name="jobs").nlargest(10, "jobs")
        show(bar_h(by_state, "jobs", "job_state", "Open jobs"))
        st.caption(f"{len(jobs) - len(stated)} jobs don't state a location and are left out.")

    st.subheader("Top hiring employers")
    direct = jobs[jobs["is_agency"] == 0]   # recruiters post for clients, so they aren't "hiring" themselves
    by_emp = direct.groupby("employer_name").size().reset_index(name="jobs").nlargest(12, "jobs")
    show(bar_h(by_emp, "jobs", "employer_name", "Open jobs"))
    n_agency = int((jobs["is_agency"] == 1).sum())
    if n_agency:
        st.caption(f"Recruitment and outsourcing agencies are left out here ({n_agency} ads, "
                   f"{100 * n_agency / max(len(jobs), 1):.0f}% of jobs): they post on behalf of client companies.")

# ---------- check my skills ----------
FAMILIES = [f for f in ROLE_LABELS if f != "all" and f in set(summary["role_family"])]


def top_skills(fam, n=20):
    return summary[summary["role_family"] == fam].nlargest(n, "pct_full_ads")


with tab_me:
    st.markdown("#### How well do your skills match what employers ask for?")
    st.caption("Pick the skills you have. Match = the share of employer demand you cover: each of a role's "
               "top 20 skills counts as much as the % of ads asking for it.")
    options = sorted(summary.loc[summary["role_family"] == "all", "skill"])
    mine = st.multiselect("Your skills", options, placeholder="e.g. SQL, Python, Airflow, BigQuery, Power BI")
    if not mine:
        st.info("Pick a few skills above to see your match per role, what to learn next, and the jobs that fit you.")
    else:
        match = pd.DataFrame([
            {"role": ROLE_LABELS[f],
             "match": 100 * top_skills(f).query("skill in @mine")["pct_full_ads"].sum() / top_skills(f)["pct_full_ads"].sum()}
            for f in FAMILIES])
        left, right = st.columns([1, 1])
        with left:
            st.markdown("**Your match by role**")
            show(bar_h(match, "match", "role", "% of employer demand covered", suffix="%", by_role=True))
        best = match.sort_values("match", ascending=False).iloc[0]["role"]
        with right:
            target = st.radio("Show next steps for", [ROLE_LABELS[f] for f in FAMILIES],
                              index=[ROLE_LABELS[f] for f in FAMILIES].index(best), horizontal=True)
            fam = next(f for f in FAMILIES if ROLE_LABELS[f] == target)
            top = top_skills(fam)
            gaps = top[~top["skill"].isin(mine)].head(8)
            have = top[top["skill"].isin(mine)]
            st.markdown("**Learn next** (share of %s ads asking for it)" % target)
            st.markdown("".join(f'<span class="skillchip">{r.skill} <b>{r.pct_full_ads:.0f}%</b></span>'
                                for r in gaps.itertuples()) or "You cover all top 20 skills.", unsafe_allow_html=True)
            if len(have):
                st.caption("You already have: " + ", ".join(have["skill"]))

        h1, h2, h3 = st.columns([2, 2, 1])
        h1.markdown(f"**{target} jobs that fit you best**")
        levels_me = h2.multiselect("Your level", SENIORITY_ORDER, placeholder="Any level", key="me_level")
        my_years = h3.number_input("Your years of experience", min_value=0, max_value=40, value=None, step=1,
                                   placeholder="Any", key="me_years")
        pool = jobs[(jobs["role_family"] == fam) & (jobs["is_summary"] == 0)].copy()
        if levels_me:
            pool = pool[pool["seniority"].isin(levels_me)]
        if my_years is not None:   # keep ads asking for no more than you have, plus ads that don't say
            pool = pool[pool["min_years_exp"].isna() | (pool["min_years_exp"] <= my_years)]
        pool["skill_set"] = pool["skills"].str.split(";").apply(lambda xs: {x for x in xs if x})
        pool = pool[pool["skill_set"].apply(len) >= 3]
        pool["You have"] = pool["skill_set"].apply(lambda xs: ", ".join(sorted(xs & set(mine))))
        pool["Missing"] = pool["skill_set"].apply(lambda xs: ", ".join(sorted(xs - set(mine))))
        pool["Match"] = pool["skill_set"].apply(lambda xs: 100 * len(xs & set(mine)) / len(xs))
        pool = pool.sort_values(["Match", "posted"], ascending=False).head(25)
        st.dataframe(pool[["Match", "job_title", "employer_name", "seniority", "min_years_exp", "job_state",
                           "You have", "Missing", "job_apply_link"]],
                     hide_index=True, width="stretch",
                     column_config={"Match": st.column_config.ProgressColumn("Match", format="%.0f%%", min_value=0, max_value=100),
                                    "job_title": "Title", "employer_name": "Employer", "job_state": "State",
                                    "seniority": "Level",
                                    "min_years_exp": st.column_config.NumberColumn("Yrs asked", format="%d"),
                                    "Missing": st.column_config.TextColumn("Missing", width="medium"),
                                    "job_apply_link": st.column_config.LinkColumn("Link", display_text="Open")})
        st.caption("Match per job = share of the skills that ad mentions which you have. Full ads with 3+ skills only. "
                   "Yrs asked = the lowest years of experience the ad mentions; blank = not stated.")

# ---------- skills by role ----------
with tab_skills:
    roles = [r for r in ROLE_LABELS if r in set(summary["role_family"])]
    role = st.radio("Role", roles, format_func=ROLE_LABELS.get, horizontal=True)
    cats = sorted(summary["category"].unique())
    pick = st.multiselect("Skill category", cats, placeholder="All categories")

    s = summary[summary["role_family"] == role].copy()
    if pick:
        s = s[s["category"].isin(pick)]
    s = s.sort_values("pct_full_ads", ascending=False).head(20)
    n_full = int(s["full_ads_in_family"].max()) if not s.empty else 0
    st.subheader(f"Top skills: {ROLE_LABELS[role]}")
    st.caption(f"Share of {n_full} full job ads that mention each skill.")
    if n_full < 30:
        st.warning(f"Only {n_full} full ads for this role, so one ad moves a skill by {100 / max(n_full, 1):.0f} pts. "
                   "Read these shares as rough.")
    show(bar_h(s, "pct_full_ads", "skill", "% of full ads", fmt=".0f", suffix="%",
               tooltip=["skill", "category", alt.Tooltip("pct_full_ads:Q", title="% of full ads"),
                        alt.Tooltip("full_ads_with_skill:Q", title="ads")]))

    st.subheader(f"Which database? {ROLE_LABELS[role]}")
    sql_ads = jobs[(jobs["is_summary"] == 0) & jobs["skills"].str.split(";").apply(lambda xs: "SQL" in xs)]
    if role != "all":
        sql_ads = sql_ads[sql_ads["role_family"] == role]
    if len(sql_ads) >= 5:
        sets = sql_ads["skills"].str.split(";").apply(set)
        named = sets.apply(lambda xs: bool(xs & set(DB_FAMILY)))
        db = pd.DataFrame([{"database": d, "family": f, "ads": int(sets.apply(lambda xs, d=d: d in xs).sum())}
                           for d, f in DB_FAMILY.items()])
        db = db[db["ads"] > 0]
        db["pct"] = 100 * db["ads"] / len(sql_ads)
        st.caption(f"Of {len(sql_ads)} full ads that ask for SQL, {100 * (~named).mean():.0f}% don't name any database "
                   "(SQL as a general skill). Bars: share of SQL ads naming each database.")
        if len(db):
            db["_label"] = db["pct"].map(lambda v: f"{v:.0f}%")
            order = list(db.sort_values("pct", ascending=False)["database"])
            base = alt.Chart(db).encode(
                y=alt.Y("database:N", sort=order, title=None),
                x=alt.X("pct:Q", title="% of SQL ads", axis=alt.Axis(grid=False, tickCount=5),
                        scale=alt.Scale(domain=[0, max(float(db["pct"].max()), 1) * 1.15], nice=False)),
                tooltip=["database", "family", "ads", alt.Tooltip("pct:Q", title="% of SQL ads", format=".0f")])
            bars = base.mark_bar(cornerRadiusEnd=4, size=14).encode(
                color=alt.Color("family:N", title=None, scale=DB_SCALE, legend=alt.Legend(orient="top")))
            show((bars + base.mark_text(align="left", dx=4).encode(text="_label:N")).properties(height=alt.Step(26)))
    else:
        st.caption("Too few SQL ads for this role to break down.")

    st.subheader("Compare roles")
    st.caption("Top 15 skills overall, % of full ads per role (number of full ads in brackets). "
               "Darker = asked for more often. Roles with fewer than 30 ads are rough: one ad moves a cell by several points.")
    top = summary[summary["role_family"] == "all"].nlargest(15, "pct_full_ads")["skill"]
    heat = summary[summary["skill"].isin(top) & (summary["role_family"] != "all")].copy()
    # put the sample size in each column label so 9 ads don't look as solid as 100
    n_full = summary.groupby("role_family")["full_ads_in_family"].max()
    role_n = {f: f"{ROLE_LABELS[f]} ({int(n_full[f])})" for f in ROLE_LABELS if f != "all" and f in n_full}
    heat["role"] = heat["role_family"].map(role_n)
    base = alt.Chart(heat).encode(
        x=alt.X("role:N", title=None, sort=[role_n[f] for f in ROLE_LABELS if f in role_n],
                axis=alt.Axis(labelAngle=0)),
        y=alt.Y("skill:N", title=None, sort=list(top)),
    )
    cells = base.mark_rect(cornerRadius=2, stroke="white", strokeWidth=2).encode(
        color=alt.Color("pct_full_ads:Q", title="% of ads", scale=alt.Scale(range=SEQ, domain=[0, 100])),
        tooltip=["skill", "role", alt.Tooltip("pct_full_ads:Q", title="% of full ads"),
                 alt.Tooltip("full_ads_in_family:Q", title="full ads in role")])
    labels = base.mark_text(fontSize=11).encode(
        text=alt.Text("pct_full_ads:Q", format=".0f"),
        color=alt.condition(alt.datum.pct_full_ads > 45, alt.value("#ffffff"), alt.value("#191919")))
    show((cells + labels).properties(height=alt.Step(26)))

    st.subheader("Compare two roles")
    labels_f = [ROLE_LABELS[f] for f in FAMILIES]
    ca, cb = st.columns(2)
    ra = ca.selectbox("Role A", labels_f, index=labels_f.index("Data Engineer") if "Data Engineer" in labels_f else 0)
    rb = cb.selectbox("Role B", labels_f, index=labels_f.index("Data Analyst") if "Data Analyst" in labels_f else 1)
    fa = next(f for f in FAMILIES if ROLE_LABELS[f] == ra)
    fb = next(f for f in FAMILIES if ROLE_LABELS[f] == rb)
    if fa == fb:
        st.info("Pick two different roles.")
    else:
        pa = summary[summary["role_family"] == fa].set_index("skill")["pct_full_ads"]
        pb = summary[summary["role_family"] == fb].set_index("skill")["pct_full_ads"]
        keep = set(pa.nlargest(10).index) | set(pb.nlargest(10).index)
        cmp_ = pd.DataFrame({"skill": sorted(keep)})
        cmp_["a"] = cmp_["skill"].map(pa).fillna(0)
        cmp_["b"] = cmp_["skill"].map(pb).fillna(0)
        cmp_ = cmp_.assign(diff=cmp_["a"] - cmp_["b"]).sort_values("diff", ascending=False)
        order = list(cmp_["skill"])
        long = pd.concat([cmp_.assign(role=ra, pct=cmp_["a"]), cmp_.assign(role=rb, pct=cmp_["b"])])
        y = alt.Y("skill:N", sort=order, title=None)
        rule = alt.Chart(cmp_).mark_rule(color="#b5b5b5", strokeWidth=2).encode(
            y=y, x=alt.X("a:Q", title="% of full ads", scale=alt.Scale(domain=[0, 100]),
                         axis=alt.Axis(tickCount=10, grid=False)), x2="b:Q")
        dots = alt.Chart(long).mark_circle(size=110, opacity=1, stroke="white", strokeWidth=2).encode(
            y=y, x="pct:Q",
            color=alt.Color("role:N", title=None, scale=alt.Scale(domain=[ra, rb], range=[ROLE_COLORS[ra], ROLE_COLORS[rb]]),
                            legend=alt.Legend(orient="top")),
            tooltip=["skill", "role", alt.Tooltip("pct:Q", title="% of full ads", format=".0f")])
        show((rule + dots).properties(height=alt.Step(24)))
        st.caption(f"Top: skills that lean {ra}. Bottom: skills that lean {rb}.")

    if not by_level.empty:
        st.subheader("Skills by seniority")
        n_at = by_level.groupby("seniority")["full_ads_at_level"].max()
        levels_here = [lv for lv in SENIORITY_ORDER if lv in n_at.index]
        st.caption("Top 15 skills overall, % of full ads at each level (all data roles). Level comes from the job "
                   "title. " + ", ".join(f"{lv}: {int(n_at[lv])} ads" for lv in levels_here) + ".")
        top_l = summary[summary["role_family"] == "all"].nlargest(15, "pct_full_ads")["skill"]
        # full grid, so a skill no ad mentions at a level shows 0 instead of a blank cell
        grid = pd.MultiIndex.from_product([levels_here, list(top_l)], names=["seniority", "skill"]).to_frame(index=False)
        lv = grid.merge(by_level[["seniority", "skill", "pct_full_ads"]], how="left").fillna({"pct_full_ads": 0})
        lv["full_ads_at_level"] = lv["seniority"].map(n_at)
        lv["level"] = lv["seniority"].map(lambda x: f"{x} ({int(n_at[x])})")
        col_order = [f"{x} ({int(n_at[x])})" for x in levels_here]
        base = alt.Chart(lv).encode(
            x=alt.X("level:N", title=None, sort=col_order, axis=alt.Axis(labelAngle=0)),
            y=alt.Y("skill:N", title=None, sort=list(top_l)))
        cells = base.mark_rect(cornerRadius=2, stroke="white", strokeWidth=2).encode(
            color=alt.Color("pct_full_ads:Q", title="% of ads", scale=alt.Scale(range=SEQ, domain=[0, 100])),
            tooltip=["skill", "seniority", alt.Tooltip("pct_full_ads:Q", title="% of full ads"),
                     alt.Tooltip("full_ads_at_level:Q", title="full ads at level")])
        labels = base.mark_text(fontSize=11).encode(
            text=alt.Text("pct_full_ads:Q", format=".0f"),
            color=alt.condition(alt.datum.pct_full_ads > 45, alt.value("#ffffff"), alt.value("#191919")))
        show((cells + labels).properties(height=alt.Step(26)))
        if n_at.min() < 30:
            st.caption("Levels with fewer than 30 ads are rough: one ad moves a share by several points.")

# ---------- requirements ----------
def range_plot(df, group, order, by_role=False, x_max=None, height=None):
    """Middle half (25th-75th percentile) as a line, median as a dot: years asked per group."""
    base = alt.Chart(df).encode(y=alt.Y(f"{group}:N", sort=order, title=None, axis=alt.Axis(labelLimit=200)))
    rule = base.mark_rule(strokeWidth=3, color="#9dc8f7").encode(
        # room on the right for the "6 yrs (n=14)" label after the longest line
        x=alt.X("p25:Q", title="Years of experience asked",
                scale=alt.Scale(domain=[0, x_max or max(10, int(df["p75"].max()) + 4)], nice=False),
                axis=alt.Axis(tickCount=10, grid=False)), x2="p75:Q")
    color = (alt.Color(f"{group}:N", scale=ROLE_SCALE, legend=None) if by_role else alt.value(BLUE))
    tip = [f"{group}:N", alt.Tooltip("median:Q", title="median yrs"), alt.Tooltip("p25:Q", title="25th pct"),
           alt.Tooltip("p75:Q", title="75th pct"), alt.Tooltip("n:Q", title="ads stating years")]
    dot = base.mark_circle(size=140, opacity=1, stroke="white", strokeWidth=2).encode(x="median:Q", color=color,
                                                                                      tooltip=tip)
    text = base.mark_text(align="left", dx=10).encode(x="p75:Q", text=alt.Text("label:N"))   # right of the line
    return (rule + dot + text).properties(height=height or alt.Step(30))


def years_by(df, group):
    g = df.dropna(subset=["min_years_exp"]).groupby(group)["min_years_exp"]
    out = pd.DataFrame({"median": g.median(), "p25": g.quantile(0.25), "p75": g.quantile(0.75), "n": g.size()})
    out = out[out["n"] >= 5].reset_index()
    out["label"] = [f"{m:g} yrs  (n={int(n)})" for m, n in zip(out["median"], out["n"])]   # 4.5 stays 4.5
    return out


with tab_req:
    full = jobs[jobs["is_summary"] == 0]
    has_req = not (full["min_years_exp"].isna().all() and (full["min_degree"] == "").all())
    if not has_req:
        st.info("Requirements data (years of experience, degree) arrives with the next pipeline run. "
                "Run the pipeline and publish, or trigger the weekly GitHub Action.")
    else:
        roles_r = ["all"] + [f for f in ROLE_LABELS if f != "all" and f in set(full["role_family"])]
        role_r = st.radio("Role ", roles_r, format_func=ROLE_LABELS.get, horizontal=True, key="req_role")
        sub = full if role_r == "all" else full[full["role_family"] == role_r]
        yrs = sub["min_years_exp"].dropna()
        edu = sub[sub["min_degree"] != ""]
        st.caption(f"From {len(sub)} full job ads ({ROLE_LABELS[role_r]}). Read from the ad text: years = the lowest number "
                   "the ad asks for (\"3-5 years\" counts as 3, \"fresh graduates welcome\" as 0); degree = the lowest level "
                   "mentioned (\"Bachelor's or Master's\" counts as Bachelor, with Master's preferred).")
        cards([
            {"label": "State years of experience", "value": f"{100 * len(yrs) / max(len(sub), 1):.0f}%",
             "sub": f"{len(yrs)} of {len(sub)} full ads"},
            {"label": "Typical ask", "value": f"{yrs.median():.0f} yrs" if len(yrs) else "-",
             "sub": f"middle half: {yrs.quantile(.25):.0f} to {yrs.quantile(.75):.0f} yrs" if len(yrs) else ""},
            {"label": "Bachelor's is the minimum", "value": f"{100 * (edu['min_degree'] == 'Bachelor').mean():.0f}%" if len(edu) else "-",
             "sub": f"of {len(edu)} ads that state a degree"},
            {"label": "Master's preferred", "value": f"{100 * (pd.to_numeric(edu['master_preferred'], errors='coerce') == 1).mean():.0f}%" if len(edu) else "-",
             "sub": "\"Bachelor's or Master's\" style asks"},
        ], "kpi")
        st.write("")

        REQ_H = 170   # same height for both charts in a row, so their axes line up
        left, right = st.columns(2)
        with left:
            st.subheader("Years of experience asked")
            buckets = pd.cut(yrs, bins=[-1, 1, 3, 5, 9, 99], labels=["0-1 yrs", "2-3 yrs", "4-5 yrs", "6-9 yrs", "10+ yrs"])
            bdf = buckets.value_counts().reindex(["0-1 yrs", "2-3 yrs", "4-5 yrs", "6-9 yrs", "10+ yrs"]).fillna(0)
            bdf = bdf.rename_axis("bucket").reset_index(name="ads")
            bdf["_label"] = bdf["ads"].astype(int).astype(str)
            b = alt.Chart(bdf).encode(
                y=alt.Y("bucket:N", sort=list(bdf["bucket"]), title=None),
                x=alt.X("ads:Q", title="Full ads", axis=alt.Axis(grid=False, tickCount=5, tickMinStep=1, format="d"),
                        scale=alt.Scale(domain=[0, max(float(bdf["ads"].max()), 1) * 1.15], nice=False)),
                tooltip=["bucket", "ads"])
            show((b.mark_bar(color=BLUE, cornerRadiusEnd=4, size=14) + b.mark_text(align="left", dx=4).encode(text="_label:N"))
                 .properties(height=REQ_H))
        with right:
            st.subheader("Minimum degree")
            levels = ["Diploma", "Bachelor", "Master", "PhD"]
            ddf = edu["min_degree"].value_counts().reindex(levels).fillna(0).rename_axis("degree").reset_index(name="ads")
            ddf["pct"] = 100 * ddf["ads"] / max(len(edu), 1)
            ddf["_label"] = ddf.apply(lambda r: f"{r['pct']:.0f}%  ({int(r['ads'])})", axis=1)
            d = alt.Chart(ddf).encode(
                y=alt.Y("degree:N", sort=levels, title=None),
                x=alt.X("pct:Q", title="% of ads that state a degree", axis=alt.Axis(grid=False, tickCount=5),
                        scale=alt.Scale(domain=[0, 115], nice=False)),
                tooltip=["degree", "ads", alt.Tooltip("pct:Q", format=".0f")])
            show((d.mark_bar(color=BLUE, cornerRadiusEnd=4, size=14) + d.mark_text(align="left", dx=4).encode(text="_label:N"))
                 .properties(height=REQ_H))
            st.caption(f"{len(sub) - len(edu)} of {len(sub)} full ads don't state a degree.")

        by_r = years_by(full.assign(role=full["role_family"].map(ROLE_LABELS)), "role")
        by_l = years_by(sub, "seniority")
        p75s = pd.concat([by_r["p75"], by_l["p75"]])
        x_max = max(10, int(p75s.max()) + 4) if len(p75s) else 10      # one x range for both charts
        rng_h = 36 * max(len(by_r), len(by_l), 1)                       # one height for both charts
        left, right = st.columns(2)
        with left:
            st.subheader("Typical years by role")
            if len(by_r):
                show(range_plot(by_r, "role", list(by_r.sort_values("median", ascending=False)["role"]), by_role=True,
                                x_max=x_max, height=rng_h))
                st.caption("Dot = median, line = middle half of ads. Roles with fewer than 5 ads stating years are hidden.")
        with right:
            st.subheader("Typical years by level")
            if len(by_l):
                show(range_plot(by_l, "seniority", [lv for lv in SENIORITY_ORDER if lv in set(by_l["seniority"])],
                                x_max=x_max, height=rng_h))
                st.caption(f"{ROLE_LABELS[role_r]}. Levels with fewer than 5 ads stating years are hidden.")

        st.subheader("Degree fields asked for")
        fields = edu["degree_fields"].str.split(";").explode()
        fields = fields[fields.astype(bool)]
        if len(fields):
            fdf = fields.value_counts().rename_axis("field").reset_index(name="ads")
            fdf["pct"] = 100 * fdf["ads"] / max(len(edu), 1)
            show(bar_h(fdf, "pct", "field", "% of ads that state a degree", suffix="%",
                       tooltip=["field", "ads", alt.Tooltip("pct:Q", format=".0f")]))
            st.caption("An ad can list several fields (\"Computer Science, Statistics or related\"), so shares add up to more than 100%.")

        st.subheader("Soft skills asked for")
        soft = sub["soft_skills"].str.split(";").explode()
        soft = soft[soft.astype(bool)]
        if len(soft):
            sdf = soft.value_counts().rename_axis("skill").reset_index(name="ads")
            sdf["pct"] = 100 * sdf["ads"] / max(len(sub), 1)
            show(bar_h(sdf, "pct", "skill", "% of full ads", suffix="%",
                       tooltip=["skill", "ads", alt.Tooltip("pct:Q", format=".0f")]))
            st.caption(f"Share of {len(sub)} full ads ({ROLE_LABELS[role_r]}) that mention each soft skill. "
                       "Kept separate from the tech skills, so they never change tech skill shares or match scores.")
        else:
            st.caption("Soft skills arrive with the next pipeline run.")

# ---------- rising skills ----------
with tab_trend:
    tcfg = meta.get("trend", {})
    if trend.empty:
        st.info("Not enough history yet for trends.")
    else:
        roles_t = [r for r in ROLE_LABELS if r in set(trend["role_family"])]
        role_t = st.radio("Role ", roles_t, format_func=ROLE_LABELS.get, horizontal=True, key="trend_role")
        coh = tcfg.get("cohorts", {}).get(role_t, {})
        n_rec, n_base = coh.get("recent", 0), coh.get("baseline", 0)
        field = "posting date" if tcfg.get("date_field") == "job_posted_at_utc" else "first seen date"
        st.caption(f"Skill share in ads posted in the last {tcfg.get('recent_days')} days ({n_rec} ads) vs "
                   f"{tcfg.get('recent_days')} to {tcfg.get('baseline_days')} days ago ({n_base} ads), by {field}. "
                   "* = likely real after correcting for testing ~50 skills at once (q < 0.10). "
                   "Bars without * are hints that could be noise.")
        if role_t == "all":
            st.caption("All roles: the older ads are re-weighted to the recent role mix, so a shift in role mix "
                       "(e.g. fewer data scientist ads) doesn't show up as a skill trend.")
        if min(n_rec, n_base) < 20:
            st.warning(f"Small sample ({n_rec} vs {n_base} ads). Treat this as a hint, not a finding.")

        t = trend[trend["role_family"] == role_t].copy()
        t = pd.concat([t.nlargest(10, "change_pts"), t.nsmallest(5, "change_pts")]).drop_duplicates("skill")
        t["direction"] = t["change_pts"].map(lambda v: "Rising" if v >= 0 else "Falling")
        real = t["likely_real"].astype(str).eq("True") if "likely_real" in t else t["z"].abs() >= 2
        t["_label"] = [f"{v:+.0f} pts{' *' if r else ''}" for v, r in zip(t["change_pts"], real)]
        t = t.sort_values("change_pts", ascending=False)
        lo, hi = min(t["change_pts"].min(), 0) - 6, max(t["change_pts"].max(), 0) + 6   # room for labels
        base = alt.Chart(t).encode(
            y=alt.Y("skill:N", sort=list(t["skill"]), title=None),
            x=alt.X("change_pts:Q", title="Change in share (percentage points)",
                    scale=alt.Scale(domain=[lo, hi], nice=False), axis=alt.Axis(grid=False, tickCount=8)),
            tooltip=["skill", alt.Tooltip("baseline_pct:Q", title="older ads %"),
                     alt.Tooltip("recent_pct:Q", title="recent ads %"),
                     alt.Tooltip("change_pts:Q", title="change (pts)"), alt.Tooltip("z:Q", title="z-score")]
                    + ([alt.Tooltip("q:Q", title="q-value")] if "q" in t else []))
        bars = base.mark_bar(cornerRadiusEnd=4, size=14).encode(
            color=alt.Color("direction:N", title=None,
                            scale=alt.Scale(domain=["Rising", "Falling"], range=[BLUE, RED]),
                            legend=alt.Legend(orient="top")))
        text = base.mark_text(dx=alt.ExprRef("datum.change_pts >= 0 ? 4 : -4"),
                              align=alt.ExprRef("datum.change_pts >= 0 ? 'left' : 'right'")).encode(
            text="_label:N")
        zero = alt.Chart(pd.DataFrame({"x": [0]})).mark_rule(color="#999999").encode(x="x:Q")
        show((bars + zero + text).properties(height=alt.Step(26)))

    if not new_terms.empty:
        st.subheader("New terms to watch")
        st.caption("Tool-like words in recent ads that the skill dictionary does not track yet, "
                   "seen at 3+ employers. Reviewed by hand: real tools get added as skills.")
        st.dataframe(new_terms[["term", "recent_ads", "recent_employers", "change_pts"]].head(15),
                     hide_index=True, width="stretch",
                     column_config={"term": "Term", "recent_ads": "Recent ads",
                                    "recent_employers": "Employers", "change_pts": "Change (pts)"})

# ---------- job explorer ----------
with tab_jobs:
    f1, f2, f3 = st.columns([2, 2, 3])
    roles_f = f1.multiselect("Role", sorted(jobs["role"].unique()), placeholder="All roles")
    states_f = f2.multiselect("State", sorted(jobs["job_state"].unique()), placeholder="All states")
    all_skills = sorted({s for row in jobs["skills"] for s in row.split(";") if s})
    skills_f = f3.multiselect("Must mention all of", all_skills, placeholder="Any skills")
    g1, g2, g3 = st.columns([3, 2, 1])
    query = g1.text_input("Search title or employer", placeholder="e.g. databricks, bank, senior")
    levels_f = g2.multiselect("Level", SENIORITY_ORDER, placeholder="All levels")
    full_only = g3.toggle("Full ads only", value=False)
    mfg_only = g3.toggle("Manufacturing / semiconductor", value=False)
    hide_agency = g3.toggle("Hide agency ads", value=False,
                            help="Posted by a recruiter or outsourcing firm for a client company")
    show_stale = g3.toggle(f"Show stale ads ({n_stale})", value=False,
                           help="Still listed 180+ days after posting, often evergreen or CV-collecting ads. "
                                "Left out of every chart.")

    view = jobs_all if show_stale else jobs
    if roles_f:
        view = view[view["role"].isin(roles_f)]
    if states_f:
        view = view[view["job_state"].isin(states_f)]
    for sk in skills_f:
        view = view[view["skills"].str.split(";").apply(lambda xs, sk=sk: sk in xs)]
    if query:
        q = query.lower()
        view = view[view["job_title"].str.lower().str.contains(q, regex=False)
                    | view["employer_name"].fillna("").str.lower().str.contains(q, regex=False)]
    if levels_f:
        view = view[view["seniority"].isin(levels_f)]
    if full_only:
        view = view[view["is_summary"] == 0]
    if mfg_only:
        view = view[view["is_manufacturing"] == 1]
    if hide_agency:
        view = view[view["is_agency"] == 0]
    view = view.assign(note=[", ".join(t for t, on in (("Agency", a), ("Stale", st_), ("Date = first seen", d)) if on)
                             for a, st_, d in zip(view["is_agency"], view["is_stale"], view["date_is_seen"])])

    st.caption(f"{len(view)} of {len(jobs_all) if show_stale else len(jobs)} jobs. "
               + ("Includes stale ads (still listed 180+ days after posting)." if show_stale
                  else f"{n_stale} stale ads (180+ days old) hidden; switch on to see them.")
               + " Newest finds first: Added is the day we first saw the ad, Posted is the employer's date."
               + " When a source gives no posting date, Posted shows the Added date (blank for the first few days' ads).")
    st.dataframe(
        view.sort_values(["added", "posted"], ascending=False)[
            ["job_title", "employer_name", "note", "role", "seniority", "min_years_exp", "job_state", "added", "posted",
             "job_apply_link", "skills"]],
        hide_index=True, width="stretch", height=560,
        column_config={"job_title": "Title", "employer_name": "Employer", "note": "Note", "role": "Role", "seniority": "Level",
                       "min_years_exp": st.column_config.NumberColumn("Yrs", format="%d"),
                       "job_state": "State", "added": "Added", "posted": "Posted",
                       "skills": st.column_config.TextColumn("Skills", width="large"),
                       "job_apply_link": st.column_config.LinkColumn("Link", display_text="Open")})

# ---------- salary ----------
with tab_pay:
    pay = jobs.dropna(subset=["salary_min_month"]).copy()
    st.caption(f"Only {len(pay)} of {len(jobs)} ads ({100 * len(pay) / max(len(jobs), 1):.0f}%) state a salary, "
               "so this is a small, non-random sample. Monthly MYR; yearly and hourly pay converted.")
    if len(pay) < 5:
        st.info("Too few ads with salary to show.")
    else:
        pay["salary_max_month"] = pay["salary_max_month"].fillna(pay["salary_min_month"])
        # "up to RM15k" is a ceiling, not a known salary: plot only the top end, as an open circle
        is_cap = pay["salary_type"].eq("cap") if "salary_type" in pay else False
        pay["kind"] = ["Up to (ceiling only)" if c else "Range" for c in is_cap]
        pay.loc[is_cap, "salary_min_month"] = None
        pay["label"] = pay["job_title"].str.slice(0, 45) + " | " + pay["employer_name"].fillna("").str.slice(0, 25)
        base = alt.Chart(pay).encode(
            y=alt.Y("label:N", sort=alt.EncodingSortField("salary_max_month", order="descending"), title=None,
                    axis=alt.Axis(labelLimit=320)),
            tooltip=["job_title", "employer_name", "role",
                     alt.Tooltip("salary_min_month:Q", title="min RM/month", format=",.0f"),
                     alt.Tooltip("salary_max_month:Q", title="max RM/month", format=",.0f")])
        rule = base.mark_rule(color=BLUE, strokeWidth=2).encode(
            x=alt.X("salary_min_month:Q", title="RM per month"), x2="salary_max_month:Q")
        dots = base.mark_circle(color=BLUE, size=70, opacity=1).encode(x="salary_min_month:Q") + \
            base.mark_point(color=BLUE, size=70, filled=False, strokeWidth=2, opacity=1).encode(
                x="salary_max_month:Q",
                shape=alt.Shape("kind:N", title=None, legend=alt.Legend(orient="top"),
                                scale=alt.Scale(domain=["Range", "Up to (ceiling only)"], range=["circle", "circle"])),
                fill=alt.Fill("kind:N", legend=None, scale=alt.Scale(domain=["Range", "Up to (ceiling only)"],
                                                                     range=[BLUE, "transparent"])))
        show((rule + dots).properties(height=alt.Step(26)))

# ---------- about ----------
with tab_about:
    src = meta.get("sources", {})
    st.markdown(f"""
**What this is.** A weekly pipeline that collects open data job ads, cleans them, and measures which skills
employers ask for. Bronze (raw API JSON), silver (incremental upsert per job), gold (deduped jobs, skills,
trends), published here as small tables. Job descriptions are processed but not republished.

**Sources.** Headcount Labs Jobs API (jobs from company career sites and ATS systems) and JSearch on RapidAPI
(Google for Jobs). Job mix by source: {", ".join(f"{k}: {v}" for k, v in src.items())}.
JobStreet and LinkedIn are not included: their terms and robots.txt do not allow automated collection.

**How to read it.**
- Skill shares use *full ads only*, because aggregator summaries rarely list tools.
- Duplicates (same title and employer on several sites or locations) are merged.
- Rising skills compare recent and older ads. Older ads that are still open skew toward hard-to-fill roles,
  so early trends are a hint. With weekly runs, trends switch to the date each job was first seen.
- Salary: few ads state one, so salary numbers are illustrative only.
""")
