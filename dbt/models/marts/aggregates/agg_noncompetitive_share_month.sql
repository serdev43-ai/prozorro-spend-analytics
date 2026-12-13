-- Grain: one row per (year_month, buyer_kind). Q3: share of non-competitive procedures by count and value.
select
    t.tender_year_month as year_month,
    coalesce(t.buyer_kind, 'unknown') as buyer_kind,
    count(*) as n_tenders,
    sum(case when not t.is_competitive then 1 else 0 end) as n_noncompetitive,
    sum(t.contracted_value_uah) as contracted_value_uah,
    sum(case when not t.is_competitive then t.contracted_value_uah end) as noncompetitive_value_uah,
    cast(sum(case when not t.is_competitive then 1 else 0 end) as {{ type_double() }}) / count(*) as noncompetitive_share_count,
    {{ dbt_utils.safe_divide(
        'sum(case when not t.is_competitive then t.contracted_value_uah end)',
        'sum(t.contracted_value_uah)'
    ) }} as noncompetitive_share_value
from {{ ref('fct_tenders') }} as t
where t.status not in ('cancelled', 'unsuccessful')
group by t.tender_year_month, coalesce(t.buyer_kind, 'unknown')
