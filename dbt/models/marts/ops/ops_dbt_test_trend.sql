{{ config(enabled=target.type == 'duckdb') }}
-- Grain: one row per dbt invocation that ran tests. ops.dbt_runs is filled by
-- `psa ops ingest-dbt-artifacts` on the machine that runs dbt; it is not loaded to BigQuery.
select
    invocation_id,
    min(generated_at) as generated_at,
    min(target) as target,
    min(command) as command,
    cast(sum(case when resource_type = 'test' then 1 else 0 end) as {{ dbt.type_bigint() }}) as n_data_tests,
    cast(sum(case when resource_type = 'unit_test' then 1 else 0 end) as {{ dbt.type_bigint() }}) as n_unit_tests,
    cast(sum(case when status = 'pass' then 1 else 0 end) as {{ dbt.type_bigint() }}) as n_pass,
    cast(sum(case when status = 'warn' then 1 else 0 end) as {{ dbt.type_bigint() }}) as n_warn,
    cast(sum(case when status = 'fail' then 1 else 0 end) as {{ dbt.type_bigint() }}) as n_fail,
    cast(sum(case when status = 'error' then 1 else 0 end) as {{ dbt.type_bigint() }}) as n_error,
    cast(sum(case when status = 'skipped' then 1 else 0 end) as {{ dbt.type_bigint() }}) as n_skipped,
    cast(sum(coalesce(failures, 0)) as {{ dbt.type_bigint() }}) as failing_rows,
    sum(execution_time_s) as test_time_s
from {{ source('ops', 'dbt_runs') }}
where resource_type in ('test', 'unit_test')
group by invocation_id
