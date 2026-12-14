"""Bronze ↔ warehouse reconciliation: row counts per partition must match the bronze manifests.

dbt tests can only see the warehouse. This check closes the gap between the files we ingested and
what the warehouse holds: a partition that failed to load, a half-applied reload, or a warehouse
partition whose bronze source was removed. Results are appended to `ops.dq_results` so that trends
(and the last failure) are queryable next to the dbt test history in `ops.dbt_runs`.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime

import duckdb

from psa.bronze.layout import list_partitions, partition_dir, table_dir
from psa.bronze.manifest import read_manifest
from psa.config import Settings
from psa.load.duckdb_loader import TABLES, RawTable, connect
from psa.logging import get_logger

log = get_logger(__name__)

DQ_RESULTS_DDL = """
CREATE TABLE IF NOT EXISTS ops.dq_results (
    run_id VARCHAR, check_name VARCHAR, table_name VARCHAR, partition_date DATE,
    expected BIGINT, actual BIGINT, status VARCHAR, detail VARCHAR, checked_at TIMESTAMPTZ
)
"""


@dataclass(frozen=True)
class DqResult:
    run_id: str
    check_name: str
    table_name: str
    partition_date: date
    expected: int | None
    actual: int | None
    status: str  # pass | fail
    detail: str
    checked_at: datetime


def _warehouse_counts(
    con: duckdb.DuckDBPyConnection, t: RawTable, start: date | None, end: date | None
) -> dict[date, int]:
    exists = con.execute(
        "SELECT count(*) FROM information_schema.tables "
        "WHERE table_schema || '.' || table_name = ?",
        [t.warehouse_table],
    ).fetchone()
    if not exists or not exists[0]:
        return {}
    rows = con.execute(
        f"SELECT {t.partition_col}, count(*) FROM {t.warehouse_table} "
        f"WHERE (? IS NULL OR {t.partition_col} >= ?) AND (? IS NULL OR {t.partition_col} < ?) "
        "GROUP BY 1",
        [start, start, end, end],
    ).fetchall()
    return {r[0]: int(r[1]) for r in rows}


def _ledger(con: duckdb.DuckDBPyConnection, t: RawTable) -> dict[date, str]:
    rows = con.execute(
        "SELECT partition_date, manifest_sha256 FROM ops.warehouse_loads "
        "WHERE target = 'duckdb' AND table_name = ?",
        [t.warehouse_table],
    ).fetchall()
    return {r[0]: r[1] for r in rows}


def reconcile_table(
    con: duckdb.DuckDBPyConnection,
    settings: Settings,
    t: RawTable,
    run_id: str,
    start: date | None,
    end: date | None,
    partitions: Collection[date] | None = None,
) -> list[DqResult]:
    now = datetime.now(UTC)
    root = table_dir(settings.bronze_dir, t.source, t.bronze_table)
    bronze_days = [
        d
        for d in list_partitions(root, t.partition_col)
        if not ((start and d < start) or (end and d >= end))
        and (partitions is None or d in partitions)
    ]
    warehouse = _warehouse_counts(con, t, start, end)
    ledger = _ledger(con, t)
    out: list[DqResult] = []

    def add(check: str, d: date, exp: int | None, act: int | None, ok: bool, detail: str) -> None:
        status = "pass" if ok else "fail"
        out.append(DqResult(run_id, check, t.warehouse_table, d, exp, act, status, detail, now))

    for d in bronze_days:
        manifest = read_manifest(partition_dir(root, t.partition_col, d))
        if manifest is None:
            add("bronze_manifest_present", d, None, None, False, "partition has no _manifest.json")
            continue
        expected = int(manifest["row_count"])
        actual = warehouse.get(d, 0)
        add(
            "bronze_vs_raw_row_count",
            d,
            expected,
            actual,
            expected == actual,
            "" if expected == actual else f"raw differs from bronze by {actual - expected:+d}",
        )
        sha = manifest["files"][0]["sha256"]
        loaded = ledger.get(d)
        add(
            "raw_loaded_from_current_bronze",
            d,
            None,
            None,
            loaded == sha,
            "" if loaded == sha else "bronze changed since the last load (or never loaded)",
        )
    for d in sorted(set(warehouse) - set(bronze_days)):
        detail = "warehouse partition without a bronze partition"
        add("raw_partition_has_bronze_source", d, 0, warehouse[d], False, detail)
    return out


def reconcile(
    settings: Settings,
    run_id: str,
    start: date | None = None,
    end: date | None = None,
    partitions: Mapping[str, Collection[date]] | None = None,
) -> list[DqResult]:
    """Reconcile bronze with raw. `partitions` (warehouse table → dates) limits the bronze side to
    what a load actually considered: ingestion may publish new partitions while a load runs
    (observed during an Airflow backfill), and those belong to the next load, not this check."""
    results: list[DqResult] = []
    with connect(settings.duckdb_path) as con:
        for t in TABLES:
            scope = None if partitions is None else partitions.get(t.warehouse_table, ())
            results += reconcile_table(con, settings, t, run_id, start, end, scope)
        con.execute(DQ_RESULTS_DDL)
        if results:
            con.executemany(
                "INSERT INTO ops.dq_results VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                [list(asdict(r).values()) for r in results],
            )
    failed = [r for r in results if r.status == "fail"]
    log.info("dq_reconcile_finished", checks=len(results), failed=len(failed), run_id=run_id)
    return results
