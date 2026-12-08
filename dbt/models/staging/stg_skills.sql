-- The skill dictionary: one row per skill.
select
    trim(skill)    as skill,
    trim(category) as category
from {{ source('raw', 'skills') }}
