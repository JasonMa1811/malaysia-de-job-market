-- Python's skill-share numbers, typed. Only used by the reconciliation test.
select
    role_family,
    skill,
    safe_cast(jobs_with_skill as int64)     as jobs_with_skill,
    safe_cast(jobs_in_family as int64)      as jobs_in_family,
    safe_cast(full_ads_with_skill as int64) as full_ads_with_skill,
    safe_cast(full_ads_in_family as int64)  as full_ads_in_family
from {{ source('raw', 'skill_summary') }}
