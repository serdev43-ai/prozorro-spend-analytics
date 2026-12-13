-- Grain: one row per (supplier_key, year_month). Q1: top suppliers. Individuals are pseudonymised.
select
    c.supplier_key,
    s.supplier_name,
    s.is_individual,
    c.signed_year_month as year_month,
    count(*) as n_contracts,
    count(distinct c.buyer_key) as n_buyers,
    sum(c.value_uah) as contracted_value_uah,
    sum(c.value_usd) as contracted_value_usd,
    sum(c.value_eur) as contracted_value_eur
from {{ ref('fct_contracts') }} as c
left join {{ ref('dim_supplier') }} as s on c.supplier_key = s.supplier_key and s.is_current
where c.contract_status = 'active' and c.supplier_key is not null
group by c.supplier_key, s.supplier_name, s.is_individual, c.signed_year_month
