"""Load changed bronze partitions into the warehouse(s) whenever a source lands.

Triggered by `bronze://prozorro/tenders` OR `bronze://nbu/fx_rates`. An AND condition looked
natural but stalls catchup: NBU finishes all missed days in seconds, so later Prozorro days would
wait for the next NBU event (observed on the first catchup, ADR-0008). Loading is idempotent and
changed-only (ledger: ops.warehouse_loads), so an extra trigger costs a few seconds.
Targets come from WAREHOUSE_TARGETS (duckdb, bigquery).
"""

from __future__ import annotations

import os
from typing import Any

from airflow.sdk import dag, task

from _common import DEFAULT_ARGS, NBU_BRONZE, PROZORRO_BRONZE, WAREHOUSE_RAW

TARGETS = {t.strip() for t in os.environ.get("WAREHOUSE_TARGETS", "duckdb").split(",") if t.strip()}


@dag(
    dag_id="warehouse_load",
    schedule=PROZORRO_BRONZE | NBU_BRONZE,
    start_date=None,
    catchup=False,
    max_active_runs=1,
    default_args=DEFAULT_ARGS,
    tags=["warehouse"],
    doc_md=__doc__,
)
def warehouse_load() -> None:
    @task(pool="duckdb_writer")
    def load_duckdb() -> dict[str, Any]:
        from airflow.exceptions import AirflowSkipException

        from psa.config import get_settings
        from psa.load.duckdb_loader import load_range

        if "duckdb" not in TARGETS:
            raise AirflowSkipException("duckdb not in WAREHOUSE_TARGETS")
        res = load_range(get_settings(), changed_only=True)
        loaded = [r for r in res if not r.skipped]
        considered: dict[str, list[str]] = {}
        for r in res:
            considered.setdefault(r.table, []).append(r.partition.isoformat())
        return {
            "partitions_loaded": len(loaded),
            "partitions_skipped": len(res) - len(loaded),
            "rows": sum(r.rows for r in loaded),
            "considered": considered,
        }

    @task(pool="duckdb_writer", outlets=[WAREHOUSE_RAW])
    def reconcile(load: dict[str, Any], **context: Any) -> dict[str, Any]:
        from airflow.exceptions import AirflowSkipException

        from psa.config import get_settings
        from psa.dq.reconcile import reconcile as run_reconcile
        from psa.orchestration import WindowCheckFailed

        if "duckdb" not in TARGETS:
            raise AirflowSkipException("duckdb not in WAREHOUSE_TARGETS")
        from datetime import date

        # Only partitions this run's load considered: the backfill keeps publishing new bronze
        # days while a load runs, and those are reconciled by the run their asset event triggers.
        scope = {t: {date.fromisoformat(d) for d in ds} for t, ds in load["considered"].items()}
        results = run_reconcile(get_settings(), context["run_id"], partitions=scope)
        failed = [
            f"{r.check_name} {r.table_name} {r.partition_date}"
            for r in results
            if r.status == "fail"
        ]
        if failed:
            raise WindowCheckFailed(f"{len(failed)} reconciliation failures: {failed[:5]}")
        return {"checks": len(results), "failed": 0}

    # The BigQuery load ledger lives in the local DuckDB file, hence the same pool.
    @task(pool="duckdb_writer")
    def load_bigquery() -> dict[str, Any]:
        from airflow.exceptions import AirflowSkipException
        from airflow.sdk import get_current_context

        if "bigquery" not in TARGETS:
            raise AirflowSkipException("bigquery not in WAREHOUSE_TARGETS")
        from psa.config import get_settings
        from psa.load.bigquery_loader import load_range

        res = load_range(get_settings(), changed_only=True, run_id=get_current_context()["run_id"])
        return {"partitions_loaded": sum(1 for r in res if not r.skipped)}

    reconcile(load_duckdb())
    load_bigquery()


warehouse_load()
