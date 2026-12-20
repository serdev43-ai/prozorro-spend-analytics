---
title: Top buyers and suppliers
---

**Question: which buyers spend the most, and which suppliers receive the most, through Prozorro?**

```sql years
select distinct cast(year_month // 100 as integer) as year from psa.agg_buyer_spend_monthly order by 1 desc
```

```sql regions
select region_code, region_name_en || ' / ' || region_name_uk as label from psa.dim_region order by 2
```

<Dropdown data={years} name=year value=year title="Contract year">
    <DropdownOption value="%" valueLabel="All years"/>
</Dropdown>

<Dropdown data={regions} name=region value=region_code label=label title="Buyer region">
    <DropdownOption value="%" valueLabel="All regions"/>
</Dropdown>

<ButtonGroup name=currency title="Currency">
    <ButtonGroupItem valueLabel="UAH" value="uah" default/>
    <ButtonGroupItem valueLabel="USD" value="usd"/>
    <ButtonGroupItem valueLabel="EUR" value="eur"/>
</ButtonGroup>

```sql buyers
select
    buyer_name,
    -- Chart label: rank + first 40 characters. Full names (often 80+ characters) squeezed the bars
    -- out of the chart; the rank keeps two names with the same beginning apart.
    cast(row_number() over (order by sum(case '${inputs.currency}' when 'usd' then contracted_value_usd
        when 'eur' then contracted_value_eur else contracted_value_uah end) desc) as varchar)
        || '. ' || case when length(buyer_name) > 40 then left(buyer_name, 39) || '…' else buyer_name end
        as buyer_label,
    any_value(region_code) as region_code,
    sum(case '${inputs.currency}' when 'usd' then contracted_value_usd
        when 'eur' then contracted_value_eur else contracted_value_uah end) as contracted,
    sum(n_contracts) as contracts,
    sum(n_tenders) as tenders
from psa.agg_buyer_spend_monthly
where cast(cast(year_month // 100 as integer) as varchar) like '${inputs.year.value}'
  and coalesce(region_code, 'UNKNOWN') like '${inputs.region.value}'
group by buyer_key, buyer_name
order by contracted desc
limit 20
```

```sql suppliers
select
    supplier_name,
    is_individual,
    sum(case '${inputs.currency}' when 'usd' then contracted_value_usd
        when 'eur' then contracted_value_eur else contracted_value_uah end) as contracted,
    sum(n_contracts) as contracts,
    max(n_buyers) as max_buyers_in_a_month
from psa.agg_supplier_spend_monthly
where cast(cast(year_month // 100 as integer) as varchar) like '${inputs.year.value}'
group by supplier_key, supplier_name, is_individual
order by contracted desc
limit 20
```

## Top 20 buyers

<BarChart data={buyers} x=buyer_label y=contracted swapXY=true yFmt='#,##0.0,,"M"' sort=false
    title="Contracted value, millions ({inputs.currency})"/>

<DataTable data={buyers} rows=20>
    <Column id=buyer_name title="Buyer"/>
    <Column id=region_code title="Region"/>
    <Column id=contracted title="Contracted (thousands)" fmt='#,##0.0,'/>
    <Column id=contracts/>
    <Column id=tenders/>
</DataTable>

## Top 20 suppliers

<DataTable data={suppliers} rows=20>
    <Column id=supplier_name title="Supplier"/>
    <Column id=is_individual title="Individual (pseudonymised)"/>
    <Column id=contracted title="Contracted (thousands)" fmt='#,##0.0,'/>
    <Column id=contracts/>
    <Column id=max_buyers_in_a_month title="Buyers (max per month)"/>
</DataTable>

<Details title="How this is computed">

Sums of `active` contracts by signing month (`agg_buyer_spend_monthly`,
`agg_supplier_spend_monthly`), converted at the NBU rate on the contract date. The supplier filter
by region is not offered: the region belongs to the buyer. Individual entrepreneurs appear as
"Individual entrepreneur #hash" (salted SHA-256 of the tax number, docs/privacy.md).

</Details>
