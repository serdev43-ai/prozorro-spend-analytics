from datetime import UTC, datetime, timedelta

import httpx
import pytest

from psa.sources.faults import FaultConfig
from psa.sources.prozorro.client import ProzorroClient
from psa.sources.prozorro.feed import FeedStats, iter_changes, offset_epoch, to_utc
from psa.testing import FakeProzorro, iso, load_tender_fixtures

pytestmark = pytest.mark.unit
W0 = datetime(2026, 12, 10, tzinfo=UTC)
W1 = W0 + timedelta(days=1)


def client_for(transport: httpx.BaseTransport) -> ProzorroClient:
    return ProzorroClient(
        "https://api.test/api/2.5",
        rps=1000,
        user_agent="t",
        transport=transport,
        sleep=lambda s: None,
        faults=FaultConfig(),
    )


def fake_with_times(times: list[datetime]) -> FakeProzorro:
    tenders = load_tender_fixtures()[: len(times)]
    for t, ts in zip(tenders, times, strict=True):
        t["dateModified"] = iso(ts)
    return FakeProzorro(tenders, page_size=3)


def test_offset_epoch_parsing() -> None:
    assert offset_epoch("1796860994.452.1.290e34b2") == pytest.approx(1796860994.452)
    assert offset_epoch(1796860800.0) == 1796860800.0
    assert to_utc("2026-12-10T02:01:40.977348+02:00") == datetime(
        2026, 12, 10, 0, 1, 40, 977348, tzinfo=UTC
    )


def test_stops_exactly_at_window_end() -> None:
    times = [
        W0 - timedelta(minutes=5),
        W0,
        W0 + timedelta(hours=3),
        W1 - timedelta(microseconds=1),
        W1,
        W1 + timedelta(hours=1),
        W1 + timedelta(hours=5),
    ]
    fake = fake_with_times(times)
    stats = FeedStats()
    items = list(iter_changes(client_for(fake.transport()), W0, W1, page_limit=3, stats=stats))
    assert [i.date_modified for i in items] == times[1:4]
    assert stats.pages <= 3  # did not walk to the head


def test_reaches_head_on_empty_page() -> None:
    fake = fake_with_times([W0 + timedelta(hours=1), W0 + timedelta(hours=2)])
    stats = FeedStats()
    items = list(iter_changes(client_for(fake.transport()), W0, W1, page_limit=3, stats=stats))
    assert len(items) == 2
    assert stats.reached_head


def test_detects_stuck_cursor() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        data = [{"id": "a" * 32, "dateModified": iso(W0 + timedelta(hours=1))}]
        return httpx.Response(
            200, json={"data": data, "next_page": {"offset": "1796860994.1.1.same"}}
        )

    stats = FeedStats()
    items = list(iter_changes(client_for(httpx.MockTransport(handler)), W0, W1, stats=stats))
    assert len(items) == 1
    assert stats.stuck_cursor


def test_duplicate_pages_are_deduplicated() -> None:
    fake = fake_with_times([W0 + timedelta(hours=h) for h in range(1, 6)])
    stats = FeedStats()
    items = list(
        iter_changes(
            client_for(fake.transport()), W0, W1, page_limit=3, stats=stats, duplicate_pages=True
        )
    )
    assert len(items) == 5
    assert len({i.id for i in items}) == 5
    assert stats.duplicates == 5


def test_slightly_out_of_order_items_inside_grace_are_kept() -> None:
    # The live feed is ordered by server time; dateModified may lag by ~1 s (docs/sources.md).
    def handler(request: httpx.Request) -> httpx.Response:
        if "cursor2" in str(request.url):
            return httpx.Response(200, json={"data": [], "next_page": {"offset": "1.1.end"}})
        data = [
            {"id": "b" * 32, "dateModified": iso(W1 + timedelta(seconds=1))},
            {"id": "c" * 32, "dateModified": iso(W1 - timedelta(milliseconds=300))},
        ]
        return httpx.Response(
            200, json={"data": data, "next_page": {"offset": f"{W1.timestamp() + 1:.3f}.1.cursor2"}}
        )

    items = list(iter_changes(client_for(httpx.MockTransport(handler)), W0, W1))
    assert [i.id for i in items] == ["c" * 32]
