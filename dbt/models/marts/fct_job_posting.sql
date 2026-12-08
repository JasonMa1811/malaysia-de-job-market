-- Grain: one row per deduplicated job ad (all role families, open and closed).
-- Most questions filter on is_live: a relevant data role, still open, not a stale evergreen ad.
select
    j.job_uid,
    j.employer_key,
    j.job_title,
    j.role_family,
    j.seniority,
    case j.seniority
        when 'Intern/Junior'  then 1
        when 'Mid'            then 2
        when 'Senior'         then 3
        when 'Lead/Principal' then 4
        when 'Manager/Head'   then 5
    end                                                    as seniority_rank,

    j.is_relevant and j.is_open and not j.is_stale         as is_live,
    j.is_relevant,
    j.is_open,
    j.is_stale,
    j.is_agency,
    j.is_summary,
    j.is_manufacturing,
    j.is_remote,

    j.employment_type,
    j.job_state,
    j.job_city,
    j.source_name,
    j.all_sources,
    j.n_copies,

    j.posted_at,
    date(j.posted_at)                                      as posted_date,
    j.first_seen_at,
    date(j.first_seen_at)                                  as first_seen_date,

    j.salary_min_myr_month,
    j.salary_max_myr_month,
    j.salary_type,
    j.min_years_exp,
    j.min_degree,
    j.master_preferred,
    j.n_skills,
    j.desc_chars,
    j.job_apply_link
from {{ ref('stg_jobs') }} as j
