-- Grain: one row per (year, buyer_key). Q7: buyers whose top-1 supplier holds more than
-- var('dependence_share_threshold') of their contracted value in a year.
with pairs as (
    select
        cast(signed_year_month / 100 as {{ dbt.type_int() }}) as year,
        buyer_key,
        supplier_key,
        sum(value_uah) as value_uah
    from {{ ref('fct_contracts') }}
    where contract_status = 'active' and value_uah > 0 and supplier_key is not null
    group by cast(signed_year_month / 100 as {{ dbt.type_int() }}), buyer_key, supplier_key
),

ranked as (
    select
        *,
        sum(value_uah) over (partition by year, buyer_key) as buyer_total_uah,
        count(*) over (partition by year, buyer_key) as n_suppliers,
        row_number() over (partition by year, buyer_key order by value_uah desc, supplier_key asc) as rnk
    from pairs
)

select
    r.year,
    r.buyer_key,
    b.buyer_name,
    r.n_suppliers,
    r.buyer_total_uah,
    r.supplier_key as top_supplier_key,
    s.supplier_name as top_supplier_name,
    r.value_uah as top_supplier_value_uah,
    cast(r.value_uah / r.buyer_total_uah as {{ type_double() }}) as top_supplier_share,
    r.value_uah / r.buyer_total_uah > {{ var('dependence_share_threshold') }} as is_dependent
from ranked as r
left join {{ ref('dim_buyer') }} as b on r.buyer_key = b.buyer_key and b.is_current
left join {{ ref('dim_supplier') }} as s on r.supplier_key = s.supplier_key and s.is_current
where r.rnk = 1
