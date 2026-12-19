"""Shared DAG settings: assets, default args, failure alerts. Not a DAG file."""

from __future__ import annotations

import os
from datetime import timedelta
from typing import Any
from urllib.parse import quote

from airflow.sdk import Asset
from airflow.timetables.interval import CronDataIntervalTimetable

from psa.orchestration import default_start_date

PROZORRO_BRONZE = Asset("bronze://prozorro/tenders")
NBU_BRONZE = Asset("bronze://nbu/fx_rates")
WAREHOUSE_RAW = Asset("warehouse://psa/raw")
WAREHOUSE_MARTS = Asset("warehouse://psa/marts")

START_DATE = default_start_date(os.environ.get("PSA_DAG_START_DATE"))

# Airflow 3 maps cron strings such as "@daily" to CronTriggerTimetable
# ([scheduler] create_cron_data_intervals = False), whose data interval is empty
# (start == end == logical date). Tasks here read [data_interval_start, data_interval_end), so the
# daily DAGs use an explicit interval timetable: the run for day D covers D 00:00 .. D+1 00:00 UTC
# and starts after the day is over. Found on the first catchup run (ADR-0008).
DAILY = CronDataIntervalTimetable("0 0 * * *", timezone="UTC")


def _log_url(ti: Any) -> str | None:
    url = getattr(ti, "log_url", None)
    if url:
        return str(url)
    base = os.environ.get("AIRFLOW__API__BASE_URL")
    if not base:
        return None
    return f"{base}/dags/{ti.dag_id}/runs/{quote(ti.run_id, safe='')}/tasks/{ti.task_id}"


def on_failure(context: Any) -> None:
    """Telegram alert (or a log line without TELEGRAM_* settings) for a failed task try."""
    from psa.config import get_settings
    from psa.ops.alerts import TaskFailure, send

    ti = context["ti"]
    exc = context.get("exception")
    failure = TaskFailure(
        dag_id=ti.dag_id,
        task_id=ti.task_id,
        run_id=ti.run_id,
        try_number=int(getattr(ti, "try_number", 0) or 0),
        max_tries=int(getattr(ti, "max_tries", 0) or 0) + 1,
        log_url=_log_url(ti),
        exception=f"{type(exc).__name__}: {exc}" if exc else None,
    )
    send(get_settings(), failure.render())


DEFAULT_ARGS: dict[str, Any] = {
    "owner": "data-engineering",
    "retries": 3,
    "retry_delay": timedelta(minutes=2),
    "retry_exponential_backoff": True,
    "max_retry_delay": timedelta(minutes=30),
    "execution_timeout": timedelta(hours=1),
    "on_failure_callback": on_failure,
}

# The ingestion DAGs need the network, and the scheduler runs on a laptop that sleeps through the
# 00:00 UTC run: on 2026-12-15..18 all four attempts (2, 4, 8 min apart) failed with DNS errors
# (runbook I8). Spread the retries over about 13 hours (5 min doubling to a 4 h cap, 8 retries) so
# the first retry after the machine wakes up does the work.
INGEST_DEFAULT_ARGS: dict[str, Any] = {
    **DEFAULT_ARGS,
    "retries": 8,
    "retry_delay": timedelta(minutes=5),
    "max_retry_delay": timedelta(hours=4),
}
