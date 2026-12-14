"""dbt after every warehouse load: deps → source freshness → build (models, tests, snapshots) →
store run_results in ops.dbt_runs → success summary and a freshness alert with the lag in hours.
Error-level test failures skip downstream models inside `dbt build` (the circuit breaker) and fail
this DAG, which alerts.

BashOperator rather than astronomer-cosmos: one task per dbt command keeps the image small and the
logs identical to a local `dbt build`; cosmos (a task per model) is the alternative (ADR-0008).
"""

from __future__ import annotations

import os
from typing import Any

from airflow.providers.standard.operators.bash import BashOperator
from airflow.sdk import dag, task

from _common import DEFAULT_ARGS, WAREHOUSE_MARTS, WAREHOUSE_RAW

DBT = 'cd "$DBT_PROJECT_DIR" && "$DBT_BIN"'
TARGET = os.environ.get("DBT_TARGET", "dev")
KEY_MARTS = ["fct_tenders", "fct_contracts", "dim_buyer", "dim_supplier", "agg_hhi_cpv_year"]


@dag(
    dag_id="dbt_build",
    schedule=[WAREHOUSE_RAW],
    start_date=None,
    catchup=False,
    max_active_runs=1,
    default_args={**DEFAULT_ARGS, "retries": 1},
    tags=["dbt"],
    doc_md=__doc__,
)
def dbt_build() -> None:
    deps = BashOperator(
        task_id="dbt_deps",
        bash_command=f'{DBT} deps --quiet && ls "$DBT_PROJECT_DIR/dbt_packages"',
    )
    freshness = BashOperator(
        task_id="dbt_source_freshness",
        bash_command=f"{DBT} source freshness --target {TARGET}",
        pool="duckdb_writer",  # opens the DuckDB file: failed on the lock outside the pool
    )
    build = BashOperator(
        task_id="dbt_build",
        bash_command=f"{DBT} build --target {TARGET}",
        pool="duckdb_writer",
    )

    # Every task that opens the DuckDB file shares the 1-slot pool: DuckDB lets one process write,
    # and a reader in another process also fails while the write lock is held.
    @task(pool="duckdb_writer", trigger_rule="all_done", retries=2)
    def ingest_artifacts() -> dict[str, Any]:
        from pathlib import Path

        from psa.config import get_settings
        from psa.load.duckdb_loader import connect
        from psa.ops.dbt_artifacts import ingest_run_results

        path = Path(os.environ["DBT_PROJECT_DIR"]) / "target" / "run_results.json"
        with connect(get_settings().duckdb_path) as con:
            return {"rows": ingest_run_results(con, path)}

    @task(pool="duckdb_writer", outlets=[WAREHOUSE_MARTS], retries=2)
    def notify_success(**context: Any) -> dict[str, int]:
        import duckdb

        from psa.config import get_settings
        from psa.ops.alerts import render_success, send

        s = get_settings()
        with duckdb.connect(str(s.duckdb_path), read_only=True) as con:
            counts = {
                t: int(con.execute(f"select count(*) from marts.{t}").fetchall()[0][0])
                for t in KEY_MARTS
            }
        send(s, render_success("dbt_build", context["run_id"], counts))
        return counts

    @task(pool="duckdb_writer", retries=2)
    def check_freshness() -> list[dict[str, Any]]:
        """Alert (Telegram or log) when marts.ops_freshness reports warn/error. Never fails:
        `dbt source freshness` above is the gate; this task tells a human how late, in hours."""
        import duckdb

        from psa.config import get_settings
        from psa.ops.alerts import render_freshness, send

        s = get_settings()
        with duckdb.connect(str(s.duckdb_path), read_only=True) as con:
            cur = con.execute("select * from marts.ops_freshness")
            names = [d[0] for d in cur.description]
            rows = [dict(zip(names, r, strict=True)) for r in cur.fetchall()]
        text = render_freshness(rows)
        if text:
            send(s, text)
        return [
            {k: str(r[k]) for k in ("table_name", "freshness_status", "pipeline_lag_h")}
            for r in rows
        ]

    artifacts = ingest_artifacts()
    deps >> freshness >> build >> artifacts
    # Runs only when the build succeeded (all_success over both upstreams).
    [build, artifacts] >> notify_success()
    artifacts >> check_freshness()


dbt_build()
