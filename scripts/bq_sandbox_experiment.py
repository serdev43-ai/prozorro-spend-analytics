"""ADR-0003 experiment: what the BigQuery Sandbox really allows.

Runs in a throwaway dataset (default `adr0003_experiment`) that is deleted at the end, and prints
every result as JSON lines so the output can be pasted into the ADR as evidence:

1. Load jobs into an integer-range table through the `table$<n>` decorator with WRITE_TRUNCATE,
   twice, then INFORMATION_SCHEMA.PARTITIONS (does the second load replace only that partition?).
2. A row dated a year ago into a DAY-partitioned table (does the 60-day expiration drop it?).
3. CTAS (`create or replace table ... as select`).
4. MERGE (expected to fail with billingNotEnabled).
5. Removing a table's expiration (`expires = None`).

Usage: uv run python scripts/bq_sandbox_experiment.py [--project P] [--dataset D] [--keep]
"""

from __future__ import annotations

import argparse
import io
import json
import os
from datetime import UTC, date, datetime, timedelta
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq
from google.api_core import exceptions as gexc
from google.cloud import bigquery


def emit(step: str, **kv: Any) -> None:
    print(json.dumps({"step": step, **kv}, default=str, ensure_ascii=False), flush=True)


def parquet(tbl: pa.Table) -> io.BytesIO:
    buf = io.BytesIO()
    pq.write_table(tbl, buf)
    buf.seek(0)
    return buf


def run_query(client: bigquery.Client, sql: str) -> list[dict[str, Any]]:
    return [dict(r) for r in client.query(sql).result()]


def load(
    client: bigquery.Client, tbl: pa.Table, dest: str, cfg: bigquery.LoadJobConfig
) -> bigquery.LoadJob:
    job = client.load_table_from_file(parquet(tbl), dest, job_config=cfg)
    job.result()
    return job


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--project", default=os.environ.get("GCP_PROJECT_ID"))
    ap.add_argument("--dataset", default="adr0003_experiment")
    ap.add_argument("--location", default=os.environ.get("BQ_LOCATION", "EU"))
    ap.add_argument("--keep", action="store_true", help="do not delete the dataset at the end")
    a = ap.parse_args()
    if not a.project:
        raise SystemExit("set GCP_PROJECT_ID or pass --project")

    client = bigquery.Client(project=a.project, location=a.location)
    ds_id = f"{a.project}.{a.dataset}"
    emit("start", project=a.project, dataset=ds_id, at=datetime.now(UTC))

    ds = client.create_dataset(bigquery.Dataset(ds_id), exists_ok=True)
    ds = client.get_dataset(ds_id)
    emit(
        "dataset_defaults",
        default_table_expiration_ms=ds.default_table_expiration_ms,
        default_partition_expiration_ms=ds.default_partition_expiration_ms,
    )
    try:
        # 1. Decorator loads into an integer-range table.
        schema = [
            bigquery.SchemaField("day_num", "INT64", mode="REQUIRED"),
            bigquery.SchemaField("id", "STRING"),
        ]
        rng = bigquery.RangePartitioning(
            field="day_num", range_=bigquery.PartitionRange(start=0, end=9000, interval=1)
        )
        int_tbl = f"{ds_id}.t_int_range"

        def cfg() -> bigquery.LoadJobConfig:
            return bigquery.LoadJobConfig(
                source_format=bigquery.SourceFormat.PARQUET,
                write_disposition=bigquery.WriteDisposition.WRITE_TRUNCATE,
                create_disposition=bigquery.CreateDisposition.CREATE_IF_NEEDED,
                schema=schema,
                range_partitioning=rng,
            )

        def rows(day: int, ids: list[str]) -> pa.Table:
            return pa.table(
                {"day_num": pa.array([day] * len(ids), pa.int64()), "id": pa.array(ids)}
            )

        for label, day, ids in (
            ("first_load_day_100", 100, ["a", "b", "c"]),
            ("load_day_101", 101, ["x", "y", "z"]),
            ("second_load_day_100", 100, ["d", "e"]),
        ):
            try:
                job = load(client, rows(day, ids), f"{int_tbl}${day}", cfg())
                emit(
                    "1_decorator_load", run=label, ok=True, job_id=job.job_id, rows=job.output_rows
                )
            except gexc.GoogleAPICallError as e:
                emit("1_decorator_load", run=label, ok=False, error=str(e))
        emit(
            "1_partitions",
            rows=run_query(
                client,
                f"select partition_id, total_rows from `{ds_id}.INFORMATION_SCHEMA.PARTITIONS` "
                "where table_name = 't_int_range' order by partition_id",
            ),
        )
        emit(
            "1_contents",
            rows=run_query(
                client,
                f"select day_num, string_agg(id, ',' order by id) ids from `{int_tbl}` "
                "group by day_num order by day_num",
            ),
        )
        t = client.get_table(int_tbl)
        emit("1_table_expiration", expires=t.expires, created=t.created)

        # 2. A year-old row into a DAY-partitioned table, plus a control row from yesterday.
        day_tbl = f"{ds_id}.t_day"
        old, recent = date.today() - timedelta(days=365), date.today() - timedelta(days=1)
        day_cfg = bigquery.LoadJobConfig(
            source_format=bigquery.SourceFormat.PARQUET,
            write_disposition=bigquery.WriteDisposition.WRITE_TRUNCATE,
            schema=[bigquery.SchemaField("d", "DATE"), bigquery.SchemaField("id", "STRING")],
            time_partitioning=bigquery.TimePartitioning(field="d"),
        )
        try:
            job = load(
                client,
                pa.table({"d": pa.array([old, recent], pa.date32()), "id": ["old", "recent"]}),
                day_tbl,
                day_cfg,
            )
            emit(
                "2_day_load",
                ok=True,
                job_id=job.job_id,
                rows=job.output_rows,
                old=old,
                recent=recent,
            )
            emit(
                "2_day_contents",
                rows=run_query(client, f"select d, id from `{day_tbl}` order by d"),
            )
            emit(
                "2_day_partitions",
                rows=run_query(
                    client,
                    f"select partition_id, total_rows from `{ds_id}.INFORMATION_SCHEMA.PARTITIONS` "
                    "where table_name = 't_day' order by partition_id",
                ),
            )
        except gexc.GoogleAPICallError as e:
            emit("2_day_load", ok=False, error=str(e))

        # 3. CTAS.
        try:
            client.query(
                f"create or replace table `{ds_id}.t_ctas` as select day_num, count(*) n "
                f"from `{int_tbl}` group by day_num"
            ).result()
            emit(
                "3_ctas",
                ok=True,
                rows=run_query(client, f"select * from `{ds_id}.t_ctas` order by 1"),
            )
        except gexc.GoogleAPICallError as e:
            emit("3_ctas", ok=False, error=str(e))

        # 4. MERGE (DML).
        try:
            client.query(
                f"merge `{ds_id}.t_ctas` t using (select 100 day_num, 9 n) s "
                "on t.day_num = s.day_num when matched then update set n = s.n"
            ).result()
            emit("4_merge", ok=True)
        except gexc.GoogleAPICallError as e:
            emit("4_merge", ok=False, error_type=type(e).__name__, error=str(e))

        # 5. Remove a table's expiration.
        try:
            t = client.get_table(f"{ds_id}.t_ctas")
            before = t.expires
            t.expires = None
            client.update_table(t, ["expires"])
            emit("5_remove_expiration", ok=True, before=before, after=client.get_table(t).expires)
        except gexc.GoogleAPICallError as e:
            emit("5_remove_expiration", ok=False, error=str(e))
    finally:
        if not a.keep:
            client.delete_dataset(ds_id, delete_contents=True, not_found_ok=True)
            emit("cleanup", deleted=ds_id)


if __name__ == "__main__":
    main()
