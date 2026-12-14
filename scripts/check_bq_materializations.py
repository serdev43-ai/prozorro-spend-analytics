"""Fail if the dbt project would run DML on BigQuery (the Sandbox rejects it, ADR-0003).

Reads `manifest.json` produced by `dbt parse --target prod` and checks every enabled node:

* models: materialization must be `view`, `table` or `ephemeral` (`incremental` and snapshots
  compile to MERGE / INSERT on dbt-bigquery 1.12.5);
* no enabled snapshot;
* raw SQL and hooks must not contain DML statements (MERGE, INSERT INTO, UPDATE … SET,
  DELETE FROM, TRUNCATE).

Usage: uv run python scripts/check_bq_materializations.py dbt/target_prod/manifest.json
Exit 1 with one line per violation.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any

ALLOWED = {"view", "table", "ephemeral"}
DML = re.compile(
    r"\b(merge\s+into|insert\s+(?:into|overwrite)|update\s+[\w`.\-{}()' ]+\s+set|delete\s+from"
    r"|truncate\s+table)\b",
    re.IGNORECASE,
)
# Jinja comments and SQL comments may mention DML on purpose (e.g. "no MERGE").
COMMENTS = re.compile(r"\{#.*?#\}|--[^\n]*|/\*.*?\*/", re.DOTALL)


def _hooks(node: dict[str, Any]) -> list[str]:
    cfg = node.get("config", {})
    return [h.get("sql", "") for key in ("pre-hook", "post-hook") for h in cfg.get(key, [])]


def violations(manifest: dict[str, Any]) -> list[str]:
    out = []
    nodes = {**manifest.get("nodes", {}), **manifest.get("snapshots", {})}
    for uid, node in sorted(nodes.items()):
        cfg = node.get("config", {})
        if not cfg.get("enabled", True):
            continue
        rtype = node.get("resource_type")
        mat = cfg.get("materialized")
        if rtype == "snapshot":
            out.append(f"{uid}: snapshots emit MERGE; disable them for bigquery")
        elif rtype == "model" and mat not in ALLOWED:
            out.append(f"{uid}: materialized={mat} is not allowed on BigQuery Sandbox")
        for text in [node.get("raw_code", ""), *_hooks(node)]:
            m = DML.search(COMMENTS.sub("", text or ""))
            if m:
                out.append(f"{uid}: DML statement {m.group(0)!r}")
    return out


def main(argv: list[str]) -> int:
    path = Path(argv[1] if len(argv) > 1 else "dbt/target_prod/manifest.json")
    manifest = json.loads(path.read_text())
    target = manifest.get("metadata", {}).get("adapter_type")
    if target != "bigquery":
        print(f"manifest was parsed for adapter {target!r}, expected 'bigquery'")
        return 1
    bad = violations(manifest)
    for line in bad:
        print(line)
    n = sum(
        1
        for n in manifest["nodes"].values()
        if n.get("resource_type") == "model" and n["config"].get("enabled", True)
    )
    print(f"checked {n} models: {'FAIL' if bad else 'OK'} ({len(bad)} violations)")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
