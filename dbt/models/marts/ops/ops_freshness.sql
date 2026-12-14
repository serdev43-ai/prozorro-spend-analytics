-- Grain: one row per raw table. Computed when the model is built (dbt_build, right after a load).
-- data_lag: newest business timestamp vs now; pipeline_lag: newest ingestion vs now.
-- Thresholds match the dbt source freshness config (_prozorro__sources.yml).
with tenders as (
    select
        'raw.prozorro_tenders' as table_name,
        max(date_modified) as max_data_ts,
        max(_ingested_at) as max_ingested_at,
        count(*) as n_rows,
        26 as warn_after_h,
        50 as error_after_h
    from {{ source('raw', 'prozorro_tenders') }}
),

fx as (
    select
        'raw.nbu_fx_rates' as table_name,
        max({{ dbt.cast('rate_date', api.Column.translate_type('timestamp')) }}) as max_data_ts,
        max(_ingested_at) as max_ingested_at,
        count(*) as n_rows,
        50 as warn_after_h,
        74 as error_after_h
    from {{ source('raw', 'nbu_fx_rates') }}
),

unioned as (
    select * from tenders
    union all
    select * from fx
),

lags as (
    select
        *,
        {{ dbt.current_timestamp() }} as measured_at,
        {{ dbt.datediff('max_data_ts', dbt.current_timestamp(), 'minute') }} / 60.0 as data_lag_h,
        {{ dbt.datediff('max_ingested_at', dbt.current_timestamp(), 'minute') }} / 60.0 as pipeline_lag_h
    from unioned
)

select
    *,
    case
        when pipeline_lag_h is null or pipeline_lag_h > error_after_h then 'error'
        when pipeline_lag_h > warn_after_h then 'warn'
        else 'ok'
    end as freshness_status
from lags
