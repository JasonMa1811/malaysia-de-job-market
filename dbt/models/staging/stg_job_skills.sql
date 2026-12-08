-- One row per job x skill, unpacked from the ';'-separated skills column.
select distinct
    j.job_uid,
    trim(skill) as skill
from {{ ref('stg_jobs') }} as j,
    unnest(split(j.skills, ';')) as skill
where trim(skill) != ''
