-- Grain: one row per (tender_id, lot_key); lot_key = lot id or '__tender__' for tenders without lots.
-- Valid bids = status 'active' (the only status seen after the auction, docs/sources.md) or 'valid'.
with tenders as (
    select
        t.tender_id,
        t.procurement_method_type,
        t.status,
        m.is_competitive
    from {{ ref('stg_prozorro__tenders') }} as t
    left join {{ ref('procurement_methods') }} as m
        on t.procurement_method_type = m.procurement_method_type
),

lots as (
    select
        tender_id,
        lot_id as lot_key
    from {{ ref('stg_prozorro__lots') }}
    union all
    select
        t.tender_id,
        '__tender__' as lot_key
    from tenders as t
    where not exists (select 1 from {{ ref('stg_prozorro__lots') }} as l where l.tender_id = t.tender_id)
),

bid_counts as (
    select
        tender_id,
        lot_key,
        count(distinct case when bid_status in ('active', 'valid') then bid_id end) as n_valid_bids,
        count(distinct bid_id) as n_bids
    from {{ ref('stg_prozorro__bid_lots') }}
    group by tender_id, lot_key
)

select
    l.tender_id,
    l.lot_key,
    t.procurement_method_type,
    t.status as tender_status,
    coalesce(t.is_competitive, true) as is_competitive,
    coalesce(b.n_valid_bids, 0) as n_valid_bids,
    coalesce(b.n_bids, 0) as n_bids,
    b.n_bids is not null as has_published_bids,
    coalesce(b.n_valid_bids, 0) = 1 as is_single_bid
from lots as l
inner join tenders as t on l.tender_id = t.tender_id
left join bid_counts as b on l.tender_id = b.tender_id and l.lot_key = b.lot_key
