from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import duckdb
import pytest

from psa.config import Settings
from psa.load.duckdb_loader import load_range
from psa.pipeline import ingest_prozorro
from psa.sources.faults import FaultConfig
from psa.sources.prozorro.client import ProzorroClient
from psa.testing import FakeProzorro, iso, load_tender_fixtures

pytestmark = pytest.mark.integration
D0 = datetime(2026, 12, 10, tzinfo=UTC)


@pytest.fixture
def setup(tmp_path: Path) -> tuple[Settings, FakeProzorro]:
    s = Settings(
        _env_file=None,
        data_dir=tmp_path / "d",
        duckdb_path=tmp_path / "w.duckdb",
        prozorro_sample_pct=100,
    )
    tenders = load_tender_fixtures()
    for i, t in enumerate(tenders):
        t["dateModified"] = iso(D0 + timedelta(hours=i))
    return s, FakeProzorro(tenders)


def client(fake: FakeProzorro) -> ProzorroClient:
    return ProzorroClient(
        "https://x/api/2.5",
        rps=1000,
        user_agent="t",
        transport=fake.transport(),
        sleep=lambda s: None,
        faults=FaultConfig(),
    )


def count(s: Settings, sql: str) -> int:
    with duckdb.connect(str(s.duckdb_path), read_only=True) as con:
        return int(con.execute(sql).fetchall()[0][0])


def test_load_replaces_partitions_and_skips_unchanged(setup: tuple[Settings, FakeProzorro]) -> None:
    s, fake = setup
    ingest_prozorro(s, D0, D0 + timedelta(days=2), client=client(fake))
    res = load_range(s)
    n = len(fake.tenders)
    assert sum(r.rows for r in res) == n
    assert count(s, "select count(*) from raw.prozorro_tenders") == n
    # full reload: same row count (DELETE + INSERT, no duplicates)
    load_range(s)
    assert count(s, "select count(*) from raw.prozorro_tenders") == n
    # changed_only: nothing changed -> everything skipped
    assert all(r.skipped for r in load_range(s, changed_only=True))
    # derived integer-range partition column matches BigQuery's design
    assert (
        count(s, "select min(modified_day_num) from raw.prozorro_tenders")
        == (date(2026, 12, 10) - date(2015, 1, 1)).days
    )
    # ops tables exist even without drift
    assert count(s, "select count(*) from raw.schema_drift_log") == 0
    assert count(s, "select count(*) from ops.ingest_runs") == 1


def test_changed_partition_is_reloaded(setup: tuple[Settings, FakeProzorro]) -> None:
    s, fake = setup
    ingest_prozorro(s, D0, D0 + timedelta(days=1), client=client(fake))
    load_range(s)
    tid = next(iter(fake.tenders))
    fake.modify(tid, D0 + timedelta(hours=23, minutes=59), status="complete")
    ingest_prozorro(s, D0, D0 + timedelta(days=1), client=client(fake))
    res = load_range(s, changed_only=True)
    assert [r.partition for r in res if not r.skipped] == [date(2026, 12, 10)]
    assert count(s, f"select count(*) from raw.prozorro_tenders where tender_id = '{tid}'") == 2
