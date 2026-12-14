-- Grain: one row per (year, cpv_division, supplier_key). Q5 drill-down: who holds the market
-- share behind agg_hhi_cpv_year (same filter and share definition). Individuals are pseudonymised.
with supplier_value as (
    select
        cast(signed_year_month / 100 as {{ dbt.type_int() }}) as year,
        cpv_division,
        supplier_key,
        count(*) as n_contracts,
        sum(value_uah) as value_uah
    from {{ ref('fct_contracts') }}
    where contract_status = 'active' and value_uah > 0 and supplier_key is not null
    group by cast(signed_year_month / 100 as {{ dbt.type_int() }}), cpv_division, supplier_key
)

select
    v.year,
    v.cpv_division,
    v.supplier_key,
    s.supplier_name,
    s.is_individual,
    v.n_contracts,
    v.value_uah,
    cast(
        100.0 * v.value_uah / sum(v.value_uah) over (partition by v.year, v.cpv_division)
        as {{ type_double() }}
    ) as share_pct,
    rank() over (partition by v.year, v.cpv_division order by v.value_uah desc) as rank_in_division
from supplier_value as v
left join {{ ref('dim_supplier') }} as s on v.supplier_key = s.supplier_key and s.is_current
