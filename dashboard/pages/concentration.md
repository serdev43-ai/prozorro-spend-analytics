---
title: Concentration
---

**Question: in which product markets (CPV divisions) is public spending concentrated in few
suppliers?**

```sql hhi
select
    h.year,
    h.cpv_division,
    coalesce(d.division_name_en, h.cpv_division) as division,
    h.n_suppliers,
    h.contracted_value_uah,
    h.hhi,
    h.top_supplier_share_pct / 100.0 as top_supplier_share,
    h.is_highly_concentrated
from psa.agg_hhi_cpv_year as h
left join psa.cpv_divisions as d using (cpv_division)
order by h.contracted_value_uah desc
```

```sql flagged
select count(*) filter (where is_highly_concentrated) as highly_concentrated, count(*) as markets
from psa.agg_hhi_cpv_year
```

<BigValue data={flagged} value=highly_concentrated title="Divisions with HHI > 2 500"/>
<BigValue data={flagged} value=markets title="Division-years"/>

<Heatmap data={hhi} x=year y=division value=hhi valueFmt=num0 title="HHI by CPV division and year"/>

<DataTable data={hhi} rows=25 search=true>
    <Column id=division title="CPV division"/>
    <Column id=year/>
    <Column id=n_suppliers title="Suppliers"/>
    <Column id=contracted_value_uah title="Contracted (UAH M)" fmt='#,##0.0,,'/>
    <Column id=hhi fmt=num0 contentType=colorscale/>
    <Column id=top_supplier_share title="Top supplier" fmt=pct0/>
    <Column id=is_highly_concentrated title="> 2 500"/>
</DataTable>

```sql divisions
select distinct h.cpv_division, coalesce(d.division_name_en, h.cpv_division) as label
from psa.agg_hhi_cpv_year as h left join psa.cpv_divisions as d using (cpv_division)
order by 2
```

## Top suppliers in a division

<Dropdown data={divisions} name=division value=cpv_division label=label title="CPV division"/>

```sql top_in_division
select
    year,
    rank_in_division as rank,
    supplier_name,
    n_contracts,
    value_uah,
    share_pct / 100.0 as share
from psa.agg_supplier_cpv_year
where cpv_division = '${inputs.division.value}'
  and rank_in_division <= 10
order by year desc, rank_in_division
```

<DataTable data={top_in_division} emptySet=pass emptyMessage="No rows for this selection in the sample" rows=20>
    <Column id=year/>
    <Column id=rank/>
    <Column id=supplier_name title="Supplier"/>
    <Column id=n_contracts title="Contracts"/>
    <Column id=value_uah title="Value (UAH M)" fmt='#,##0.00,,'/>
    <Column id=share title="Share of division" fmt=pct1/>
</DataTable>

<Details title="How this is computed">

HHI = Σ (supplier share of the division's contracted UAH in %)², from 0 to 10 000
(`agg_hhi_cpv_year`). Above 2 500 is "highly concentrated" (US DoJ/FTC guideline). With a 2 %
sample a division often has only a few contracts, so a high HHI can reflect thin data: check
the supplier count.

</Details>
