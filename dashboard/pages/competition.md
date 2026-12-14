---
title: Competition
---

**Question: how many valid bids do competitive procedures attract, and how often is there only one?**

```sql methods
select distinct procurement_method_type from psa.agg_competition_by_method_month order by 1
```

<Dropdown data={methods} name=method value=procurement_method_type title="Procedure">
    <DropdownOption value="%" valueLabel="All competitive procedures"/>
</Dropdown>

```sql totals
select
    sum(n_valid_bids) * 1.0 / nullif(sum(n_lots), 0) as avg_bids,
    sum(n_single_bid_lots) * 1.0 / nullif(sum(n_lots), 0) as single_bid_share,
    sum(n_lots) as lots
from psa.agg_competition_by_method_month
where procurement_method_type like '${inputs.method.value}'
```

<BigValue data={totals} value=avg_bids title="Valid bids per lot" fmt=num2/>
<BigValue data={totals} value=single_bid_share title="Single-bid lots" fmt=pct1/>
<BigValue data={totals} value=lots title="Lots" fmt=num0/>

```sql distribution
select '1 bid' as bids, 1 as ord, sum(n_lots_1_bid) as lots from psa.agg_competition_by_method_month where procurement_method_type like '${inputs.method.value}'
union all
select '2 bids', 2, sum(n_lots_2_bids) from psa.agg_competition_by_method_month where procurement_method_type like '${inputs.method.value}'
union all
select '3-4 bids', 3, sum(n_lots_3_4_bids) from psa.agg_competition_by_method_month where procurement_method_type like '${inputs.method.value}'
union all
select '5+ bids', 4, sum(n_lots_5plus_bids) from psa.agg_competition_by_method_month where procurement_method_type like '${inputs.method.value}'
order by ord
```

<BarChart data={distribution} x=bids y=lots sort=false title="Lots by number of valid bids"/>

```sql by_method
select
    c.procurement_method_type,
    any_value(m.description_en) as procedure,
    sum(c.n_lots) as lots,
    sum(c.n_valid_bids) * 1.0 / nullif(sum(c.n_lots), 0) as avg_bids,
    sum(c.n_single_bid_lots) * 1.0 / nullif(sum(c.n_lots), 0) as single_bid_share
from psa.agg_competition_by_method_month as c
left join psa.dim_procurement_method as m using (procurement_method_type)
group by 1
order by lots desc
```

## By procedure

<DataTable data={by_method}>
    <Column id=procurement_method_type title="Method"/>
    <Column id=procedure/>
    <Column id=lots fmt=num0/>
    <Column id=avg_bids fmt=num2 title="Bids per lot"/>
    <Column id=single_bid_share fmt=pct1 title="Single-bid share"/>
</DataTable>

```sql by_cpv
select
    coalesce(d.division_name_en, c.cpv_division) as cpv_division,
    sum(c.n_lots) as lots,
    sum(c.n_single_bid_lots) * 1.0 / nullif(sum(c.n_lots), 0) as single_bid_share
from psa.agg_competition_by_method_month as c
left join psa.cpv_divisions as d using (cpv_division)
where c.procurement_method_type like '${inputs.method.value}'
group by 1
having sum(c.n_lots) >= 5
order by single_bid_share desc
```

## Single-bid share by CPV division (divisions with 5+ lots)

<BarChart data={by_cpv} emptySet=pass emptyMessage="No rows for this selection in the sample" x=cpv_division y=single_bid_share swapXY=true yFmt=pct0 sort=false/>

<Details title="How this is computed">

Competitive procedures whose bids are published (`agg_competition_by_method_month`): one row per
lot, valid bids are bids with status `active`. Tenders still in the tendering stage have no
published bids yet and are excluded.

</Details>
