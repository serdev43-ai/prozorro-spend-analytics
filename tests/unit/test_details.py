from datetime import UTC, datetime

import pytest

from psa.sources.prozorro.details import DetailStats, in_sample, select, version_key
from psa.sources.prozorro.feed import FeedItem

pytestmark = pytest.mark.unit
TS = datetime(2026, 12, 10, 12, tzinfo=UTC)


def items(n: int, mtype: str = "reporting") -> list[FeedItem]:
    return [FeedItem(f"{i:032x}", TS, {"procurementMethodType": mtype}) for i in range(n)]


def test_sample_is_deterministic_and_close_to_target() -> None:
    ids = [f"{i:032x}" for i in range(20_000)]
    picked = [i for i in ids if in_sample(i, 5)]
    assert picked == [i for i in ids if in_sample(i, 5)]
    assert 0.04 < len(picked) / len(ids) < 0.06
    assert all(in_sample(i, 100) for i in ids[:10])


def test_select_filters_skips_known_and_caps() -> None:
    feed = items(5) + items(2, "aboveThreshold")
    known = {version_key(feed[0].id, TS)}
    stats = DetailStats()
    out = list(
        select(
            feed,
            known=known,
            method_types={"reporting"},
            sample_pct=100,
            max_tenders=3,
            stats=stats,
        )
    )
    assert len(out) == 3
    assert stats.skipped_known == 1
    assert stats.skipped_filter == 2
    assert stats.skipped_cap == 1
