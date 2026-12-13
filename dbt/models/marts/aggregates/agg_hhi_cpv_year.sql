-- Grain: one row per (year, cpv_division). Q5: Herfindahl-Hirschman Index of suppliers by
-- contracted UAH: HHI = sum(share_pct^2), 0..10 000; > var('hhi_high_threshold') = highly concentrated.
with supplier_value as (
    select
        cast(signed_year_month / 100 as {{ dbt.type_int() }}) as year,
        cpv_division,
        supplier_key,
        sum(value_uah) as value_uah
    from {{ ref('fct_contracts') }}
    where contract_status = 'active' and value_uah > 0 and supplier_key is not null
    group by cast(signed_year_month / 100 as {{ dbt.type_int() }}), cpv_division, supplier_key
),

shares as (
    select
        *,
        100.0 * value_uah / sum(value_uah) over (partition by year, cpv_division) as share_pct
    from supplier_value
)

select
    year,
    cpv_division,
    count(*) as n_suppliers,
    sum(value_uah) as contracted_value_uah,
    cast(sum(share_pct * share_pct) as {{ type_double() }}) as hhi,
    cast(max(share_pct) as {{ type_double() }}) as top_supplier_share_pct,
    sum(share_pct * share_pct) > {{ var('hhi_high_threshold') }} as is_highly_concentrated
from shares
group by year, cpv_division
