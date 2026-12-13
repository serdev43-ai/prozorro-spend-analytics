-- Grain: one row per (buyer_key, year_month). Q1: top buyers by contracted value.
select
    c.buyer_key,
    b.buyer_name,
    b.region_code,
    c.signed_year_month as year_month,
    count(*) as n_contracts,
    count(distinct c.tender_id) as n_tenders,
    sum(c.value_uah) as contracted_value_uah,
    sum(c.value_usd) as contracted_value_usd,
    sum(c.value_eur) as contracted_value_eur
from {{ ref('fct_contracts') }} as c
left join {{ ref('dim_buyer') }} as b on c.buyer_key = b.buyer_key and b.is_current
where c.contract_status = 'active'
group by c.buyer_key, b.buyer_name, b.region_code, c.signed_year_month
