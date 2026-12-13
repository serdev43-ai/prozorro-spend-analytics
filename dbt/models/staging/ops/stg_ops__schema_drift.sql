-- Grain: one row per (run_id, json_path, change_type).
select * from {{ source('raw', 'schema_drift_log') }}
