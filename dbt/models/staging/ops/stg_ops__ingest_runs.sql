-- Grain: one row per ingestion run (run_id, source, window_start).
select * from {{ source('ops', 'ingest_runs') }}
