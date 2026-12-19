"""Daily Prozorro ingestion: change feed → details → contract → bronze, one data interval per run.

Catchup creates one run per missed day; `max_active_runs=1` and the 1-slot `prozorro_api` pool keep
the API load at one client. Manual runs may pass `start`/`end` params (end exclusive) to re-ingest a
range: "backfill by params". Idempotent: windows come from the data interval, not the wall clock.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from airflow.sdk import Param, dag, task

from _common import DAILY, INGEST_DEFAULT_ARGS, PROZORRO_BRONZE, START_DATE


@dag(
    dag_id="prozorro_ingest",
    schedule=DAILY,
    start_date=START_DATE,
    catchup=True,
    max_active_runs=1,
    default_args=INGEST_DEFAULT_ARGS,
    params={
        "start": Param(
            None, type=["null", "string"], format="date", description="Override, YYYY-MM-DD"
        ),
        "end": Param(None, type=["null", "string"], format="date", description="Exclusive end"),
        "max_tenders": Param(None, type=["null", "integer"], minimum=1),
        "sample_pct": Param(None, type=["null", "number"], minimum=0, maximum=100),
    },
    tags=["ingestion", "prozorro"],
    doc_md=__doc__,
)
def prozorro_ingest() -> None:
    @task(pool="prozorro_api", execution_timeout=timedelta(hours=2))
    def ingest_window(**context: Any) -> list[dict[str, Any]]:
        from psa.config import get_settings
        from psa.orchestration import resolve_windows, summarize, window_run_id
        from psa.pipeline import ingest_prozorro

        params = context["params"]
        windows = resolve_windows(
            context.get("data_interval_start"), context.get("data_interval_end"), params
        )
        out = []
        for ws, we in windows:
            result = ingest_prozorro(
                get_settings(),
                ws,
                we,
                run_id=window_run_id(context["run_id"], ws, len(windows), context["ti"].try_number),
                max_tenders=params.get("max_tenders"),
                sample_pct=params.get("sample_pct"),
            )
            out.append(summarize(result))
        return out

    @task(outlets=[PROZORRO_BRONZE], retries=0)
    def validate_drift(summaries: list[dict[str, Any]]) -> dict[str, Any]:
        from psa.config import get_settings
        from psa.orchestration import check_windows

        return check_windows(summaries, get_settings().quarantine_max_share)

    validate_drift(ingest_window())


prozorro_ingest()
