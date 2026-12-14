---
title: Savings
---

**Question: how much below the expected value are contracts signed, and does competition make a
difference?**

<Alert status="warning">
"Savings" compares the buyer's expected value with the contracted value. Expected values are set
by buyers, sometimes with a margin, so this measures pricing against the buyer's own estimate,
not market efficiency. Both sides are compared on the same VAT basis (ADR-0010).
</Alert>

```sql by_competition
select
    case when is_competitive then 'Competitive' else 'Non-competitive' end as procedures,
    sum(n_tenders) as tenders,
    sum(expected_value_uah) as expected_uah,
    sum(contracted_value_uah) as contracted_uah,
    sum(savings_uah) / nullif(sum(expected_value_uah), 0) as savings_pct
from psa.agg_savings_by_method_cpv
group by 1
order by 1
```

<BarChart data={by_competition} x=procedures y=savings_pct yFmt=pct1 title="Savings, % of expected value"/>

<DataTable data={by_competition}>
    <Column id=procedures/>
    <Column id=tenders fmt=num0/>
    <Column id=expected_uah title="Expected (UAH M)" fmt='#,##0.0,,'/>
    <Column id=contracted_uah title="Contracted (UAH M)" fmt='#,##0.0,,'/>
    <Column id=savings_pct title="Savings" fmt=pct1/>
</DataTable>

```sql by_method
select
    s.procurement_method_type,
    any_value(m.description_en) as procedure,
    sum(s.n_tenders) as tenders,
    sum(s.savings_uah) / nullif(sum(s.expected_value_uah), 0) as savings_pct,
    sum(s.avg_savings_pct * s.n_tenders) / sum(s.n_tenders) as avg_tender_savings_pct
from psa.agg_savings_by_method_cpv as s
left join psa.dim_procurement_method as m using (procurement_method_type)
group by 1
order by tenders desc
```

## By procedure

<DataTable data={by_method}>
    <Column id=procurement_method_type title="Method"/>
    <Column id=procedure/>
    <Column id=tenders fmt=num0/>
    <Column id=savings_pct title="Savings (value-weighted)" fmt=pct1/>
    <Column id=avg_tender_savings_pct title="Savings (mean per tender)" fmt=pct1/>
</DataTable>

```sql by_cpv
select
    coalesce(d.division_name_en, s.cpv_division) as cpv_division,
    sum(s.n_tenders) as tenders,
    sum(s.savings_uah) / nullif(sum(s.expected_value_uah), 0) as savings_pct
from psa.agg_savings_by_method_cpv as s
left join psa.cpv_divisions as d using (cpv_division)
where s.is_competitive
group by 1
having sum(s.n_tenders) >= 5
order by savings_pct desc
```

## Competitive procedures by CPV division (5+ tenders)

<BarChart data={by_cpv} emptySet=pass emptyMessage="No rows for this selection in the sample" x=cpv_division y=savings_pct swapXY=true yFmt=pct0 sort=false/>

<Details title="How this is computed">

`agg_savings_by_method_cpv`: complete tenders with an expected value above zero and an active
contract. Savings = (expected − contracted) / expected, summed in UAH (value-weighted), plus the
mean of per-tender percentages. Cancelled and unsuccessful tenders are excluded. When the tender
excludes VAT, the contract's net amount is used (ADR-0010).

</Details>
