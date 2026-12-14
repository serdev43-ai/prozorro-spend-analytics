---
title: Dependence
---

**Question: which buyers get most of their contracted value from a single supplier?**

```sql years
select distinct year from psa.agg_buyer_supplier_dependence_year order by 1 desc
```

<Dropdown data={years} name=year value=year title="Year"/>

```sql summary
select
    count(*) filter (where is_dependent) as dependent_buyers,
    count(*) as buyers,
    count(*) filter (where is_dependent) * 1.0 / count(*) as dependent_share
from psa.agg_buyer_supplier_dependence_year
where year = ${inputs.year.value}
```

<BigValue data={summary} value=dependent_buyers title="Buyers with top-1 supplier > 50 %"/>
<BigValue data={summary} value=dependent_share title="Share of buyers" fmt=pct0/>

```sql dependent
select
    buyer_name,
    n_suppliers,
    buyer_total_uah,
    top_supplier_name,
    top_supplier_share
from psa.agg_buyer_supplier_dependence_year
where year = ${inputs.year.value} and is_dependent and n_suppliers >= 2
order by buyer_total_uah desc
limit 50
```

## Buyers with at least 2 suppliers and a top-1 share above 50 %

<DataTable data={dependent} emptySet=pass emptyMessage="No rows for this selection in the sample" rows=25 search=true>
    <Column id=buyer_name title="Buyer"/>
    <Column id=n_suppliers title="Suppliers"/>
    <Column id=buyer_total_uah title="Contracted (UAH M)" fmt='#,##0.00,,'/>
    <Column id=top_supplier_name title="Top supplier"/>
    <Column id=top_supplier_share title="Top share" fmt=pct0/>
</DataTable>

<Details title="How this is computed">

`agg_buyer_supplier_dependence_year`: for each buyer and year, the share of contracted UAH that
goes to its largest supplier. Buyers with a single supplier are trivially 100 % and are hidden
from the table (they still count in the summary). With a 2 % sample, most buyers have few
contracts, so dependence is overstated for small buyers.

</Details>
