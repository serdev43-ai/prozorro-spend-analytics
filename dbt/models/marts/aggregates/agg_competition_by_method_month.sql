-- Grain: one row per (year_month, procurement_method_type, cpv_division, region_code).
-- Q2: valid bids per lot and single-bid share, for competitive procedures whose bids are published.
with lots as (
    select
        c.*,
        t.tender_year_month as year_month,
        t.cpv_division,
        t.region_code
    from {{ ref('int_tenders__competition') }} as c
    inner join {{ ref('fct_tenders') }} as t on c.tender_id = t.tender_id
    where c.is_competitive and c.has_published_bids
)

select
    year_month,
    procurement_method_type,
    cpv_division,
    region_code,
    count(*) as n_lots,
    count(distinct tender_id) as n_tenders,
    sum(n_valid_bids) as n_valid_bids,
    cast(avg(n_valid_bids) as {{ type_double() }}) as avg_valid_bids,
    sum(case when is_single_bid then 1 else 0 end) as n_single_bid_lots,
    cast(sum(case when is_single_bid then 1 else 0 end) as {{ type_double() }}) / count(*) as single_bid_share,
    sum(case when n_valid_bids = 1 then 1 else 0 end) as n_lots_1_bid,
    sum(case when n_valid_bids = 2 then 1 else 0 end) as n_lots_2_bids,
    sum(case when n_valid_bids between 3 and 4 then 1 else 0 end) as n_lots_3_4_bids,
    sum(case when n_valid_bids >= 5 then 1 else 0 end) as n_lots_5plus_bids
from lots
group by year_month, procurement_method_type, cpv_division, region_code
