"""Walk the Prozorro change feed for a time window.

Verified behaviour (docs/sources.md, 2026-12-13):
- `offset` accepts an epoch float or ISO timestamp; `next_page.offset` looks like
  `<epoch>.<n>.<hash>` where the epoch is the server-side "public modified" time.
- The feed is ordered by that server time, not strictly by `dateModified` (we observed up to
  ~1.4 s of inversion inside a page). So we start a little before the window, keep walking a
  grace period past its end, and filter each item by its own `dateModified`.
- Each tender appears once, at its latest version: past windows return fewer versions than
  were visible live (see ADR-002).
- At the head of the feed `data` is empty and `next_page` is still present.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from psa.logging import get_logger
from psa.sources.prozorro.client import ProzorroClient

log = get_logger(__name__)
DEFAULT_GRACE = timedelta(minutes=2)


@dataclass(frozen=True)
class FeedItem:
    id: str
    date_modified: datetime  # UTC
    fields: dict[str, Any] = field(default_factory=dict, compare=False, hash=False)


@dataclass
class FeedStats:
    pages: int = 0
    list_items: int = 0
    in_window: int = 0
    duplicates: int = 0
    stuck_cursor: bool = False
    reached_head: bool = False
    method_types: Counter[str] = field(default_factory=Counter)


def to_utc(ts: str) -> datetime:
    dt = datetime.fromisoformat(ts)
    if dt.tzinfo is None:  # never seen in practice; treat as UTC rather than guessing Kyiv time
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def offset_epoch(offset: str | float) -> float:
    """`1796860994.452.1.<hash>` -> 1796860994.452 (the server time of the cursor)."""
    if isinstance(offset, int | float):
        return float(offset)
    parts = str(offset).split(".")
    try:
        return float(f"{parts[0]}.{parts[1]}") if len(parts) > 1 else float(parts[0])
    except ValueError:
        return to_utc(str(offset)).timestamp()


def iter_changes(
    client: ProzorroClient,
    window_start: datetime,
    window_end: datetime,
    *,
    page_limit: int = 1000,
    opt_fields: str = "",
    grace: timedelta = DEFAULT_GRACE,
    stats: FeedStats | None = None,
    duplicate_pages: bool = False,
) -> Iterator[FeedItem]:
    """Yield feed items with window_start <= dateModified < window_end (UTC), each id once."""
    stats = stats if stats is not None else FeedStats()
    offset: str | float = (window_start - grace).timestamp()
    stop_at = (window_end + grace).timestamp()
    seen_offsets: set[str] = set()
    seen_ids: set[str] = set()

    while True:
        page = client.feed_page(offset, page_limit, opt_fields)
        pages = [page, page] if duplicate_pages else [page]  # fault drill: duplicated pages
        for p in pages:
            stats.pages += 1
            for raw in p.get("data", []):
                stats.list_items += 1
                dm = to_utc(raw["dateModified"])
                if not (window_start <= dm < window_end):
                    continue
                if raw["id"] in seen_ids:
                    stats.duplicates += 1
                    continue
                seen_ids.add(raw["id"])
                stats.in_window += 1
                stats.method_types[raw.get("procurementMethodType", "?")] += 1
                extra = {k: v for k, v in raw.items() if k not in {"id", "dateModified"}}
                yield FeedItem(raw["id"], dm, extra)

        if not page.get("data"):
            stats.reached_head = True
            log.info("feed_head_reached", offset=str(offset))
            return
        nxt = page.get("next_page", {}).get("offset")
        if nxt is None or str(nxt) in seen_offsets or str(nxt) == str(offset):
            stats.stuck_cursor = True
            log.warning("feed_cursor_stuck", offset=str(offset), next_offset=str(nxt))
            return
        seen_offsets.add(str(nxt))
        last_dm = to_utc(page["data"][-1]["dateModified"]).timestamp()
        if offset_epoch(nxt) >= stop_at or last_dm >= stop_at:
            return
        offset = nxt
