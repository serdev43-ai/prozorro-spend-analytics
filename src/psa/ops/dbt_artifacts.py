"""Store dbt `run_results.json` in `ops.dbt_runs` (one row per executed node) for trend analysis.

dbt overwrites target/run_results.json on every invocation; keeping the per-test status and failure
counts lets the ops marts answer "which tests started failing, since when, how often".
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import duckdb

from psa.logging import get_logger

log = get_logger(__name__)

DBT_RUNS_DDL = """
CREATE TABLE IF NOT EXISTS ops.dbt_runs (
    invocation_id VARCHAR, generated_at TIMESTAMPTZ, dbt_version VARCHAR, command VARCHAR,
    target VARCHAR, unique_id VARCHAR, resource_type VARCHAR, node_name VARCHAR, status VARCHAR,
    failures BIGINT, execution_time_s DOUBLE, message VARCHAR,
    PRIMARY KEY (invocation_id, unique_id)
)
"""


def parse_run_results(doc: dict[str, Any]) -> list[dict[str, Any]]:
    meta = doc.get("metadata", {})
    args = doc.get("args", {})
    rows = []
    for r in doc.get("results", []):
        uid: str = r["unique_id"]
        rows.append(
            {
                "invocation_id": meta.get("invocation_id"),
                "generated_at": meta.get("generated_at"),
                "dbt_version": meta.get("dbt_version"),
                "command": args.get("which"),
                "target": args.get("target"),
                "unique_id": uid,
                "resource_type": uid.split(".", 1)[0],
                "node_name": uid.rsplit(".", 1)[-1],
                "status": r.get("status"),
                "failures": r.get("failures"),
                "execution_time_s": r.get("execution_time"),
                "message": (r.get("message") or "")[:500],
            }
        )
    return rows


def ingest_run_results(con: duckdb.DuckDBPyConnection, path: Path) -> int:
    """Idempotent per invocation: re-ingesting the same file replaces its rows."""
    rows = parse_run_results(json.loads(path.read_text()))
    con.execute("CREATE SCHEMA IF NOT EXISTS ops")
    con.execute(DBT_RUNS_DDL)
    if not rows:
        return 0
    con.execute("BEGIN TRANSACTION")
    try:
        con.execute("DELETE FROM ops.dbt_runs WHERE invocation_id = ?", [rows[0]["invocation_id"]])
        con.executemany(
            "INSERT INTO ops.dbt_runs VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [list(r.values()) for r in rows],
        )
        con.execute("COMMIT")
    except Exception:
        con.execute("ROLLBACK")
        raise
    log.info("dbt_artifacts_ingested", rows=len(rows), invocation_id=rows[0]["invocation_id"])
    return len(rows)
