{{ config(
    partition_by={'field': 'signed_year_month', 'data_type': 'int64',
                  'range': {'start': 201501, 'end': 203001, 'interval': 1}} if target.type == 'bigquery' else none,
    cluster_by=['cpv_division', 'supplier_sk', 'buyer_sk'] if target.type == 'bigquery' else none
) }}
-- Grain: one row per (tender_id, contract_id). Contracted value = status 'active'.
-- signed_year_month (yyyymm) is the integer-range partition column on BigQuery (ADR-005).
with c as (
    select
        c.*,
        t.buyer_key,
        t.cpv_division,
        t.procurement_method_type,
        t.is_competitive,
        t.region_code
    from {{ ref('int_contracts__fx') }} as c
    inner join {{ ref('fct_tenders') }} as t on c.tender_id = t.tender_id
)

select
    c.tender_id,
    c.contract_id,
    c.contract_public_id,
    c.award_id,
    c.lot_id,
    c.contract_status,
    c.event_ts as contract_ts,
    c.event_date as contract_date,
    {{ date_key('c.event_date') }} as date_key,
    {{ year_month('c.event_date') }} as signed_year_month,
    coalesce(b.buyer_sk, '-1') as buyer_sk,
    coalesce(s.supplier_sk, '-1') as supplier_sk,
    c.buyer_key,
    c.supplier_key,
    c.cpv_division,
    c.procurement_method_type,
    c.is_competitive,
    c.region_code,
    c.currency,
    c.value_amount,
    c.value_uah,
    c.value_usd,
    c.value_eur,
    c.fx_rate_date_used,
    c.fx_date_source
from c
{{ scd2_join(ref('dim_buyer'), 'b', 'buyer_key', 'c.buyer_key', 'c.event_ts') }}
{{ scd2_join(ref('dim_supplier'), 's', 'supplier_key', 'c.supplier_key', 'c.event_ts') }}
