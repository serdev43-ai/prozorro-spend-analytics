"""DAG integrity. Needs Airflow: runs inside the project image via `make test-dags` (also in CI)."""

from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.dags
DAGS_DIR = Path(__file__).resolve().parents[2] / "dags"
EXPECTED = {"prozorro_ingest", "nbu_fx_ingest", "warehouse_load", "dbt_build"}


def test_dags_never_read_wall_clock_time() -> None:
    """Windows must come from the data interval; now() would make reruns non-idempotent."""
    pattern = re.compile(r"\b(now|utcnow|today)\s*\(")
    offenders = [
        f"{f.name}:{i}"
        for f in DAGS_DIR.glob("*.py")
        for i, line in enumerate(f.read_text().splitlines(), 1)
        if pattern.search(line)
    ]
    assert offenders == []


@pytest.fixture(scope="module")
def dagbag():  # type: ignore[no-untyped-def]
    pytest.importorskip("airflow")
    from airflow.dag_processing.dagbag import DagBag

    # Airflow puts the dags folder on sys.path at runtime; DAG files import `_common` from it.
    sys.path.insert(0, str(DAGS_DIR))

    return DagBag(dag_folder=str(DAGS_DIR))  # examples are off via AIRFLOW__CORE__LOAD_EXAMPLES


def test_no_import_errors(dagbag) -> None:  # type: ignore[no-untyped-def]
    assert dagbag.import_errors == {}
    assert set(dagbag.dag_ids) == EXPECTED


def test_every_task_alerts_and_retries(dagbag) -> None:  # type: ignore[no-untyped-def]
    for dag in dagbag.dags.values():
        assert dag.max_active_runs == 1, dag.dag_id
        for t in dag.tasks:
            assert t.on_failure_callback, f"{dag.dag_id}.{t.task_id}"
            assert t.execution_timeout is not None, f"{dag.dag_id}.{t.task_id}"


@pytest.mark.parametrize("dag_id", ["prozorro_ingest", "nbu_fx_ingest"])
def test_ingestion_dags_catch_up_daily(dagbag, dag_id: str) -> None:  # type: ignore[no-untyped-def]
    dag = dagbag.dags[dag_id]
    assert dag.catchup is True
    assert dag.default_args["retry_exponential_backoff"]
    # Retries must outlast a night with the laptop asleep (runbook I8): the shortest possible
    # exponential schedule, delay * 2**(n-1) capped at max_retry_delay, spans at least 12 hours.
    args = dag.default_args
    span = sum(
        (min(args["retry_delay"] * 2**n, args["max_retry_delay"]) for n in range(args["retries"])),
        start=args["retry_delay"] * 0,
    )
    assert span.total_seconds() >= 12 * 3600, span
    # A daily run must cover a whole day: Airflow 3's default cron timetable has an empty interval.
    from datetime import UTC, datetime

    info = dag.timetable.infer_manual_data_interval(run_after=datetime(2026, 12, 11, tzinfo=UTC))
    assert (info.end - info.start).days == 1


def test_pools_enforce_politeness_and_single_writer(dagbag) -> None:  # type: ignore[no-untyped-def]
    assert dagbag.dags["prozorro_ingest"].get_task("ingest_window").pool == "prozorro_api"
    writers = {
        ("warehouse_load", "load_duckdb"),
        ("warehouse_load", "reconcile"),
        ("dbt_build", "dbt_source_freshness"),
        ("dbt_build", "dbt_build"),
        ("dbt_build", "ingest_artifacts"),
        ("dbt_build", "notify_success"),
        ("warehouse_load", "load_bigquery"),
        ("dbt_build", "check_freshness"),
    }
    for dag_id, task_id in writers:
        assert dagbag.dags[dag_id].get_task(task_id).pool == "duckdb_writer", task_id


def test_assets_chain_ingestion_to_dbt(dagbag) -> None:  # type: ignore[no-untyped-def]
    outlets = {
        t.task_id: {a.uri for a in t.outlets}
        for dag in dagbag.dags.values()
        for t in dag.tasks
        if t.outlets
    }
    assert outlets["validate_drift"] == {"bronze://prozorro/tenders"}
    assert outlets["ingest_rates"] == {"bronze://nbu/fx_rates"}
    assert outlets["reconcile"] == {"warehouse://psa/raw"}
    assert outlets["notify_success"] == {"warehouse://psa/marts"}


def test_params_allow_ranged_manual_runs(dagbag) -> None:  # type: ignore[no-untyped-def]
    params = dagbag.dags["prozorro_ingest"].params
    assert {"start", "end", "max_tenders", "sample_pct"} <= set(params.keys())
