-- SCD2 invariant: exactly one is_current row per natural key in each dimension.
select
    'dim_buyer' as dim,
    buyer_key as natural_key,
    sum(case when is_current then 1 else 0 end) as n_current
from {{ ref('dim_buyer') }}
group by buyer_key
having sum(case when is_current then 1 else 0 end) != 1
union all
select
    'dim_supplier',
    supplier_key,
    sum(case when is_current then 1 else 0 end)
from {{ ref('dim_supplier') }}
group by supplier_key
having sum(case when is_current then 1 else 0 end) != 1
