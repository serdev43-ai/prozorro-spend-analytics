"""End-to-end ingestion against an in-process fake API built from recorded fixtures."""

import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import httpx
import pyarrow.parquet as pq
import pytest

from psa.bronze.manifest import sha256_file
from psa.config import Settings
from psa.contracts.validate import QuarantineThresholdExceeded
from psa.pipeline import ingest_nbu, ingest_prozorro
from psa.sources.faults import FaultConfig, InjectedCrash
from psa.sources.nbu.client import NbuClient
from psa.sources.prozorro.client import ProzorroClient
from psa.testing import FIXTURES, FakeProzorro, iso, load_tender_fixtures

pytestmark = pytest.mark.integration
D0 = datetime(2026, 12, 10, tzinfo=UTC)
D1 = D0 + timedelta(days=1)


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(_env_file=None, data_dir=tmp_path / "data", prozorro_sample_pct=100)


@pytest.fixture
def fake() -> FakeProzorro:
    tenders = load_tender_fixtures()
    for i, t in enumerate(tenders):
        t["dateModified"] = iso(D0 + timedelta(hours=1, minutes=37 * i))
    return FakeProzorro(tenders, page_size=5)


def client(fake: FakeProzorro) -> ProzorroClient:
    return ProzorroClient(
        "https://api.test/api/2.5",
        rps=1000,
        user_agent="t",
        transport=fake.transport(),
        sleep=lambda s: None,
        faults=FaultConfig(),
    )


def read_dir(path: Path, columns: list[str] | None = None) -> list[dict]:  # type: ignore[type-arg]
    # Files already carry the partition column; disable hive inference from directory names.
    return pq.read_table(path, columns=columns, partitioning=None).to_pylist()


def bronze_hashes(settings: Settings) -> dict[str, str]:
    root = settings.bronze_dir / "prozorro" / "tenders"
    return {str(p.relative_to(root)): sha256_file(p) for p in sorted(root.rglob("part-*.parquet"))}


def test_ingest_window_then_rerun_is_noop(settings: Settings, fake: FakeProzorro) -> None:
    res = ingest_prozorro(settings, D0, D1, run_id="run-1", client=client(fake))
    assert res.run.status == "success"
    assert res.run.details_fetched == len(fake.tenders)
    assert res.run.rows_written == len(fake.tenders)
    before = bronze_hashes(settings)

    detail_calls = sum("/tenders/" in c for c in fake.calls)
    res2 = ingest_prozorro(settings, D0, D1, run_id="run-2", client=client(fake))
    assert res2.run.details_fetched == 0  # identical versions are not re-downloaded
    assert sum("/tenders/" in c for c in fake.calls) == detail_calls
    assert bronze_hashes(settings) == before

    runs = list((settings.ops_dir / "ingest_runs").glob("*.parquet"))
    assert len(runs) == 2


def test_late_update_and_refetch_keep_history(settings: Settings, fake: FakeProzorro) -> None:
    ingest_prozorro(settings, D0, D1, run_id="live-d0", client=client(fake))
    tid = next(iter(fake.tenders))
    fake.modify(tid, D1 + timedelta(hours=2), status="complete")
    # live run for the next day captures version 2
    ingest_prozorro(settings, D1, D1 + timedelta(days=1), run_id="live-d1", client=client(fake))
    # backfill of day 0: the feed no longer shows tid on day 0, history must survive
    ingest_prozorro(settings, D0, D1, run_id="backfill-d0", client=client(fake))
    root = settings.bronze_dir / "prozorro" / "tenders"
    rows = read_dir(root, ["tender_id", "status"])
    versions = [r["status"] for r in rows if r["tender_id"] == tid]
    assert len(versions) == 2 and "complete" in versions
    assert (root / "modified_date=2026-12-11").exists()


def test_404_is_counted_and_skipped(settings: Settings, fake: FakeProzorro) -> None:
    gone = next(iter(fake.tenders))
    fake.missing.add(gone)
    res = ingest_prozorro(settings, D0, D1, client=client(fake))
    assert res.run.details_404 == 1
    assert res.run.rows_written == len(fake.tenders) - 1


def test_max_tenders_cap(settings: Settings, fake: FakeProzorro) -> None:
    res = ingest_prozorro(settings, D0, D1, max_tenders=3, client=client(fake))
    assert res.run.details_fetched == 3


def test_quarantine_threshold_fails_the_batch(
    settings: Settings, fake: FakeProzorro, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("FAULT_DRIFT_RATE", "0.5")
    with pytest.raises(QuarantineThresholdExceeded):
        ingest_prozorro(settings, D0, D1, run_id="drift", client=client(fake))
    assert not (settings.bronze_dir / "prozorro").exists()  # nothing published
    assert list((settings.quarantine_dir / "prozorro").rglob("*.parquet"))
    drift = read_dir(settings.ops_dir / "schema_drift_log")
    assert {"procurementMethodTypeRenamed"} <= {d["json_path"] for d in drift}
    run = read_dir(settings.ops_dir / "ingest_runs")[0]
    assert run["status"] == "failed" and run["quarantined"] > 0


def test_crash_mid_window_then_rerun_matches_clean_run(
    settings: Settings, fake: FakeProzorro, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("FAULT_KILL_AFTER_N", "4")
    with pytest.raises(InjectedCrash):
        ingest_prozorro(settings, D0, D1, client=client(fake))
    monkeypatch.delenv("FAULT_KILL_AFTER_N")
    ingest_prozorro(settings, D0, D1, client=client(fake))
    clean = Settings(_env_file=None, data_dir=tmp_path / "clean", prozorro_sample_pct=100)
    ingest_prozorro(clean, D0, D1, client=client(fake))
    cols = ["tender_id", "date_modified", "_payload_sha256"]
    got = read_dir(settings.bronze_dir / "prozorro" / "tenders", cols)
    want = read_dir(clean.bronze_dir / "prozorro" / "tenders", cols)
    assert sorted(map(str, got)) == sorted(map(str, want))


def test_nbu_ingest_from_fixture_and_cache(settings: Settings) -> None:
    payload = json.loads((FIXTURES / "nbu" / "exchange_site_20261101_20261212.json").read_text())
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        return httpx.Response(200, json=payload)

    nbu = NbuClient(
        "https://bank.test",
        rps=1000,
        user_agent="t",
        transport=httpx.MockTransport(handler),
        sleep=lambda s: None,
        faults=FaultConfig(),
    )
    res = ingest_nbu(settings, date(2026, 12, 1), date(2026, 12, 13), client=nbu)
    assert len(res.partitions) == 12  # weekends included
    assert res.run.rows_written == 24  # USD + EUR per day
    res2 = ingest_nbu(settings, date(2026, 12, 1), date(2026, 12, 13), client=nbu)
    assert len(calls) == 1 and res2.run.rows_written == 0
    t = read_dir(settings.bronze_dir / "nbu" / "fx_rates")
    usd = [r for r in t if r["currency_code"] == "USD" and r["rate_date"] == date(2026, 12, 6)][0]
    assert str(usd["rate_uah"]).startswith("45.")


def test_http_storm_is_survived_with_identical_bronze(
    settings: Settings, fake: FakeProzorro, tmp_path: Path
) -> None:
    """Drill a: 429/5xx/timeouts on ~35 % of requests → retries, and the same bronze content."""
    storm = ProzorroClient(
        "https://api.test/api/2.5",
        rps=1000,
        user_agent="t",
        transport=fake.transport(),
        sleep=lambda s: None,
        faults=FaultConfig(http_429_rate=0.15, http_500_rate=0.1, timeout_rate=0.1, seed=11),
        max_retries=8,
        breaker_threshold=50,
    )
    res = ingest_prozorro(settings, D0, D1, run_id="storm", client=storm)
    assert res.run.http_retries > 0
    clean = Settings(_env_file=None, data_dir=tmp_path / "clean", prozorro_sample_pct=100)
    ingest_prozorro(clean, D0, D1, run_id="storm", client=client(fake))
    # File bytes differ only by _ingested_at; content and payload hashes must match.
    cols = ["tender_id", "date_modified", "_payload_sha256", "_http_status"]
    got = read_dir(settings.bronze_dir / "prozorro" / "tenders", cols)
    want = read_dir(clean.bronze_dir / "prozorro" / "tenders", cols)
    assert sorted(map(str, got)) == sorted(map(str, want))


def test_duplicate_pages_do_not_duplicate_rows(
    settings: Settings, fake: FakeProzorro, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Drill e: every feed page served twice → one row per (tender_id, date_modified)."""
    monkeypatch.setenv("FAULT_DUPLICATE_PAGES", "1")
    ingest_prozorro(settings, D0, D1, client=client(fake))
    rows = read_dir(settings.bronze_dir / "prozorro" / "tenders", ["tender_id", "date_modified"])
    keys = [(r["tender_id"], r["date_modified"]) for r in rows]
    assert len(keys) == len(set(keys)) == len(fake.tenders)
