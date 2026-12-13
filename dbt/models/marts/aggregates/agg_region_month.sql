-- Grain: one row per (year_month, region_code). Q6: spend and competition per oblast.
select
    t.tender_year_month as year_month,
    t.region_code,
    count(*) as n_tenders,
    sum(t.contracted_value_uah) as contracted_value_uah,
    sum(t.contracted_value_usd) as contracted_value_usd,
    sum(case when not t.is_competitive then 1 else 0 end) as n_noncompetitive,
    cast(avg(case when t.is_competitive and t.has_published_bids then t.n_valid_bids end) as {{ type_double() }}) as avg_valid_bids,
    {{ dbt_utils.safe_divide(
        'sum(case when t.is_competitive and t.has_published_bids and t.is_single_bid then 1 else 0 end)',
        'sum(case when t.is_competitive and t.has_published_bids then 1 else 0 end)'
    ) }} as single_bid_share
from {{ ref('fct_tenders') }} as t
where t.status not in ('cancelled', 'unsuccessful')
group by t.tender_year_month, t.region_code
