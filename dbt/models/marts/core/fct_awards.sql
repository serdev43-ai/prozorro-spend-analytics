-- Grain: one row per (tender_id, award_id). Supplier/buyer keys as of the award date.
with a as (
    select
        a.*,
        t.buyer_key,
        t.cpv_division,
        t.procurement_method_type,
        t.value_currency as tender_currency,
        s.supplier_key,
        coalesce(a.award_date, t.tender_ts) as event_ts
    from {{ ref('stg_prozorro__awards') }} as a
    inner join {{ ref('fct_tenders') }} as t on a.tender_id = t.tender_id
    left join (
        select
            tender_id,
            award_id,
            supplier_key
        from {{ ref('stg_prozorro__award_suppliers') }}
        where true
        qualify row_number() over (partition by tender_id, award_id order by supplier_key) = 1
    ) as s on a.tender_id = s.tender_id and a.award_id = s.award_id
)

select
    a.tender_id,
    a.award_id,
    a.lot_id,
    a.award_status,
    a.event_ts as award_ts,
    {{ date_key(ts_date('a.event_ts')) }} as date_key,
    coalesce(b.buyer_sk, '-1') as buyer_sk,
    coalesce(s.supplier_sk, '-1') as supplier_sk,
    a.supplier_key,
    a.cpv_division,
    a.procurement_method_type,
    coalesce(a.value_currency, a.tender_currency) as currency,
    a.value_amount,
    {{ money('a.value_amount * fx.rate_uah') }} as value_uah,
    {{ money(dbt_utils.safe_divide('a.value_amount * fx.rate_uah', 'usd.rate_uah')) }} as value_usd,
    {{ money(dbt_utils.safe_divide('a.value_amount * fx.rate_uah', 'eur.rate_uah')) }} as value_eur
from a
{{ scd2_join(ref('dim_buyer'), 'b', 'buyer_key', 'a.buyer_key', 'a.event_ts') }}
{{ scd2_join(ref('dim_supplier'), 's', 'supplier_key', 'a.supplier_key', 'a.event_ts') }}
left join {{ ref('int_fx__daily_asof') }} as fx
    on {{ ts_date('a.event_ts') }} = fx.date_day and coalesce(a.value_currency, a.tender_currency) = fx.currency_code
left join {{ ref('int_fx__daily_asof') }} as usd
    on {{ ts_date('a.event_ts') }} = usd.date_day and usd.currency_code = 'USD'
left join {{ ref('int_fx__daily_asof') }} as eur
    on {{ ts_date('a.event_ts') }} = eur.date_day and eur.currency_code = 'EUR'
