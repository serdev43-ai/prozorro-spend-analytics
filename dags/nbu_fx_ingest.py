"""Daily NBU official FX rates into bronze; bronze is the cache, complete days are not refetched."""

from __future__ import annotations

from typing import Any

from airflow.sdk import dag, task

from _common import DAILY, INGEST_DEFAULT_ARGS, NBU_BRONZE, START_DATE


@dag(
    dag_id="nbu_fx_ingest",
    schedule=DAILY,
    start_date=START_DATE,
    catchup=True,
    max_active_runs=1,
    default_args=INGEST_DEFAULT_ARGS,
    tags=["ingestion", "nbu"],
    doc_md=__doc__,
)
def nbu_fx_ingest() -> None:
    @task(outlets=[NBU_BRONZE])
    def ingest_rates(**context: Any) -> dict[str, Any]:
        from psa.config import get_settings
        from psa.orchestration import resolve_windows, summarize, window_run_id
        from psa.pipeline import ingest_nbu

        ((ws, we),) = resolve_windows(
            context.get("data_interval_start"), context.get("data_interval_end")
        )
        run_id = window_run_id(context["run_id"], ws, 1, context["ti"].try_number)
        return summarize(ingest_nbu(get_settings(), ws.date(), we.date(), run_id=run_id))

    ingest_rates()


nbu_fx_ingest()
