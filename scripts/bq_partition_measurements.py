"""ADR-0005 measurements: bytes processed with and without partitioning and clustering.

Builds two copies of each fact table in a throwaway dataset (default `adr0005_measure`, deleted at
the end) with CTAS, which the Sandbox allows:

* `<fact>_part`  — same integer-range partitioning, no clustering;
* `<fact>_plain` — neither partitioned nor clustered.

Then runs three dashboard-shaped queries against the prod table and both copies, each as a dry run
(the estimate BigQuery prices before running) and for real with the cache off (bytes actually
processed and billed). Prints JSON lines for docs/adr/0005 and docs/cost.md.

Usage: uv run python scripts/bq_partition_measurements.py [--project P] [--month 202612] [--keep]
"""

from __future__ import annotations

import argparse
import json
import os
from typing import Any

from google.cloud import bigquery

# Each query: (name, fact table, partition column, SQL with {t} for the table and {m} for the month)
QUERIES: tuple[tuple[str, str, str, str], ...] = (
    (
        "q1_contracted_value_one_month",
        "fct_contracts",
        "signed_year_month",
        "select signed_year_month, sum(value_uah) as v from {t} "
        "where contract_status = 'active' and signed_year_month = {m} group by 1",
    ),
    (
        "q2_noncompetitive_share_one_month",
        "fct_tenders",
        "tender_year_month",
        "select avg(case when is_competitive then 0.0 else 1.0 end) as share from {t} "
        "where tender_year_month = {m} and status not in ('cancelled', 'unsuccessful')",
    ),
    (
        "q3_one_method_one_month",
        "fct_tenders",
        "tender_year_month",
        "select cpv_division, count(*) as n, avg(n_valid_bids) as bids from {t} "
        "where tender_year_month = {m} and procurement_method_type = 'aboveThreshold' group by 1",
    ),
    (
        "q4_full_scan_no_filter",
        "fct_tenders",
        "tender_year_month",
        "select procurement_method_type, count(*) as n, sum(expected_value_uah) as v from {t} "
        "group by 1",
    ),
)


def emit(**kv: Any) -> None:
    print(json.dumps(kv, default=str), flush=True)


def measure(client: bigquery.Client, sql: str) -> dict[str, Any]:
    dry = client.query(sql, job_config=bigquery.QueryJobConfig(dry_run=True, use_query_cache=False))
    job = client.query(sql, job_config=bigquery.QueryJobConfig(use_query_cache=False))
    job.result()
    return {
        "dry_run_bytes": dry.total_bytes_processed,
        "processed_bytes": job.total_bytes_processed,
        "billed_bytes": job.total_bytes_billed,
        "job_id": job.job_id,
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--project", default=os.environ.get("GCP_PROJECT_ID"))
    ap.add_argument("--location", default=os.environ.get("BQ_LOCATION", "EU"))
    ap.add_argument("--marts", default="marts")
    ap.add_argument("--dataset", default="adr0005_measure")
    ap.add_argument("--month", type=int, default=202612)
    ap.add_argument("--keep", action="store_true")
    a = ap.parse_args()
    if not a.project:
        raise SystemExit("set GCP_PROJECT_ID or pass --project")

    client = bigquery.Client(project=a.project, location=a.location)
    marts, scratch = f"{a.project}.{a.marts}", f"{a.project}.{a.dataset}"
    client.create_dataset(bigquery.Dataset(scratch), exists_ok=True)
    try:
        for fact, part_col in {(q[1], q[2]) for q in QUERIES}:
            src = client.get_table(f"{marts}.{fact}")
            emit(
                table=fact,
                rows=src.num_rows,
                bytes=src.num_bytes,
                range_partition=src.range_partitioning.field if src.range_partitioning else None,
                clustering=src.clustering_fields,
            )
            client.query(
                f"create or replace table `{scratch}.{fact}_part` "
                f"partition by range_bucket({part_col}, generate_array(201501, 203001, 1)) "
                f"as select * from `{marts}.{fact}`"
            ).result()
            client.query(
                f"create or replace table `{scratch}.{fact}_plain` "
                f"as select * from `{marts}.{fact}`"
            ).result()
            parts = list(
                client.query(
                    "select count(*) n, sum(total_rows) r "
                    f"from `{a.marts}.INFORMATION_SCHEMA.PARTITIONS` where table_name = '{fact}' "
                    "and partition_id not in ('__NULL__', '__UNPARTITIONED__')"
                ).result()
            )[0]
            emit(table=fact, non_empty_partitions=parts.n, rows_in_partitions=parts.r)

        for name, fact, _, sql in QUERIES:
            for variant, table in (
                ("partitioned+clustered (prod)", f"{marts}.{fact}"),
                ("partitioned only", f"{scratch}.{fact}_part"),
                ("plain", f"{scratch}.{fact}_plain"),
            ):
                emit(
                    query=name,
                    variant=variant,
                    **measure(client, sql.format(t=f"`{table}`", m=a.month)),
                )
    finally:
        if not a.keep:
            client.delete_dataset(scratch, delete_contents=True, not_found_ok=True)
            emit(cleanup=scratch)


if __name__ == "__main__":
    main()
