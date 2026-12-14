---
title: Prozorro Spend Analytics
---

**Question: how much does the Ukrainian public sector contract through Prozorro, how competitive is
it, and how current is this view?**

<Alert status="info">
A deterministic 2 % sample of tender versions (ADR-0009): counts and sums are for the sample,
not for all of Prozorro. Shares, averages and concentration are the meaningful numbers.
</Alert>

```sql kpi
with spend as (
    select sum(contracted_value_uah) as uah, sum(contracted_value_usd) as usd
    from psa.agg_buyer_spend_monthly
), nc as (
    select sum(n_tenders) as tenders, sum(n_noncompetitive) as noncompetitive
    from psa.agg_noncompetitive_share_month
), bids as (
    select sum(n_valid_bids) * 1.0 / nullif(sum(n_lots), 0) as avg_bids
    from psa.agg_competition_by_method_month
)
select
    spend.uah as contracted_uah,
    spend.usd as contracted_usd,
    nc.tenders,
    nc.noncompetitive * 1.0 / nc.tenders as noncompetitive_share,
    bids.avg_bids
from spend, nc, bids
```

```sql freshness
select
    max(max_data_ts) filter (where table_name = 'raw.prozorro_tenders') as newest_tender_version,
    max(measured_at) as measured_at
from psa.ops_freshness
```

<BigValue data={kpi} value=contracted_uah title="Contracted, UAH" fmt='#,##0.0,,"M"'/>
<BigValue data={kpi} value=contracted_usd title="Contracted, USD" fmt='#,##0.0,,"M"'/>
<BigValue data={kpi} value=tenders title="Tenders" fmt=num0/>
<BigValue data={kpi} value=noncompetitive_share title="Non-competitive" fmt=pct1/>
<BigValue data={kpi} value=avg_bids title="Valid bids per lot" fmt=num2/>

Newest tender version in the data: **<Value data={freshness} column=newest_tender_version fmt='yyyy-mm-dd hh:mm'/> UTC**
(measured <Value data={freshness} column=measured_at fmt='yyyy-mm-dd hh:mm'/> UTC).

```sql monthly
select
    -- a 'YYYY-MM' label keeps the axis categorical (a date axis draws daily ticks under month bars)
    substr(cast(cast(year_month as integer) as varchar), 1, 4) || '-'
        || substr(cast(cast(year_month as integer) as varchar), 5, 2) as month,
    sum(contracted_value_uah) as contracted_uah,
    sum(n_contracts) as contracts
from psa.agg_buyer_spend_monthly
group by 1
order by 1
```

<BarChart
    data={monthly}
    x=month
    y=contracted_uah
    yFmt='#,##0,,"M"'
    sort=false
    title="Contracted value by contract month, UAH"
/>

## Pages

- [Top buyers and suppliers](/top-buyers-suppliers): who spends and who wins
- [Competition](/competition): bids per lot and single-bid share
- [Non-competitive procedures](/non-competitive): share by count and value
- [Savings](/savings): expected vs contracted value
- [Concentration](/concentration): HHI of suppliers by CPV division
- [Regions](/regions): spend and competition by oblast
- [Dependence](/dependence): buyers relying on one supplier
- [Pipeline health](/pipeline-health): freshness, rows per day, test results
- [About](/about): sources, licence, privacy, method

<Details title="How this is computed">

Contracted value is the sum of `active` contracts in `marts.fct_contracts`, converted with the
NBU rate as of the contract date (`agg_buyer_spend_monthly`). Non-competitive share comes from
`agg_noncompetitive_share_month` and bids per lot from `agg_competition_by_method_month`.
Model code: `dbt/models/marts/` in the repository.

</Details>
