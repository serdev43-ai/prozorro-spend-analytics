"""Per-partition `_manifest.json`: files, row counts, dateModified range, checksums."""

from __future__ import annotations

import hashlib
import json
import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from psa.bronze.layout import MANIFEST


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def read_manifest(part_dir: Path) -> dict[str, Any] | None:
    p = part_dir / MANIFEST
    if not p.exists():
        return None
    data: dict[str, Any] = json.loads(p.read_text())
    return data


def write_manifest(
    part_dir: Path,
    *,
    partition: str,
    file: Path,
    rows: int,
    contract_version: str,
    min_ts: str | None,
    max_ts: str | None,
    run_id: str,
) -> dict[str, Any]:
    manifest = {
        "partition": partition,
        "contract_version": contract_version,
        "row_count": rows,
        "min_event_ts": min_ts,
        "max_event_ts": max_ts,
        "files": [
            {
                "name": file.name,
                "rows": rows,
                "bytes": file.stat().st_size,
                "sha256": sha256_file(file),
            }
        ],
        "updated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "updated_by_run_id": run_id,
    }
    tmp = part_dir / f".{MANIFEST}.tmp"
    tmp.write_text(json.dumps(manifest, indent=2) + "\n")
    os.replace(tmp, part_dir / MANIFEST)
    return manifest
