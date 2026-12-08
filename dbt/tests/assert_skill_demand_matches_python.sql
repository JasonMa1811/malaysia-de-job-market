-- Reconciliation: the SQL star schema must reproduce Python's skill_summary counts exactly.
-- Returns one row per (role_family, skill) that is missing on either side or has different counts.
select
    coalesce(d.role_family, p.role_family) as role_family,
    coalesce(d.skill, p.skill)             as skill,
    d.jobs_with_skill                      as dbt_jobs_with_skill,
    p.jobs_with_skill                      as python_jobs_with_skill,
    d.full_ads_with_skill                  as dbt_full_ads_with_skill,
    p.full_ads_with_skill                  as python_full_ads_with_skill
from {{ ref('mart_skill_demand') }} as d
full outer join {{ ref('stg_skill_summary') }} as p
    on d.role_family = p.role_family and d.skill = p.skill
where d.skill is null
   or p.skill is null
   or d.jobs_with_skill != p.jobs_with_skill
   or d.jobs_in_family != p.jobs_in_family
   or d.full_ads_with_skill != p.full_ads_with_skill
   or d.full_ads_in_family != p.full_ads_in_family
