-- Grain: one row per (source, window_date). Health of ingestion per day: how many runs, how much
-- data, how many retries/404s/quarantined records, and the status of the latest run.
with runs as (
    select
        *,
        cast(window_start as date) as window_date
    from {{ ref('stg_ops__ingest_runs') }}
),

latest as (
    select
        source,
        window_date,
        status as latest_status,
        started_at as latest_started_at
    from runs
    where true
    qualify row_number() over (partition by source, window_date order by started_at desc) = 1
)

select
    r.source,
    r.window_date,
    cast(count(*) as {{ dbt.type_bigint() }}) as n_runs,
    cast(sum(case when r.status = 'success' then 1 else 0 end) as {{ dbt.type_bigint() }}) as n_success,
    cast(sum(case when r.status = 'failed' then 1 else 0 end) as {{ dbt.type_bigint() }}) as n_failed,
    cast(sum(r.rows_written) as {{ dbt.type_bigint() }}) as rows_written,
    cast(sum(r.details_fetched) as {{ dbt.type_bigint() }}) as details_fetched,
    cast(sum(r.details_404) as {{ dbt.type_bigint() }}) as details_404,
    cast(sum(r.http_requests) as {{ dbt.type_bigint() }}) as http_requests,
    cast(sum(r.http_retries) as {{ dbt.type_bigint() }}) as http_retries,
    cast(sum(r.quarantined) as {{ dbt.type_bigint() }}) as quarantined,
    cast(sum(r.drift_new_fields) as {{ dbt.type_bigint() }}) as drift_new_fields,
    max(r.list_items) as max_feed_versions_in_window,
    sum(r.duration_s) as total_duration_s,
    max(r.duration_s) as max_duration_s,
    l.latest_status,
    l.latest_started_at
from runs as r
inner join latest as l on r.source = l.source and r.window_date = l.window_date
group by r.source, r.window_date, l.latest_status, l.latest_started_at
