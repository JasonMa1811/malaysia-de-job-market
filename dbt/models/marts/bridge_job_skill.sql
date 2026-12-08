-- Many-to-many link between job ads and skills: one row per job x skill.
select
    js.job_uid,
    s.skill_key,
    js.skill
from {{ ref('stg_job_skills') }} as js
join {{ ref('dim_skill') }} as s
    on s.skill = js.skill
