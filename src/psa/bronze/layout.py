"""Bronze directory layout: <data>/bronze/<source>/<table>/<partition_col>=YYYY-MM-DD/."""

from __future__ import annotations

import hashlib
from datetime import date
from pathlib import Path

MANIFEST = "_manifest.json"


def table_dir(bronze_root: Path, source: str, table: str) -> Path:
    return bronze_root / source / table


def partition_dir(table_root: Path, partition_col: str, value: date) -> Path:
    return table_root / f"{partition_col}={value.isoformat()}"


def part_file_name(partition_col: str, value: date, contract_version: str) -> str:
    """Deterministic: one consolidated file per partition and contract version.

    The original plan hashed the window bounds; with union-then-truncate every partition is
    consolidated into a single file, so the partition value is the stable identity.
    """
    key = f"{partition_col}={value.isoformat()}|{contract_version}"
    return f"part-{hashlib.sha256(key.encode()).hexdigest()[:12]}.parquet"


def list_partitions(table_root: Path, partition_col: str) -> list[date]:
    if not table_root.exists():
        return []
    out = []
    for d in table_root.iterdir():
        if d.is_dir() and d.name.startswith(f"{partition_col}="):
            out.append(date.fromisoformat(d.name.split("=", 1)[1]))
    return sorted(out)
