-- The drill-down must explain the headline: sum of squared supplier shares = HHI per division-year.
select
    h.year,
    h.cpv_division,
    h.hhi,
    sum(s.share_pct * s.share_pct) as hhi_from_shares
from {{ ref('agg_hhi_cpv_year') }} as h
inner join {{ ref('agg_supplier_cpv_year') }} as s
    on h.year = s.year and h.cpv_division = s.cpv_division
group by h.year, h.cpv_division, h.hhi
having abs(h.hhi - sum(s.share_pct * s.share_pct)) > 0.01
