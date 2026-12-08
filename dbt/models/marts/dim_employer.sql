-- One row per employer. Name variants that differ only in case or spacing share one key.
with jobs as (
    select * from {{ ref('stg_jobs') }}
)

select
    employer_key,
    -- the spelling used on the most ads (ties: alphabetical)
    array_agg(employer_name order by name_ads desc, employer_name limit 1)[offset(0)] as employer_name,
    sum(name_ads)                                   as n_jobs,
    sum(live_ads)                                   as n_live_jobs,
    logical_or(any_agency)                          as is_agency,
    min(first_seen_at)                              as first_seen_at
from (
    select
        employer_key,
        employer_name,
        count(*)                                                     as name_ads,
        countif(is_relevant and is_open and not is_stale)            as live_ads,
        logical_or(is_agency)                                        as any_agency,
        min(first_seen_at)                                           as first_seen_at
    from jobs
    group by employer_key, employer_name
)
group by employer_key
