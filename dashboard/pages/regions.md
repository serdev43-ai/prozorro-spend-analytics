---
title: Regions
---

**Question: how do spending and competition differ between Ukraine's oblasts?**

```sql regions
select
    r.region_code,
    coalesce(d.region_name_en, 'Unknown') || ' / ' || coalesce(d.region_name_uk, '—') as region,
    sum(r.n_tenders) as tenders,
    sum(r.contracted_value_uah) as contracted_uah,
    sum(r.n_noncompetitive) * 1.0 / sum(r.n_tenders) as noncompetitive_share,
    avg(r.single_bid_share) as single_bid_share_monthly_avg
from psa.agg_region_month as r
left join psa.dim_region as d using (region_code)
group by r.region_code, d.region_name_en, d.region_name_uk
order by contracted_uah desc
```

<BarChart data={regions} x=region y=contracted_uah swapXY=true yFmt='#,##0,,"M"' sort=false
    title="Contracted value by buyer region, UAH"/>

<BarChart data={regions} x=region y=noncompetitive_share swapXY=true yFmt=pct0
    title="Non-competitive share of tenders"/>

<DataTable data={regions} rows=30>
    <Column id=region/>
    <Column id=tenders fmt=num0/>
    <Column id=contracted_uah title="Contracted (UAH M)" fmt='#,##0.0,,'/>
    <Column id=noncompetitive_share title="Non-competitive" fmt=pct1/>
    <Column id=single_bid_share_monthly_avg title="Single-bid share (mean of months)" fmt=pct1/>
</DataTable>

```sql trend
select
    cast(strptime(cast(cast(r.year_month as integer) as varchar) || '01', '%Y%m%d') as date) as month,
    coalesce(d.region_name_en, 'Unknown') as region,
    sum(r.contracted_value_uah) as contracted_uah
from psa.agg_region_month as r
left join psa.dim_region as d using (region_code)
where r.region_code in (
    select region_code from psa.agg_region_month
    group by 1 order by sum(contracted_value_uah) desc limit 5
)
group by 1, 2
order by 1
```

<LineChart data={trend} x=month y=contracted_uah series=region yFmt='#,##0,,"M"'
    title="Top 5 regions by month, UAH"/>

<Details title="How this is computed">

The region is the buyer's (`procuringEntity.address.region`), normalised to ISO 3166-2:UA codes
with the `region_aliases` seed. "Unknown" means the source left the region empty. A ranked bar
chart is used instead of a map: the legacy Evidence map components expect custom GeoJSON, and a
ranking reads better for 24 oblasts, Crimea and two cities with special status.

</Details>
