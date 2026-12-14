---
title: Pipeline health
---

**Question: is the data fresh, did every day load, and are the tests passing?**

```sql freshness
select
    table_name,
    freshness_status,
    pipeline_lag_h,
    data_lag_h,
    max_ingested_at,
    max_data_ts,
    n_rows,
    warn_after_h,
    error_after_h
from psa.ops_freshness
order by table_name
```

<DataTable data={freshness}>
    <Column id=table_name title="Table"/>
    <Column id=freshness_status title="Status" contentType=colorscale/>
    <Column id=pipeline_lag_h title="Hours since ingestion" fmt=num1/>
    <Column id=data_lag_h title="Age of newest record (h)" fmt=num1/>
    <Column id=n_rows fmt=num0/>
    <Column id=warn_after_h title="Warn after (h)"/>
    <Column id=error_after_h title="Error after (h)"/>
</DataTable>

```sql runs
select
    window_date,
    source,
    rows_written,
    details_fetched,
    http_retries,
    details_404,
    quarantined,
    n_runs,
    n_failed,
    latest_status,
    total_duration_s
from psa.ops_ingest_runs_daily
order by window_date desc, source
```

```sql prozorro_runs
select window_date, rows_written, details_fetched
from psa.ops_ingest_runs_daily
where source = 'prozorro'
order by window_date
```

<BarChart data={prozorro_runs} x=window_date y=rows_written title="Prozorro: sampled tender versions written per window day"/>

<DataTable data={runs} rows=20>
    <Column id=window_date title="Window"/>
    <Column id=source/>
    <Column id=rows_written title="Rows" fmt=num0/>
    <Column id=details_fetched title="Details" fmt=num0/>
    <Column id=http_retries title="Retries"/>
    <Column id=details_404 title="404"/>
    <Column id=quarantined title="Quarantined"/>
    <Column id=n_runs title="Runs"/>
    <Column id=n_failed title="Failed runs"/>
    <Column id=latest_status title="Latest"/>
    <Column id=total_duration_s title="Duration (s)" fmt=num0/>
</DataTable>

```sql tests
select
    generated_at,
    n_data_tests + n_unit_tests as tests,
    n_pass,
    n_warn,
    n_fail + n_error as failed
from psa.ops_dbt_test_trend
order by generated_at
```

<LineChart data={tests} x=generated_at y={['n_pass','n_warn','failed']} title="dbt test results per build"/>

<Details title="How this is computed">

`ops_freshness` is computed when dbt builds (right after each load), so "hours since ingestion" is
as of that build; the Airflow `dbt_build.check_freshness` task alerts when a table passes its warn
threshold. `ops_ingest_runs_daily` aggregates `ops.ingest_runs` (one row per window run, including
re-runs and failed attempts). `ops_dbt_test_trend` is filled from `run_results.json` after every
`dbt build`.

</Details>
