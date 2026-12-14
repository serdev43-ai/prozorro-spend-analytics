"""Airflow-independent helpers used by the DAGs (kept here so they are unit-tested in CI).

Tasks derive their window from the run's data interval, never from "now": re-running a day yields
the same window, which together with union-then-truncate bronze writes makes reruns idempotent.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import UTC, date, datetime, timedelta
from typing import Any

from psa.pipeline import IngestResult, day_bounds, iter_days


class WindowCheckFailed(RuntimeError):
    """Raised by the validation task; fails the Airflow task."""


def _as_date(v: Any) -> date | None:
    if v in (None, ""):
        return None
    if isinstance(v, datetime):
        return v.astimezone(UTC).date()
    if isinstance(v, date):
        return v
    return date.fromisoformat(str(v))


def resolve_windows(
    interval_start: datetime | None,
    interval_end: datetime | None,
    params: Mapping[str, Any] | None = None,
) -> list[tuple[datetime, datetime]]:
    """Daily UTC windows to ingest.

    Scheduled/catchup runs: exactly the data interval. Manual runs with `start`/`end` params
    (end exclusive) override it and are split into days, so a ranged manual run writes the same
    partitions as the equivalent scheduled runs would. Airflow 3 manual runs have no logical date
    and hence no data interval: they must pass the params.
    """
    params = params or {}
    p_start, p_end = _as_date(params.get("start")), _as_date(params.get("end"))
    if p_start or p_end:
        if not (p_start and p_end) or p_end <= p_start:
            raise ValueError("params start and end must both be set and end > start")
        return [day_bounds(d0, d1) for d0, d1 in iter_days(p_start, p_end)]
    if interval_start is None or interval_end is None:
        raise ValueError("run has no data interval: pass params start and end (end exclusive)")
    s, e = interval_start.astimezone(UTC), interval_end.astimezone(UTC)
    if e <= s:
        raise ValueError(f"empty data interval {s}..{e}")
    return [(s, e)]


def window_run_id(airflow_run_id: str, ws: datetime, n_windows: int, try_number: int = 1) -> str:
    """Run id of one window attempt. Ranged runs get the day; retries get the attempt, so a retry's
    run record does not overwrite the attempt that did the work (seen 2026-12-14: attempt 2 of a
    killed task found all 44 versions known and its 0-row record replaced the 44-row one)."""
    rid = airflow_run_id if n_windows == 1 else f"{airflow_run_id}__{ws.date().isoformat()}"
    return rid if try_number <= 1 else f"{rid}__try{try_number}"


def summarize(result: IngestResult) -> dict[str, Any]:
    """Small, JSON-serialisable summary for XCom."""
    r = result.run
    return {
        "run_id": r.run_id,
        "source": r.source,
        "window_start": r.window_start.isoformat(),
        "window_end": r.window_end.isoformat(),
        "status": r.status,
        "details_fetched": r.details_fetched,
        "rows_written": r.rows_written,
        "quarantined": r.quarantined,
        "drift_new_fields": r.drift_new_fields,
        "partitions": {
            p.partition.isoformat(): {"rows": p.rows_after, "sha256": p.sha256[:16]}
            for p in result.partitions
        },
    }


def check_windows(summaries: list[dict[str, Any]], max_quarantine_share: float) -> dict[str, Any]:
    """Second line of defence after the in-run threshold: fail on any non-success or over-share."""
    problems = []
    for s in summaries:
        attempted = s["details_fetched"]
        share = s["quarantined"] / attempted if attempted else 0.0
        if s["status"] != "success":
            problems.append(f"{s['run_id']}: status {s['status']}")
        elif share > max_quarantine_share:
            problems.append(f"{s['run_id']}: quarantine share {share:.2%}")
    if problems:
        raise WindowCheckFailed("; ".join(problems))
    return {
        "windows": len(summaries),
        "rows_written": sum(s["rows_written"] for s in summaries),
        "quarantined": sum(s["quarantined"] for s in summaries),
        "drift_new_fields": sum(s["drift_new_fields"] for s in summaries),
    }


def default_start_date(env_value: str | None, today: date | None = None) -> datetime:
    """DAG start date: PSA_DAG_START_DATE, else 30 days before today (stable within a day)."""
    if env_value:
        d = date.fromisoformat(env_value)
    else:
        d = (today or datetime.now(UTC).date()) - timedelta(days=30)
    return datetime(d.year, d.month, d.day, tzinfo=UTC)
