-- Grain: one row per (tender_id, contract_id). Contract value in UAH, USD and EUR using the NBU
-- rate as of the contract date; fallbacks: date_signed (if ever present) > contract date > award date
-- > tender date. fx_date_source records which date was used.
with contracts as (
    select * from {{ ref('stg_prozorro__contracts') }}
),

awards as (
    select
        tender_id,
        award_id,
        award_date,
        lot_id
    from {{ ref('stg_prozorro__awards') }}
),

suppliers as (
    -- first supplier of the award (consortia are rare; documented trade-off)
    select
        tender_id,
        award_id,
        supplier_key
    from {{ ref('stg_prozorro__award_suppliers') }}
    where true
    qualify row_number() over (partition by tender_id, award_id order by supplier_key) = 1
),

tenders as (
    select
        tender_id,
        tender_date,
        value_currency as tender_currency
    from {{ ref('stg_prozorro__tenders') }}
),

dated as (
    select
        c.*,
        a.award_date,
        a.lot_id,
        s.supplier_key,
        coalesce(c.value_currency, t.tender_currency, 'UAH') as currency,
        coalesce(c.date_signed, c.contract_date, a.award_date, t.tender_date) as event_ts,
        case
            when c.date_signed is not null then 'date_signed'
            when c.contract_date is not null then 'contract_date'
            when a.award_date is not null then 'award_date'
            else 'tender_date'
        end as fx_date_source
    from contracts as c
    left join awards as a on c.tender_id = a.tender_id and c.award_id = a.award_id
    left join suppliers as s on c.tender_id = s.tender_id and c.award_id = s.award_id
    left join tenders as t on c.tender_id = t.tender_id
),

with_date as (
    select
        *,
        {{ ts_date('event_ts') }} as event_date
    from dated
)

select
    d.tender_id,
    d.contract_id,
    d.contract_public_id,
    d.award_id,
    d.lot_id,
    d.supplier_key,
    d.contract_status,
    d.event_ts,
    d.event_date,
    d.fx_date_source,
    d.currency,
    d.value_amount,
    d.value_amount_net,
    fx.rate_date_used as fx_rate_date_used,
    -- net of VAT: tender expected values are often net, contract amounts gross (ADR-0010)
    {{ money('d.value_amount_net * fx.rate_uah') }} as value_net_uah,
    {{ money('d.value_amount * fx.rate_uah') }} as value_uah,
    {{ money(dbt_utils.safe_divide('d.value_amount * fx.rate_uah', 'usd.rate_uah')) }} as value_usd,
    {{ money(dbt_utils.safe_divide('d.value_amount * fx.rate_uah', 'eur.rate_uah')) }} as value_eur
from with_date as d
left join {{ ref('int_fx__daily_asof') }} as fx
    on d.event_date = fx.date_day and d.currency = fx.currency_code
left join {{ ref('int_fx__daily_asof') }} as usd
    on d.event_date = usd.date_day and usd.currency_code = 'USD'
left join {{ ref('int_fx__daily_asof') }} as eur
    on d.event_date = eur.date_day and eur.currency_code = 'EUR'
