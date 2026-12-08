-- One row per deduplicated job ad. Casts the all-STRING raw table into proper types,
-- turns '1'/'0' flags into booleans and normalises the free-text employment type.
with src as (
    select * from {{ source('raw', 'jobs_clean') }}
)

select
    job_uid,
    nullif(trim(job_title), '')                                   as job_title,
    coalesce(nullif(trim(employer_name), ''), '(unknown)')        as employer_name,
    to_hex(md5(lower(coalesce(nullif(trim(employer_name), ''), '(unknown)'))))
                                                                  as employer_key,
    role_family,
    seniority,

    is_relevant = '1'                                             as is_relevant,
    is_open = '1'                                                 as is_open,
    is_stale = '1'                                                as is_stale,
    is_agency = '1'                                               as is_agency,
    is_summary = '1'                                              as is_summary,
    is_manufacturing = '1'                                        as is_manufacturing,
    lower(job_is_remote) in ('true', '1')                         as is_remote,

    source_name,
    all_sources,
    nullif(job_publisher, '')                                     as job_publisher,
    all_publishers,
    safe_cast(n_copies as int64)                                  as n_copies,
    nullif(trim(job_city), '')                                    as job_city,
    nullif(trim(job_state), '')                                   as job_state,
    nullif(job_country, '')                                       as job_country,

    nullif(trim(job_employment_type), '')                         as employment_type_raw,
    case
        when nullif(trim(job_employment_type), '') is null                then null
        when regexp_contains(lower(job_employment_type), r'intern')        then 'Internship'
        when regexp_contains(lower(job_employment_type), r'contract|temp') then 'Contract'
        when regexp_contains(lower(job_employment_type), r'part[ _-]?time') then 'Part-time'
        when regexp_contains(lower(job_employment_type), r'full[ _-]?time|regular|permanent') then 'Full-time'
        else 'Other'
    end                                                           as employment_type,

    safe_cast(nullif(job_posted_at_utc, '') as timestamp)         as posted_at,
    safe_cast(nullif(first_seen_at, '') as timestamp)             as first_seen_at,

    safe_cast(nullif(salary_min_month, '') as float64)            as salary_min_myr_month,
    safe_cast(nullif(salary_max_month, '') as float64)            as salary_max_myr_month,
    nullif(salary_type, '')                                       as salary_type,

    nullif(skills, '')                                            as skills,
    safe_cast(n_skills as int64)                                  as n_skills,
    nullif(soft_skills, '')                                       as soft_skills,
    safe_cast(nullif(min_years_exp, '') as int64)                 as min_years_exp,
    nullif(min_degree, '')                                        as min_degree,
    case master_preferred when '1' then true when '0' then false end as master_preferred,
    nullif(degree_fields, '')                                     as degree_fields,
    safe_cast(desc_chars as int64)                                as desc_chars,
    nullif(job_apply_link, '')                                    as job_apply_link,
    nullif(search_query, '')                                      as search_query,
    _loaded_at
from src
