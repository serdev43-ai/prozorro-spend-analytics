---
title: Non-competitive procedures
---

**Question: what share of procurement happens without competition, by count and by value, and
for which kinds of buyer?**

```sql monthly
select
    cast(strptime(cast(cast(year_month as integer) as varchar) || '01', '%Y%m%d') as date) as month,
    sum(n_noncompetitive) * 1.0 / sum(n_tenders) as share_by_count,
    sum(noncompetitive_value_uah) / nullif(sum(contracted_value_uah), 0) as share_by_value
from psa.agg_noncompetitive_share_month
group by 1
order by 1
```

```sql totals
select
    sum(n_noncompetitive) * 1.0 / sum(n_tenders) as share_by_count,
    sum(noncompetitive_value_uah) / nullif(sum(contracted_value_uah), 0) as share_by_value,
    sum(n_tenders) as tenders
from psa.agg_noncompetitive_share_month
```

<BigValue data={totals} value=share_by_count title="Share by count" fmt=pct1/>
<BigValue data={totals} value=share_by_value title="Share by contracted value" fmt=pct1/>
<BigValue data={totals} value=tenders title="Tenders" fmt=num0/>

<LineChart data={monthly} x=month y={['share_by_count','share_by_value']} yFmt=pct0
    title="Non-competitive share by tender month"/>

```sql by_kind
select
    coalesce(buyer_kind, 'unknown') as buyer_kind,
    sum(n_tenders) as tenders,
    sum(n_noncompetitive) * 1.0 / sum(n_tenders) as share_by_count,
    sum(noncompetitive_value_uah) / nullif(sum(contracted_value_uah), 0) as share_by_value
from psa.agg_noncompetitive_share_month
group by 1
order by tenders desc
```

<BarChart data={by_kind} x=buyer_kind y=share_by_count swapXY=true yFmt=pct0 sort=false
    title="Share by count, by buyer kind"/>

<DataTable data={by_kind}>
    <Column id=buyer_kind title="Buyer kind"/>
    <Column id=tenders fmt=num0/>
    <Column id=share_by_count fmt=pct1/>
    <Column id=share_by_value fmt=pct1/>
</DataTable>

<Details title="How this is computed">

Non-competitive = the procedure types marked
non-competitive in the `procurement_methods` seed: `reporting`, `negotiation` and `negotiation.quick`.
`reporting` is a report of a direct contract, so it dominates by count. Value shares use active
contracts in UAH. Several tenders in a month can share a buyer kind; kinds come from
`procuringEntity.kind`.

</Details>
