"""Run metrics and drift log, stored as small Parquet files under <data>/ops/ (one per run)."""

from __future__ import annotations

import os
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq

INGEST_RUNS_SCHEMA = pa.schema(
    [
        ("run_id", pa.string()),
        ("source", pa.string()),
        ("window_start", pa.timestamp("us", tz="UTC")),
        ("window_end", pa.timestamp("us", tz="UTC")),
        ("started_at", pa.timestamp("us", tz="UTC")),
        ("pages", pa.int64()),
        ("list_items", pa.int64()),
        ("details_fetched", pa.int64()),
        ("details_404", pa.int64()),
        ("skipped_known", pa.int64()),
        ("http_requests", pa.int64()),
        ("http_retries", pa.int64()),
        ("rows_written", pa.int64()),
        ("partitions_changed", pa.int64()),
        ("bytes_written", pa.int64()),
        ("quarantined", pa.int64()),
        ("drift_new_fields", pa.int64()),
        ("duration_s", pa.float64()),
        ("status", pa.string()),
        ("error", pa.string()),
    ]
)
DRIFT_SCHEMA = pa.schema(
    [
        ("run_id", pa.string()),
        ("json_path", pa.string()),
        ("change_type", pa.string()),
        ("example_value_truncated", pa.string()),
        ("count", pa.int64()),
        ("detected_at", pa.timestamp("us", tz="UTC")),
    ]
)


@dataclass
class IngestRun:
    run_id: str
    source: str
    window_start: datetime
    window_end: datetime
    started_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    pages: int = 0
    list_items: int = 0
    details_fetched: int = 0
    details_404: int = 0
    skipped_known: int = 0
    http_requests: int = 0
    http_retries: int = 0
    rows_written: int = 0
    partitions_changed: int = 0
    bytes_written: int = 0
    quarantined: int = 0
    drift_new_fields: int = 0
    duration_s: float = 0.0
    status: str = "running"
    error: str | None = None


def _safe(name: str) -> str:
    return "".join(c if c.isalnum() or c in "-_." else "_" for c in name)


def _write(table: pa.Table, path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    pq.write_table(table, tmp, compression="zstd")
    os.replace(tmp, path)
    return path


def write_ingest_run(ops_dir: Path, run: IngestRun) -> Path:
    row = asdict(run)
    name = f"{run.source}__{_safe(run.run_id)}__{run.window_start:%Y%m%dT%H%M}.parquet"
    return _write(
        pa.Table.from_pylist([row], schema=INGEST_RUNS_SCHEMA), ops_dir / "ingest_runs" / name
    )


def write_drift_log(
    ops_dir: Path, source: str, run_id: str, rows: list[dict[str, Any]]
) -> Path | None:
    if not rows:
        return None
    now = datetime.now(UTC)
    rows = [{**r, "detected_at": now} for r in rows]
    name = f"{source}__{_safe(run_id)}.parquet"
    return _write(
        pa.Table.from_pylist(rows, schema=DRIFT_SCHEMA), ops_dir / "schema_drift_log" / name
    )
