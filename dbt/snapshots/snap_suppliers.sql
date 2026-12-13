{% snapshot snap_suppliers %}
{{ config(
    enabled=target.type == 'duckdb',
    unique_key='supplier_key',
    strategy='check',
    check_cols=['attr_hash']
) }}
    select * from {{ ref('int_suppliers__current') }}
{% endsnapshot %}
