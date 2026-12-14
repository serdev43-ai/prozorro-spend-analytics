from datetime import UTC, date, datetime

import pytest

from psa.orchestration import (
    WindowCheckFailed,
    check_windows,
    default_start_date,
    resolve_windows,
    window_run_id,
)

pytestmark = pytest.mark.unit
D10 = datetime(2026, 12, 10, tzinfo=UTC)
D11 = datetime(2026, 12, 11, tzinfo=UTC)


def test_scheduled_run_uses_data_interval() -> None:
    assert resolve_windows(D10, D11, {"start": None, "end": None}) == [(D10, D11)]


def test_params_override_interval_and_split_by_day() -> None:
    w = resolve_windows(D10, D11, {"start": "2026-12-01", "end": "2026-12-04"})
    assert [a.date().isoformat() for a, _ in w] == ["2026-12-01", "2026-12-02", "2026-12-03"]
    assert all((b - a).days == 1 for a, b in w)


@pytest.mark.parametrize(
    "params", [{"start": "2026-12-01"}, {"start": "2026-12-04", "end": "2026-12-01"}]
)
def test_bad_params_are_rejected(params: dict[str, str]) -> None:
    with pytest.raises(ValueError):
        resolve_windows(D10, D11, params)


def test_manual_run_without_interval_needs_params() -> None:
    w = resolve_windows(None, None, {"start": "2026-12-11", "end": "2026-12-12"})
    assert w == [(D11, datetime(2026, 12, 12, tzinfo=UTC))]
    with pytest.raises(ValueError, match="no data interval"):
        resolve_windows(None, None, {})


def test_window_run_id_unique_per_day_for_ranged_runs() -> None:
    assert window_run_id("manual__x", D10, 1) == "manual__x"
    assert window_run_id("manual__x", D10, 3) == "manual__x__2026-12-10"


def test_window_run_id_keeps_retries_apart() -> None:
    assert window_run_id("scheduled__x", D10, 1, try_number=1) == "scheduled__x"
    assert window_run_id("scheduled__x", D10, 1, try_number=2) == "scheduled__x__try2"
    assert window_run_id("manual__x", D10, 3, try_number=3) == "manual__x__2026-12-10__try3"


def summary(**kw: object) -> dict[str, object]:
    base = {"run_id": "r", "status": "success", "details_fetched": 100, "quarantined": 0,
            "rows_written": 100, "drift_new_fields": 2}  # fmt: skip
    return base | kw


def test_check_windows_passes_and_totals() -> None:
    out = check_windows([summary(), summary(quarantined=1)], 0.01)
    assert out == {"windows": 2, "rows_written": 200, "quarantined": 1, "drift_new_fields": 4}


def test_check_windows_fails_on_share_or_status() -> None:
    with pytest.raises(WindowCheckFailed, match="quarantine share"):
        check_windows([summary(quarantined=2)], 0.01)
    with pytest.raises(WindowCheckFailed, match="status failed"):
        check_windows([summary(status="failed")], 0.01)


def test_default_start_date() -> None:
    assert default_start_date("2026-12-01") == datetime(2026, 12, 1, tzinfo=UTC)
    assert default_start_date(None, today=date(2026, 12, 31)) == datetime(2026, 12, 1, tzinfo=UTC)
