-- Grain: one row per (year, procurement_method_type, cpv_division). Q4: savings
-- = (expected - contracted) / expected, complete tenders only (cancelled/unsuccessful excluded).
select
    cast(t.tender_year_month / 100 as {{ dbt.type_int() }}) as year,
    t.procurement_method_type,
    t.cpv_division,
    t.is_competitive,
    count(*) as n_tenders,
    sum(t.expected_value_uah) as expected_value_uah,
    sum(t.contracted_value_uah) as contracted_value_uah,
    sum(t.savings_uah) as savings_uah,
    {{ dbt_utils.safe_divide('sum(t.savings_uah)', 'sum(t.expected_value_uah)') }} as savings_pct,
    cast(avg(t.savings_pct) as {{ type_double() }}) as avg_savings_pct
from {{ ref('fct_tenders') }} as t
where t.savings_uah is not null
group by cast(t.tender_year_month / 100 as {{ dbt.type_int() }}), t.procurement_method_type, t.cpv_division, t.is_competitive
