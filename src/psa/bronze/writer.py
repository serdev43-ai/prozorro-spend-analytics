"""Idempotent bronze writer: union-then-truncate per partition (ADR-002).

For each partition touched by a batch:
1. read the existing partition (if any),
2. union it with the new rows,
3. dedup on the row key, keeping the latest `_ingested_at`,
4. sort by key and write a temp file, then `os.replace` it over the partition file.

Nothing is rewritten when the result equals what is already stored, so re-running a window
leaves files (and their hashes) untouched. History is never lost: a re-fetch of an old window
returns fewer versions than were captured live, but the union keeps the old ones.
"""

from __future__ import annotations

import os
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

from psa.bronze.layout import part_file_name, partition_dir
from psa.bronze.manifest import read_manifest, sha256_file, write_manifest


@dataclass(frozen=True)
class PartitionResult:
    partition: date
    rows_before: int
    rows_after: int
    new_rows: int
    changed: bool
    file: Path
    sha256: str
    bytes: int


def read_partition(part_dir: Path, schema: pa.Schema) -> pa.Table | None:
    files = sorted(part_dir.glob("part-*.parquet"))
    if not files:
        return None
    tables = [pq.read_table(f, schema=schema) for f in files]
    return pa.concat_tables(tables) if len(tables) > 1 else tables[0]


def dedup_latest(table: pa.Table, key: Sequence[str]) -> pa.Table:
    """Keep one row per key (latest `_ingested_at`), sorted by key for deterministic output."""
    if table.num_rows == 0:
        return table
    order = [(k, "ascending") for k in key] + [("_ingested_at", "descending")]
    sorted_t = table.take(pc.sort_indices(table, sort_keys=order))
    cols = [sorted_t.column(k).to_pylist() for k in key]
    keep, prev = [], None
    for i, k in enumerate(zip(*cols, strict=True)):
        if k != prev:
            keep.append(i)
            prev = k
    return sorted_t.take(pa.array(keep, type=pa.int64()))


def write_partitioned(
    rows: Iterable[dict[str, Any]],
    *,
    table_root: Path,
    schema: pa.Schema,
    partition_col: str,
    key: Sequence[str],
    event_ts_col: str,
    contract_version: str,
    run_id: str,
) -> list[PartitionResult]:
    by_part: dict[date, list[dict[str, Any]]] = defaultdict(list)
    for r in rows:
        by_part[r[partition_col]].append(r)

    results = []
    for value in sorted(by_part):
        part_dir = partition_dir(table_root, partition_col, value)
        part_dir.mkdir(parents=True, exist_ok=True)
        existing = read_partition(part_dir, schema)
        new = pa.Table.from_pylist(by_part[value], schema=schema)
        combined = pa.concat_tables([existing, new]) if existing is not None else new
        result = dedup_latest(combined, key)
        target = part_dir / part_file_name(partition_col, value, contract_version)
        rows_before = existing.num_rows if existing is not None else 0

        unchanged = (
            existing is not None
            and target.exists()
            and len(list(part_dir.glob("part-*.parquet"))) == 1
            and result.equals(existing)
        )
        if not unchanged:
            tmp = part_dir / f".tmp-{target.name}"
            pq.write_table(result, tmp, compression="zstd", write_statistics=True)
            os.replace(tmp, target)  # atomic on POSIX: readers see old or new file, never half
            for stale in part_dir.glob("part-*.parquet"):
                if stale != target:
                    stale.unlink()
            ts = result.column(event_ts_col)
            write_manifest(
                part_dir,
                partition=f"{partition_col}={value.isoformat()}",
                file=target,
                rows=result.num_rows,
                contract_version=contract_version,
                min_ts=pc.min(ts).as_py().isoformat() if result.num_rows else None,
                max_ts=pc.max(ts).as_py().isoformat() if result.num_rows else None,
                run_id=run_id,
            )
        manifest = read_manifest(part_dir) or {}
        file_info = (manifest.get("files") or [{}])[0]
        results.append(
            PartitionResult(
                partition=value,
                rows_before=rows_before,
                rows_after=result.num_rows,
                new_rows=result.num_rows - rows_before,
                changed=not unchanged,
                file=target,
                sha256=file_info.get("sha256") or sha256_file(target),
                bytes=target.stat().st_size,
            )
        )
    return results


def read_keys(
    table_root: Path, partition_col: str, dates: Iterable[date], key: Sequence[str]
) -> set[tuple[Any, ...]]:
    """Row keys already stored in the given partitions (used to skip re-downloads)."""
    out: set[tuple[Any, ...]] = set()
    for d in dates:
        part_dir = partition_dir(table_root, partition_col, d)
        for f in sorted(part_dir.glob("part-*.parquet")):
            t = pq.read_table(f, columns=list(key))
            out |= set(zip(*(t.column(k).to_pylist() for k in key), strict=True))
    return out
