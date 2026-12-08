-- Data-quality gate: a normal week has about 600 live data jobs. If the count falls below
-- var('min_live_jobs'), an API or parsing change probably broke ingestion, so fail the run
-- (the workflow then skips publishing and the dashboard keeps last week's numbers).
select count(*) as live_jobs
from {{ ref('fct_job_posting') }}
where is_live
having count(*) < {{ var('min_live_jobs') }}
