"""Load bronze partitions into the local DuckDB warehouse (`raw` and `ops` schemas).

Mirrors BigQuery's "partition WRITE_TRUNCATE" semantics with DML, which DuckDB allows:
DELETE the partition + INSERT it from the bronze file, inside one transaction. A load ledger
(`ops.warehouse_loads`) remembers the manifest checksum of every loaded partition so that
`changed_only=True` reloads just what changed since the last successful load.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path

import duckdb
import pyarrow as pa

from psa.bronze.layout import list_partitions, partition_dir, table_dir
from psa.bronze.manifest import read_manifest
from psa.config import Settings
from psa.logging import get_logger
from psa.ops.dbt_artifacts import DBT_RUNS_DDL
from psa.ops.metrics import DRIFT_SCHEMA, INGEST_RUNS_SCHEMA
from psa.sources.prozorro.project import RAW_COLUMNS

log = get_logger(__name__)

# Days since 2015-01-01: the integer-range partition column used on BigQuery (ADR-003/005).
DAY_NUM_EPOCH = "DATE '2015-01-01'"


@dataclass(frozen=True)
class RawTable:
    source: str
    bronze_table: str
    warehouse_table: str
    partition_col: str
    columns: tuple[str, ...] | None  # None = all columns
    day_num_col: str


TABLES = (
    RawTable(
        "prozorro",
        "tenders",
        "raw.prozorro_tenders",
        "modified_date",
        tuple(RAW_COLUMNS),
        "modified_day_num",
    ),
    RawTable("nbu", "fx_rates", "raw.nbu_fx_rates", "rate_date", None, "rate_day_num"),
)


@dataclass
class LoadResult:
    table: str
    partition: date
    rows: int
    skipped: bool


def connect(path: Path) -> duckdb.DuckDBPyConnection:
    path.parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(path))
    con.execute("SET TimeZone = 'UTC'")
    for schema in ("raw", "ops"):
        con.execute(f"CREATE SCHEMA IF NOT EXISTS {schema}")
    con.execute(
        """
        CREATE TABLE IF NOT EXISTS ops.warehouse_loads (
            target VARCHAR, table_name VARCHAR, partition_date DATE, manifest_sha256 VARCHAR,
            row_count BIGINT, loaded_at TIMESTAMPTZ,
            PRIMARY KEY (target, table_name, partition_date)
        )
        """
    )
    # Present (possibly empty) in every warehouse, so dbt sources over it always resolve.
    con.execute(DBT_RUNS_DDL)
    return con


def _select(t: RawTable, file: str) -> str:
    cols = ", ".join(t.columns) if t.columns else "*"
    return (
        f"SELECT {cols}, CAST(date_diff('day', {DAY_NUM_EPOCH}, {t.partition_col}) AS BIGINT) "
        f"AS {t.day_num_col} FROM read_parquet('{file}', hive_partitioning = false)"
    )


def load_partition(
    con: duckdb.DuckDBPyConnection, settings: Settings, t: RawTable, d: date, changed_only: bool
) -> LoadResult:
    part = partition_dir(
        table_dir(settings.bronze_dir, t.source, t.bronze_table), t.partition_col, d
    )
    manifest = read_manifest(part)
    files = sorted(part.glob("part-*.parquet"))
    if not files or manifest is None:
        return LoadResult(t.warehouse_table, d, 0, skipped=True)
    sha = manifest["files"][0]["sha256"]
    if changed_only:
        prev = con.execute(
            "SELECT manifest_sha256 FROM ops.warehouse_loads "
            "WHERE target = 'duckdb' AND table_name = ? AND partition_date = ?",
            [t.warehouse_table, d],
        ).fetchone()
        if prev and prev[0] == sha:
            return LoadResult(t.warehouse_table, d, manifest["row_count"], skipped=True)

    select = _select(t, str(files[0]))
    con.execute(f"CREATE TABLE IF NOT EXISTS {t.warehouse_table} AS {select} LIMIT 0")
    con.execute("BEGIN TRANSACTION")
    try:
        con.execute(f"DELETE FROM {t.warehouse_table} WHERE {t.partition_col} = ?", [d])
        con.execute(f"INSERT INTO {t.warehouse_table} BY NAME {select}")
        rows = con.execute(
            f"SELECT count(*) FROM {t.warehouse_table} WHERE {t.partition_col} = ?", [d]
        ).fetchone()
        n = int(rows[0]) if rows else 0
        con.execute(
            "INSERT OR REPLACE INTO ops.warehouse_loads VALUES ('duckdb', ?, ?, ?, ?, ?)",
            [t.warehouse_table, d, sha, n, datetime.now(UTC)],
        )
        con.execute("COMMIT")
    except Exception:
        con.execute("ROLLBACK")
        raise
    return LoadResult(t.warehouse_table, d, n, skipped=False)


def _replace_from_dir(
    con: duckdb.DuckDBPyConnection, table: str, directory: Path, empty_schema: pa.Schema
) -> int:
    files = sorted(directory.glob("*.parquet"))
    if not files:
        # Keep the table present (dbt sources expect it) even when nothing was logged yet.
        empty = empty_schema.empty_table()  # noqa: F841 - referenced by DuckDB replacement scan
        con.execute(f"CREATE TABLE IF NOT EXISTS {table} AS SELECT * FROM empty")
        return 0
    file_list = ", ".join(f"'{f}'" for f in files)
    con.execute(
        f"CREATE OR REPLACE TABLE {table} AS SELECT * FROM "
        f"read_parquet([{file_list}], union_by_name = true, hive_partitioning = false)"
    )
    row = con.execute(f"SELECT count(*) FROM {table}").fetchone()
    return int(row[0]) if row else 0


def load_ops(con: duckdb.DuckDBPyConnection, settings: Settings) -> dict[str, int]:
    """Ops tables are tiny: rebuilt in full on every load."""
    return {
        "ops.ingest_runs": _replace_from_dir(
            con, "ops.ingest_runs", settings.ops_dir / "ingest_runs", INGEST_RUNS_SCHEMA
        ),
        "raw.schema_drift_log": _replace_from_dir(
            con, "raw.schema_drift_log", settings.ops_dir / "schema_drift_log", DRIFT_SCHEMA
        ),
    }


def load_range(
    settings: Settings,
    start: date | None = None,
    end: date | None = None,
    *,
    changed_only: bool = False,
    tables: Iterable[RawTable] = TABLES,
) -> list[LoadResult]:
    """Load bronze partitions with start <= partition < end (all partitions if no bounds)."""
    results: list[LoadResult] = []
    with connect(settings.duckdb_path) as con:
        for t in tables:
            root = table_dir(settings.bronze_dir, t.source, t.bronze_table)
            for d in list_partitions(root, t.partition_col):
                if (start and d < start) or (end and d >= end):
                    continue
                results.append(load_partition(con, settings, t, d, changed_only))
        ops = load_ops(con, settings)
    loaded = [r for r in results if not r.skipped]
    log.info(
        "duckdb_load_finished",
        partitions_loaded=len(loaded),
        partitions_skipped=len(results) - len(loaded),
        rows=sum(r.rows for r in loaded),
        ops_rows=ops,
        path=str(settings.duckdb_path),
    )
    return results
