"""Print the real-data checks for docs/data_model.md as Markdown.

Row counts per model, primary-key uniqueness of every mart, and one answer per business question,
computed from the local dev warehouse. Paste the output into docs/data_model.md; never edit numbers
by hand.

    uv run python scripts/data_model_report.py [data/warehouse/psa.duckdb]
"""

from __future__ import annotations

import sys
from collections.abc import Sequence
from typing import Any

import duckdb

PKS = {
    "dim_buyer": ["buyer_sk"],
    "dim_supplier": ["supplier_sk"],
    "dim_date": ["date_key"],
    "dim_cpv": ["cpv_code"],
    "dim_procurement_method": ["procurement_method_type"],
    "dim_region": ["region_code"],
    "dim_currency": ["currency_code"],
    "fct_tenders": ["tender_id"],
    "fct_awards": ["tender_id", "award_id"],
    "fct_bids": ["tender_id", "bid_id"],
    "fct_contracts": ["tender_id", "contract_id"],
    "agg_buyer_spend_monthly": ["buyer_key", "year_month"],
    "agg_supplier_spend_monthly": ["supplier_key", "year_month"],
    "agg_competition_by_method_month": [
        "year_month",
        "procurement_method_type",
        "cpv_division",
        "region_code",
    ],
    "agg_noncompetitive_share_month": ["year_month", "buyer_kind"],
    "agg_savings_by_method_cpv": ["year", "procurement_method_type", "cpv_division"],
    "agg_hhi_cpv_year": ["year", "cpv_division"],
    "agg_region_month": ["year_month", "region_code"],
    "agg_buyer_supplier_dependence_year": ["year", "buyer_key"],
}

QUESTIONS: list[tuple[str, str]] = [
    (
        "Q1a. Top 5 buyers by contracted value (active contracts)",
        """
        select buyer_name, sum(n_contracts) as contracts,
               round(sum(contracted_value_uah) / 1e6, 2) as uah_m,
               round(sum(contracted_value_usd) / 1e3, 1) as usd_k
        from marts.agg_buyer_spend_monthly group by buyer_key, buyer_name
        order by sum(contracted_value_uah) desc limit 5
        """,
    ),
    (
        "Q1b. Top 5 suppliers by contracted value (individuals are pseudonymised)",
        """
        select supplier_name, is_individual, sum(n_contracts) as contracts,
               round(sum(contracted_value_uah) / 1e6, 2) as uah_m,
               round(sum(contracted_value_eur) / 1e3, 1) as eur_k
        from marts.agg_supplier_spend_monthly group by supplier_key, supplier_name, is_individual
        order by sum(contracted_value_uah) desc limit 5
        """,
    ),
    (
        "Q2. Competition by procurement method (lots with published bids)",
        """
        select procurement_method_type, sum(n_lots) as lots,
               round(sum(n_valid_bids) / sum(n_lots), 2) as avg_valid_bids,
               round(100.0 * sum(n_single_bid_lots) / sum(n_lots), 1) as single_bid_pct
        from marts.agg_competition_by_method_month
        group by 1 having sum(n_lots) >= 10 order by lots desc
        """,
    ),
    (
        "Q3. Share of non-competitive procedures by buyer kind",
        """
        select buyer_kind, sum(n_tenders) as tenders,
               round(100.0 * sum(n_noncompetitive) / sum(n_tenders), 1) as noncompetitive_count_pct,
               round(100.0 * sum(noncompetitive_value_uah)
                     / nullif(sum(contracted_value_uah), 0), 1) as noncompetitive_value_pct
        from marts.agg_noncompetitive_share_month group by 1 order by tenders desc
        """,
    ),
    (
        "Q4. Savings, competitive vs non-competitive (complete tenders)",
        """
        select is_competitive, sum(n_tenders) as tenders,
               round(sum(expected_value_uah) / 1e6, 2) as expected_uah_m,
               round(sum(savings_uah) / 1e6, 2) as savings_uah_m,
               round(100.0 * sum(savings_uah) / sum(expected_value_uah), 1) as savings_pct
        from marts.agg_savings_by_method_cpv group by 1 order by 1
        """,
    ),
    (
        "Q5. HHI: 5 CPV divisions with the largest contracted value",
        """
        select h.cpv_division, c.division_name_en, h.n_suppliers,
               round(h.contracted_value_uah / 1e6, 2) as uah_m, round(h.hhi, 0) as hhi,
               h.is_highly_concentrated
        from marts.agg_hhi_cpv_year as h
        left join marts.cpv_divisions as c using (cpv_division)
        order by h.contracted_value_uah desc limit 5
        """,
    ),
    (
        "Q6. Regions: 5 oblasts with the largest contracted value",
        """
        select r.region_code, r.region_name_en, sum(m.n_tenders) as tenders,
               round(sum(m.contracted_value_uah) / 1e6, 2) as uah_m,
               round(100.0 * sum(m.n_noncompetitive) / sum(m.n_tenders), 1) as noncompetitive_pct
        from marts.agg_region_month as m left join marts.dim_region as r using (region_code)
        group by 1, 2 order by sum(m.contracted_value_uah) desc nulls last limit 5
        """,
    ),
    (
        "Q7. Supplier dependence: buyers whose top supplier holds > 50 % of their contracted value",
        """
        select year, count(*) as buyers, sum(case when is_dependent then 1 else 0 end) as dependent,
               round(100.0 * avg(case when is_dependent then 1 else 0 end), 1) as dependent_pct,
               sum(case when is_dependent and n_suppliers > 1 then 1 else 0 end)
                   as dependent_with_2plus_suppliers
        from marts.agg_buyer_supplier_dependence_year group by 1 order by 1
        """,
    ),
]


def md_table(cols: Sequence[str], rows: Sequence[Sequence[Any]]) -> str:
    def fmt(v: Any) -> str:
        return "" if v is None else str(v).replace("|", "\\|")

    head = "| " + " | ".join(cols) + " |\n|" + "---|" * len(cols) + "\n"
    return head + "\n".join("| " + " | ".join(fmt(v) for v in r) + " |" for r in rows)


def main() -> None:
    path = sys.argv[1] if len(sys.argv) > 1 else "data/warehouse/psa.duckdb"
    con = duckdb.connect(path, read_only=True)
    out: list[str] = []

    rel = con.execute(
        "select table_schema, table_name, table_type from information_schema.tables "
        "where table_schema in ('raw', 'staging', 'intermediate', 'marts', 'snapshots') "
        "order by case table_schema when 'raw' then 1 when 'staging' then 2 "
        "when 'intermediate' then 3 when 'marts' then 4 else 5 end, table_name"
    ).fetchall()
    rows = []
    for schema, name, ttype in rel:
        n = con.execute(f"select count(*) from {schema}.{name}").fetchall()[0][0]
        rows.append((schema, name, "view" if ttype == "VIEW" else "table", n))
    out.append("### Row counts\n\n" + md_table(["schema", "model", "type", "rows"], rows))

    pk_rows = []
    for table, cols in PKS.items():
        key = ", ".join(cols)
        n, d, nulls = con.execute(
            f"select count(*), count(distinct ({key})), "
            f"count(*) filter (where {' or '.join(c + ' is null' for c in cols)}) "
            f"from marts.{table}"
        ).fetchall()[0]
        pk_rows.append((table, key, n, d, nulls, "ok" if n == d and nulls == 0 else "FAIL"))
    out.append(
        "### Primary keys\n\n"
        + md_table(["mart", "primary key", "rows", "distinct keys", "null keys", "result"], pk_rows)
    )

    for title, sql in QUESTIONS:
        cur = con.execute(sql)
        cols = [d[0] for d in cur.description]
        out.append(f"### {title}\n\n" + md_table(cols, cur.fetchall()))

    print("\n\n".join(out))


if __name__ == "__main__":
    main()
