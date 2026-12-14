"""Recompute three dashboard numbers from the facts and compare them with the exported aggregates.

The dashboard reads only dashboard/data/*.parquet (aggregates). Each check below computes the same
number a second way, from marts.fct_* in the warehouse, so an error in an aggregate model or in
the export shows up as a mismatch. Prints a Markdown table for docs/dashboard.md.

    uv run python scripts/dashboard_spot_checks.py [--db data/warehouse/psa.duckdb]

Reads a temporary copy of the DuckDB file, so it works while Airflow holds the write lock.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "dashboard" / "data"

CHECKS = [
    (
        "Home: contracted value, UAH (active contracts)",
        f"""select sum(contracted_value_uah)
            from read_parquet('{DATA}/agg_buyer_spend_monthly.parquet')""",
        "select sum(value_uah) from w.marts.fct_contracts where contract_status = 'active'",
    ),
    (
        "Home: non-competitive share of tenders (excl. cancelled/unsuccessful)",
        f"""select sum(n_noncompetitive) * 1.0 / sum(n_tenders)
            from read_parquet('{DATA}/agg_noncompetitive_share_month.parquet')""",
        """select avg(case when is_competitive then 0.0 else 1.0 end) from w.marts.fct_tenders
           where status not in ('cancelled', 'unsuccessful')""",
    ),
    (
        "Concentration: HHI of the largest CPV division in the latest year",
        f"""select hhi from read_parquet('{DATA}/agg_hhi_cpv_year.parquet')
            order by year desc, contracted_value_uah desc limit 1""",
        f"""with top as (
                select year, cpv_division from read_parquet('{DATA}/agg_hhi_cpv_year.parquet')
                order by year desc, contracted_value_uah desc limit 1
            ), s as (
                select supplier_key, sum(value_uah) as v
                from w.marts.fct_contracts as c, top
                where contract_status = 'active' and value_uah > 0 and supplier_key is not null
                  and c.signed_year_month // 100 = top.year and c.cpv_division = top.cpv_division
                group by supplier_key
            )
            select sum(power(100.0 * v / (select sum(v) from s), 2)) from s""",
    ),
]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", type=Path, default=ROOT / "data" / "warehouse" / "psa.duckdb")
    a = ap.parse_args()
    meta = json.loads((DATA / "_export.json").read_text())
    with tempfile.TemporaryDirectory() as tmp:
        copy = Path(tmp) / "psa.duckdb"
        shutil.copy(a.db, copy)
        con = duckdb.connect()
        con.execute(f"attach '{copy}' as w (read_only)")
        print(
            f"Export {meta['exported_at']}: bronze {meta['bronze_modified_date_min']}"
            f" .. {meta['bronze_modified_date_max']}, {meta['raw_tender_versions']} versions\n"
        )
        print("| Check | Dashboard (aggregate) | Direct from facts | Match |")
        print("|---|---|---|---|")
        bad = 0
        for name, dash_sql, fact_sql in CHECKS:
            d = con.execute(dash_sql).fetchall()[0][0]
            f = con.execute(fact_sql).fetchall()[0][0]
            ok = (
                d is not None
                and f is not None
                and abs(float(d) - float(f)) <= 1e-6 * max(1.0, abs(float(f)))
            )
            bad += not ok
            print(f"| {name} | {float(d):,.4f} | {float(f):,.4f} | {'yes' if ok else 'NO'} |")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
