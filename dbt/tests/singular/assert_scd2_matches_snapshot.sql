{{ config(enabled=target.type == 'duckdb' and var('snapshot_replay', false)) }}
-- The history-derived SCD2 dims (BigQuery-safe, no MERGE) must agree with real dbt snapshots
-- replayed day by day on DuckDB (scripts/build_fixture_bronze.py --replay-snapshots):
-- same number of versions per key and the same current attribute state.
with dim as (
    select 'buyer' as entity, buyer_key as natural_key, count(*) as n_versions,
           max(case when is_current then attr_hash end) as current_hash
    from {{ ref('dim_buyer') }}
    where buyer_sk != '-1'
    group by buyer_key
    union all
    select 'supplier', supplier_key, count(*), max(case when is_current then attr_hash end)
    from {{ ref('dim_supplier') }}
    where supplier_sk != '-1'
    group by supplier_key
),

snap as (
    select 'buyer' as entity, buyer_key as natural_key, count(*) as n_versions,
           max(case when dbt_valid_to is null then attr_hash end) as current_hash
    from {{ ref('snap_buyers') }}
    group by buyer_key
    union all
    select 'supplier', supplier_key, count(*), max(case when dbt_valid_to is null then attr_hash end)
    from {{ ref('snap_suppliers') }}
    group by supplier_key
)

select
    coalesce(d.entity, s.entity) as entity,
    coalesce(d.natural_key, s.natural_key) as natural_key,
    d.n_versions as dim_versions,
    s.n_versions as snapshot_versions,
    d.current_hash as dim_current_hash,
    s.current_hash as snapshot_current_hash
from dim as d
full outer join snap as s on d.entity = s.entity and d.natural_key = s.natural_key
where d.n_versions is distinct from s.n_versions
   or d.current_hash is distinct from s.current_hash
