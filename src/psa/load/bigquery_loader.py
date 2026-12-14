"""Load bronze partitions into BigQuery raw with batch load jobs (Sandbox-safe).

The BigQuery Sandbox rejects DML and streaming inserts (ADR-0003), so every write is a load job:

* `partition` mode (default): one job per bronze partition into `table$<day_num>` with
  WRITE_TRUNCATE. The table is integer-range partitioned on days since 2015-01-01, which also
  sidesteps the Sandbox's 60-day partition expiration (integer-range partitions have none).
* `table` mode (fallback, `BQ_LOAD_MODE=table`): one job with every bronze partition of the table
  and WRITE_TRUNCATE on the whole table. Used if partition decorators are ever refused.

The schema is explicit, derived from the same Arrow schema that bronze is written with; nothing is
autodetected. Loaded partitions are recorded in the local DuckDB ledger `ops.warehouse_loads`
(target `bigquery`) so `changed_only` skips unchanged manifests. A missing table (the Sandbox
expires tables after 60 days) makes every partition count as not loaded, which is what
`psa bq-rehydrate` relies on.
"""

from __future__ import annotations

import io
import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

import pyarrow as pa
import pyarrow.parquet as pq
from tenacity import retry, retry_if_exception, stop_after_attempt, wait_exponential

from psa.bronze.layout import list_partitions, partition_dir, table_dir
from psa.bronze.manifest import read_manifest
from psa.config import Settings
from psa.load.duckdb_loader import connect as duckdb_connect
from psa.logging import get_logger
from psa.ops.metrics import DRIFT_SCHEMA, INGEST_RUNS_SCHEMA
from psa.sources.nbu.client import FX_SCHEMA
from psa.sources.prozorro.project import RAW_COLUMNS, TENDER_SCHEMA

if TYPE_CHECKING:
    from google.cloud import bigquery

log = get_logger(__name__)

DAY_NUM_EPOCH = date(2015, 1, 1)
# 0..9000 days covers 2015-01-01 .. 2039-08-22, below the 10 000-partition limit per table.
RANGE_START, RANGE_END, RANGE_INTERVAL = 0, 9000, 1
TARGET = "bigquery"


@dataclass(frozen=True)
class BqRawTable:
    source: str
    bronze_table: str
    dataset_key: str  # Settings attribute holding the dataset name
    table: str
    partition_col: str
    day_num_col: str
    schema: pa.Schema
    clustering: tuple[str, ...]

    def ledger_name(self, s: Settings) -> str:
        return f"{getattr(s, self.dataset_key)}.{self.table}"


def _with_day_num(schema: pa.Schema, name: str) -> pa.Schema:
    return schema.append(pa.field(name, pa.int64(), nullable=False))


TENDERS = BqRawTable(
    "prozorro",
    "tenders",
    "bq_raw_dataset",
    "prozorro_tenders",
    "modified_date",
    "modified_day_num",
    _with_day_num(pa.schema([TENDER_SCHEMA.field(c) for c in RAW_COLUMNS]), "modified_day_num"),
    ("procurement_method_type", "status", "buyer_id"),
)
FX = BqRawTable(
    "nbu",
    "fx_rates",
    "bq_raw_dataset",
    "nbu_fx_rates",
    "rate_date",
    "rate_day_num",
    _with_day_num(FX_SCHEMA, "rate_day_num"),
    ("currency_code",),
)
TABLES = (TENDERS, FX)

# Small ops tables are replaced whole on every load.
OPS_TABLES: tuple[tuple[str, str, str, pa.Schema], ...] = (
    ("bq_ops_dataset", "ingest_runs", "ingest_runs", INGEST_RUNS_SCHEMA),
    ("bq_raw_dataset", "schema_drift_log", "schema_drift_log", DRIFT_SCHEMA),
)


# --- schema ---------------------------------------------------------------------------------------


def _bq_type(t: pa.DataType) -> str:
    if pa.types.is_string(t) or pa.types.is_large_string(t):
        return "STRING"
    if pa.types.is_timestamp(t):
        return "TIMESTAMP"
    if pa.types.is_date(t):
        return "DATE"
    if pa.types.is_boolean(t):
        return "BOOL"
    if pa.types.is_integer(t):
        return "INT64"
    if pa.types.is_floating(t):
        return "FLOAT64"
    if pa.types.is_decimal(t):
        # NUMERIC holds precision 38 / scale 9; every money and rate column fits in it.
        if t.scale > 9 or t.precision - t.scale > 29:
            return "BIGNUMERIC"
        return "NUMERIC"
    raise TypeError(f"no BigQuery type mapping for {t}")


def to_bq_schema(schema: pa.Schema) -> list[bigquery.SchemaField]:
    from google.cloud import bigquery

    return [
        bigquery.SchemaField(
            f.name, _bq_type(f.type), mode="NULLABLE" if f.nullable else "REQUIRED"
        )
        for f in schema
    ]


def day_num(d: date) -> int:
    return (d - DAY_NUM_EPOCH).days


# --- data -----------------------------------------------------------------------------------------


def conform(tbl: pa.Table, schema: pa.Schema) -> pa.Table:
    """Select and cast to `schema`; columns missing from older files become nulls."""
    cols = [
        tbl[f.name] if f.name in tbl.column_names else pa.nulls(tbl.num_rows, f.type)
        for f in schema
    ]
    return pa.Table.from_arrays(cols, schema=schema.remove_metadata()).cast(schema)


def read_partition(t: BqRawTable, file: Path) -> pa.Table:
    """Bronze file → raw columns in schema order, plus the integer partition column."""
    tbl = pq.read_table(file, partitioning=None)
    days = pa.array([day_num(d) for d in tbl[t.partition_col].to_pylist()], pa.int64())
    tbl = tbl.append_column(t.day_num_col, days)
    return conform(tbl, t.schema)


def _parquet_bytes(tbl: pa.Table) -> io.BytesIO:
    buf = io.BytesIO()
    pq.write_table(tbl, buf, compression="zstd")
    buf.seek(0)
    return buf


def _label(v: str) -> str:
    # Label values: lowercase letters, digits, '_' and '-', at most 63 characters.
    return re.sub(r"[^a-z0-9_-]", "_", v.lower())[:63]


# --- BigQuery calls -------------------------------------------------------------------------------


def _transient(exc: BaseException) -> bool:
    from google.api_core import exceptions as gexc

    return isinstance(
        exc,
        gexc.TooManyRequests
        | gexc.InternalServerError
        | gexc.BadGateway
        | gexc.ServiceUnavailable
        | gexc.GatewayTimeout,
    )


@dataclass
class BqLoadResult:
    table: str
    partition: date | None
    rows: int
    skipped: bool
    job_id: str | None = None
    output_bytes: int | None = None


@retry(
    retry=retry_if_exception(_transient),
    stop=stop_after_attempt(4),
    wait=wait_exponential(multiplier=2, max=60),
    reraise=True,
)
def _load(
    client: bigquery.Client,
    tbl: pa.Table,
    destination: str,
    *,
    schema: pa.Schema,
    range_field: str | None,
    clustering: Sequence[str] = (),
    labels: dict[str, str],
) -> bigquery.LoadJob:
    # WRITE_TRUNCATE makes the whole job idempotent, so a retry cannot duplicate rows.
    from google.cloud import bigquery

    cfg = bigquery.LoadJobConfig(
        source_format=bigquery.SourceFormat.PARQUET,
        write_disposition=bigquery.WriteDisposition.WRITE_TRUNCATE,
        create_disposition=bigquery.CreateDisposition.CREATE_IF_NEEDED,
        schema=to_bq_schema(schema),
        labels=labels,
    )
    if range_field:
        cfg.range_partitioning = bigquery.RangePartitioning(
            field=range_field,
            range_=bigquery.PartitionRange(
                start=RANGE_START, end=RANGE_END, interval=RANGE_INTERVAL
            ),
        )
    if clustering:
        cfg.clustering_fields = list(clustering)
    job = client.load_table_from_file(
        _parquet_bytes(tbl), destination, job_config=cfg, job_id_prefix="psa_load_"
    )
    job.result()
    log.info(
        "bq_load_job_done",
        job_id=job.job_id,
        destination=destination,
        rows=job.output_rows,
        bytes=job.output_bytes,
    )
    return job


def _table_exists(client: bigquery.Client, table_id: str) -> bool:
    from google.api_core.exceptions import NotFound

    try:
        client.get_table(table_id)
    except NotFound:
        return False
    return True


def make_client(s: Settings) -> bigquery.Client:
    from google.cloud import bigquery

    if not s.gcp_project_id:
        raise ValueError("GCP_PROJECT_ID is not set")
    return bigquery.Client(project=s.gcp_project_id, location=s.bq_location)


# --- orchestration --------------------------------------------------------------------------------


def _bronze_file(s: Settings, t: BqRawTable, d: date) -> tuple[Path | None, str | None]:
    part = partition_dir(table_dir(s.bronze_dir, t.source, t.bronze_table), t.partition_col, d)
    manifest = read_manifest(part)
    files = sorted(part.glob("part-*.parquet"))
    if not files or manifest is None:
        return None, None
    return files[0], str(manifest["files"][0]["sha256"])


def load_range(
    settings: Settings,
    start: date | None = None,
    end: date | None = None,
    *,
    changed_only: bool = False,
    mode: str | None = None,
    run_id: str = "manual",
    client: Any = None,
    tables: Iterable[BqRawTable] = TABLES,
) -> list[BqLoadResult]:
    """Load bronze partitions with start <= partition < end (all if no bounds) into BigQuery."""
    s = settings
    mode = mode or s.bq_load_mode
    client = client if client is not None else make_client(s)
    project = s.gcp_project_id or client.project
    labels = {"pipeline": "psa", "run_id": _label(run_id)}
    results: list[BqLoadResult] = []

    with duckdb_connect(s.duckdb_path) as ledger:
        for t in tables:
            table_id = f"{project}.{getattr(s, t.dataset_key)}.{t.table}"
            exists = _table_exists(client, table_id)
            if not exists:
                # Expired or never created: the ledger no longer describes BigQuery.
                ledger.execute(
                    "DELETE FROM ops.warehouse_loads WHERE target = ? AND table_name = ?",
                    [TARGET, t.ledger_name(s)],
                )
            root = table_dir(s.bronze_dir, t.source, t.bronze_table)
            days = list_partitions(root, t.partition_col)
            if mode == "table":
                results.append(_load_whole_table(client, s, t, table_id, days, labels, ledger))
                continue
            for d in days:
                if (start and d < start) or (end and d >= end):
                    continue
                results.append(
                    _load_one_partition(client, s, t, table_id, d, changed_only, labels, ledger)
                )
        results.extend(_load_ops(client, s, project, labels))

    loaded = [r for r in results if not r.skipped]
    log.info(
        "bq_load_finished",
        mode=mode,
        partitions_loaded=len(loaded),
        partitions_skipped=len(results) - len(loaded),
        rows=sum(r.rows for r in loaded),
        bytes=sum(r.output_bytes or 0 for r in loaded),
    )
    return results


def _record(ledger: Any, s: Settings, t: BqRawTable, d: date, sha: str, rows: int) -> None:
    ledger.execute(
        "INSERT OR REPLACE INTO ops.warehouse_loads VALUES (?, ?, ?, ?, ?, ?)",
        [TARGET, t.ledger_name(s), d, sha, rows, datetime.now(UTC)],
    )


def _load_one_partition(
    client: Any,
    s: Settings,
    t: BqRawTable,
    table_id: str,
    d: date,
    changed_only: bool,
    labels: dict[str, str],
    ledger: Any,
) -> BqLoadResult:
    file, sha = _bronze_file(s, t, d)
    if file is None or sha is None:
        return BqLoadResult(table_id, d, 0, skipped=True)
    if changed_only:
        prev = ledger.execute(
            "SELECT manifest_sha256 FROM ops.warehouse_loads "
            "WHERE target = ? AND table_name = ? AND partition_date = ?",
            [TARGET, t.ledger_name(s), d],
        ).fetchone()
        if prev and prev[0] == sha:
            return BqLoadResult(table_id, d, 0, skipped=True)
    tbl = read_partition(t, file)
    job = _load(
        client,
        tbl,
        f"{table_id}${day_num(d)}",
        schema=t.schema,
        range_field=t.day_num_col,
        clustering=t.clustering,
        labels=labels,
    )
    _record(ledger, s, t, d, sha, tbl.num_rows)
    return BqLoadResult(table_id, d, tbl.num_rows, False, job.job_id, job.output_bytes)


def _load_whole_table(
    client: Any,
    s: Settings,
    t: BqRawTable,
    table_id: str,
    days: list[date],
    labels: dict[str, str],
    ledger: Any,
) -> BqLoadResult:
    parts, shas = [], []
    for d in days:
        file, sha = _bronze_file(s, t, d)
        if file is not None and sha is not None:
            parts.append(read_partition(t, file))
            shas.append((d, sha, parts[-1].num_rows))
    tbl = pa.concat_tables(parts) if parts else t.schema.empty_table()
    job = _load(
        client,
        tbl,
        table_id,
        schema=t.schema,
        range_field=t.day_num_col,
        clustering=t.clustering,
        labels=labels,
    )
    for d, sha, n in shas:
        _record(ledger, s, t, d, sha, n)
    return BqLoadResult(table_id, None, tbl.num_rows, False, job.job_id, job.output_bytes)


def _load_ops(client: Any, s: Settings, project: str, labels: dict[str, str]) -> list[BqLoadResult]:
    out = []
    for dataset_key, ops_subdir, table, schema in OPS_TABLES:
        files = sorted((s.ops_dir / ops_subdir).glob("*.parquet"))
        parts = [pq.read_table(f, partitioning=None) for f in files]
        tbl = (
            pa.concat_tables([conform(p, schema) for p in parts]) if parts else schema.empty_table()
        )
        table_id = f"{project}.{getattr(s, dataset_key)}.{table}"
        job = _load(client, tbl, table_id, schema=schema, range_field=None, labels=labels)
        out.append(BqLoadResult(table_id, None, tbl.num_rows, False, job.job_id, job.output_bytes))
    return out
