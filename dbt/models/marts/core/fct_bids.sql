-- Grain: one row per (tender_id, bid_id). Bidders are pseudonymised (tenderer_key).
with lots as (
    select
        tender_id,
        bid_id,
        count(*) as n_lots_bid
    from {{ ref('stg_prozorro__bid_lots') }}
    where lot_key != '__tender__'
    group by tender_id, bid_id
),

tenderers as (
    select
        tender_id,
        bid_id,
        count(*) as n_tenderers,
        min(tenderer_key) as first_tenderer_key
    from {{ ref('stg_prozorro__bid_tenderers') }}
    group by tender_id, bid_id
)

select
    b.tender_id,
    b.bid_id,
    b.bid_status,
    b.bid_date,
    {{ date_key(ts_date('b.bid_date')) }} as date_key,
    t.procurement_method_type,
    t.cpv_division,
    coalesce(l.n_lots_bid, 0) as n_lots_bid,
    coalesce(tr.n_tenderers, 0) as n_tenderers,
    tr.first_tenderer_key as tenderer_key,
    b.value_amount,
    {{ money('b.value_amount * fx.rate_uah') }} as value_uah
from {{ ref('stg_prozorro__bids') }} as b
inner join {{ ref('fct_tenders') }} as t on b.tender_id = t.tender_id
left join lots as l on b.tender_id = l.tender_id and b.bid_id = l.bid_id
left join tenderers as tr on b.tender_id = tr.tender_id and b.bid_id = tr.bid_id
left join {{ ref('int_fx__daily_asof') }} as fx
    on {{ ts_date('b.bid_date') }} = fx.date_day and coalesce(b.value_currency, t.value_currency) = fx.currency_code
