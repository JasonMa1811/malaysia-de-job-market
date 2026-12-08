-- One row per skill in the dictionary.
select
    to_hex(md5(skill)) as skill_key,
    skill,
    category
from {{ ref('stg_skills') }}
