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
}
COUNTRY_NAMES = {"my": "Malaysia", "jp": "Japan", "sg": "Singapore"}
# one fixed colour per role, used on every tab (categorical slots 1-5, validated; roles are always labelled)
ROLE_COLORS = {"Data Engineer": "#257de0", "Analytics Engineer": "#f47230", "Data Analyst": "#00b894",
               "BI": "#f2a600", "Data Scientist / ML": "#ee7fac"}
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
def load(cc):
    d = DATA_ROOT / cc
    read = lambda name: pd.read_csv(d / name) if (d / name).exists() else pd.DataFrame()
    jobs = read("jobs.csv")
    if not jobs.empty:
        jobs["role"] = jobs["role_family"].map(ROLE_LABELS).fillna(jobs["role_family"])
        jobs["skills"] = jobs["skills"].fillna("")
        jobs["job_state"] = jobs["job_state"].fillna("Not stated").replace(
            {"Federal Territory of Kuala Lumpur": "Kuala Lumpur"})
        jobs["posted"] = pd.to_datetime(jobs["job_posted_at_utc"], errors="coerce", utc=True).dt.date
    meta = json.loads((d / "meta.json").read_text()) if (d / "meta.json").exists() else {}
    return jobs, read("skill_summary.csv"), read("skill_trend.csv"), read("new_terms.csv"), meta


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
jobs, summary, trend, new_terms, meta = load(cc)
country = COUNTRY_NAMES.get(cc, cc.upper())

st.markdown(f"""<div class="hero">
<h1>{country} data job market</h1>
<p>What employers actually ask for in data engineering, analytics, BI and data science roles, from open job ads.</p>
<div class="chips"><span class="chip">Updated {meta.get('generated_at', '?')}</span>
<span class="chip">{meta.get('open_relevant_jobs', len(jobs)):,} open jobs</span>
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


tab_over, tab_me, tab_skills, tab_trend, tab_jobs, tab_pay, tab_about = st.tabs(
    ["Overview", "Check my skills", "Skills by role", "Rising skills", "Job explorer", "Salary", "About the data"])

# ---------- overview ----------
with tab_over:
    n_jobs, n_full = meta.get("open_relevant_jobs", len(jobs)), meta.get("full_ads", 0)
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
    by_emp = jobs.groupby("employer_name").size().reset_index(name="jobs").nlargest(12, "jobs")
    show(bar_h(by_emp, "jobs", "employer_name", "Open jobs"))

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

        st.markdown(f"**{target} jobs that fit you best**")
        pool = jobs[(jobs["role_family"] == fam) & (jobs["is_summary"] == 0)].copy()
        pool["skill_set"] = pool["skills"].str.split(";").apply(lambda xs: {x for x in xs if x})
        pool = pool[pool["skill_set"].apply(len) >= 3]
        pool["You have"] = pool["skill_set"].apply(lambda xs: ", ".join(sorted(xs & set(mine))))
        pool["Missing"] = pool["skill_set"].apply(lambda xs: ", ".join(sorted(xs - set(mine))))
        pool["Match"] = pool["skill_set"].apply(lambda xs: 100 * len(xs & set(mine)) / len(xs))
        pool = pool.sort_values(["Match", "posted"], ascending=False).head(25)
        st.dataframe(pool[["Match", "job_title", "employer_name", "job_state", "You have", "Missing", "job_apply_link"]],
                     hide_index=True, width="stretch",
                     column_config={"Match": st.column_config.ProgressColumn("Match", format="%.0f%%", min_value=0, max_value=100),
                                    "job_title": "Title", "employer_name": "Employer", "job_state": "State",
                                    "Missing": st.column_config.TextColumn("Missing", width="medium"),
                                    "job_apply_link": st.column_config.LinkColumn("Link", display_text="Open")})
        st.caption("Match per job = share of the skills that ad mentions which you have. Full ads with 3+ skills only.")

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

    st.subheader("Compare roles")
    st.caption("Top 15 skills overall, % of full ads per role. Darker = asked for more often.")
    top = summary[summary["role_family"] == "all"].nlargest(15, "pct_full_ads")["skill"]
    heat = summary[summary["skill"].isin(top) & (summary["role_family"] != "all")].copy()
    heat["role"] = heat["role_family"].map(ROLE_LABELS)
    base = alt.Chart(heat).encode(
        x=alt.X("role:N", title=None, sort=[ROLE_LABELS[f] for f in ROLE_LABELS if f != "all"],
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
    g1, g2 = st.columns([3, 1])
    query = g1.text_input("Search title or employer", placeholder="e.g. databricks, bank, senior")
    full_only = g2.toggle("Full ads only", value=False)

    view = jobs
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
    if full_only:
        view = view[view["is_summary"] == 0]

    st.caption(f"{len(view)} of {len(jobs)} jobs")
    st.dataframe(
        view.sort_values("posted", ascending=False)[
            ["job_title", "employer_name", "role", "job_state", "posted", "job_apply_link", "skills"]],
        hide_index=True, width="stretch", height=560,
        column_config={"job_title": "Title", "employer_name": "Employer", "role": "Role",
                       "job_state": "State", "posted": "Posted",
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
