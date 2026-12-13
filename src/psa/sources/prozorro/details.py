"""Select which feed items need a detail fetch, then fetch them politely."""

from __future__ import annotations

import hashlib
from collections.abc import Iterable, Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from psa.logging import get_logger
from psa.sources.faults import InjectedCrash
from psa.sources.prozorro.client import ProzorroClient
from psa.sources.prozorro.feed import FeedItem

log = get_logger(__name__)


@dataclass
class DetailStats:
    selected: int = 0
    skipped_known: int = 0
    skipped_filter: int = 0
    skipped_sample: int = 0
    skipped_cap: int = 0
    fetched: int = 0
    not_found: int = 0


@dataclass(frozen=True)
class FetchedTender:
    item: FeedItem
    http_status: int
    source_url: str
    doc: dict[str, Any]


def in_sample(tender_id: str, sample_pct: float) -> bool:
    """Deterministic sample by tender id: a sampled tender keeps all its versions."""
    if sample_pct >= 100:
        return True
    bucket = int(hashlib.sha256(tender_id.encode()).hexdigest()[:8], 16) % 10_000
    return bucket < sample_pct * 100


def version_key(tender_id: str, date_modified: datetime) -> tuple[str, str]:
    return tender_id, date_modified.isoformat()


def select(
    items: Iterable[FeedItem],
    *,
    known: set[tuple[str, str]],
    method_types: set[str],
    sample_pct: float,
    max_tenders: int | None,
    stats: DetailStats,
) -> Iterator[FeedItem]:
    """Filter -> sample -> skip versions already in bronze -> cap."""
    for item in items:
        mtype = item.fields.get("procurementMethodType")
        if method_types and mtype not in method_types:
            stats.skipped_filter += 1
            continue
        if not in_sample(item.id, sample_pct):
            stats.skipped_sample += 1
            continue
        if version_key(item.id, item.date_modified) in known:
            stats.skipped_known += 1  # identical version already stored: no re-download
            continue
        if max_tenders is not None and stats.selected >= max_tenders:
            stats.skipped_cap += 1
            continue
        stats.selected += 1
        yield item


def fetch_details(
    client: ProzorroClient,
    items: Iterable[FeedItem],
    *,
    stats: DetailStats,
    workers: int = 1,
    kill_after_n: int = 0,
) -> Iterator[FetchedTender]:
    def one(item: FeedItem) -> FetchedTender | None:
        status, doc, url = client.tender(item.id)
        if doc is None:
            return FetchedTender(item, status, url, {})
        return FetchedTender(item, status, url, doc)

    def results() -> Iterator[FetchedTender | None]:
        if workers <= 1:
            for it in items:
                yield one(it)
        else:
            with ThreadPoolExecutor(max_workers=workers) as pool:
                yield from pool.map(one, items)

    for res in results():
        if res is None:
            continue
        if res.http_status == 404:
            stats.not_found += 1  # removed/hidden tender: counted, non-fatal
            log.info("tender_404", tender_id=res.item.id)
            continue
        stats.fetched += 1
        if kill_after_n and stats.fetched >= kill_after_n:
            raise InjectedCrash(f"FAULT_KILL_AFTER_N={kill_after_n} reached")
        yield res
