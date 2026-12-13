{% snapshot snap_buyers %}
{{ config(
    enabled=target.type == 'duckdb',
    unique_key='buyer_key',
    strategy='check',
    check_cols=['attr_hash'],
    invalidate_hard_deletes=false
) }}
-- Real dbt snapshot (MERGE) on DuckDB targets only; BigQuery Sandbox forbids DML (ADR-003).
-- Used to prove that dim_buyer (SCD2 derived from history) matches snapshot semantics.
    select * from {{ ref('int_buyers__current') }}
{% endsnapshot %}
