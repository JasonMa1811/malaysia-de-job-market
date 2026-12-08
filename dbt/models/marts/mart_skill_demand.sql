-- Share of live jobs asking for each skill, per role family and for all roles together.
-- The same numbers as Python's skill_summary.csv, rebuilt in SQL from the star schema
-- (tests/assert_skill_demand_matches_python.sql checks that they agree).
with live as (
    select job_uid, role_family, is_summary
    from {{ ref('fct_job_posting') }}
    where is_live
),

family_totals as (
    select role_family, count(*) as jobs, countif(not is_summary) as full_ads
    from live
    group by role_family
    union all
    select 'all', count(*), countif(not is_summary)
    from live
),

job_skill as (
    select l.role_family, l.is_summary, b.skill
    from live as l
    join {{ ref('bridge_job_skill') }} as b using (job_uid)
),

skill_counts as (
    select role_family, skill, count(*) as n, countif(not is_summary) as n_full
    from job_skill
    group by role_family, skill
    union all
    select 'all', skill, count(*), countif(not is_summary)
    from job_skill
    group by skill
)

select
    c.role_family,
    c.skill,
    d.category,
    c.n                                                   as jobs_with_skill,
    f.jobs                                                as jobs_in_family,
    round(100 * c.n / f.jobs, 1)                          as pct,
    c.n_full                                              as full_ads_with_skill,
    f.full_ads                                            as full_ads_in_family,
    round(100 * safe_divide(c.n_full, f.full_ads), 1)     as pct_full_ads
from skill_counts as c
join family_totals as f using (role_family)
join {{ ref('dim_skill') }} as d using (skill)
