"""In-process fake of the Prozorro feed + detail API, built from recorded fixtures."""

from __future__ import annotations

import copy
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx

# Recorded API responses live in the repo (tests/fixtures); the fake is reused by
# tests, `scripts/build_fixture_bronze.py` and the offline demo.
FIXTURES = Path(__file__).resolve().parents[2] / "tests" / "fixtures"


def load_tender_fixtures() -> list[dict[str, Any]]:
    return [
        json.loads(p.read_text())["data"]
        for p in sorted((FIXTURES / "prozorro").glob("tender_*.json"))
    ]


def iso(ts: datetime) -> str:
    return ts.astimezone(UTC).isoformat()


class FakeProzorro:
    """Feed ordered by dateModified; each tender appears once at its latest version."""

    def __init__(self, tenders: list[dict[str, Any]], page_size: int = 4) -> None:
        self.tenders: dict[str, dict[str, Any]] = {t["id"]: copy.deepcopy(t) for t in tenders}
        self.page_size = page_size
        self.calls: list[str] = []
        self.missing: set[str] = set()  # ids that return 404 on detail
        self._cursors: dict[str, int] = {}

    def modify(self, tender_id: str, new_ts: datetime, **changes: Any) -> None:
        """Simulate a new version: tender moves forward in the feed."""
        t = self.tenders[tender_id]
        t["dateModified"] = iso(new_ts)
        t.update(changes)

    def _feed(self) -> list[dict[str, Any]]:
        return sorted(
            self.tenders.values(), key=lambda t: datetime.fromisoformat(t["dateModified"])
        )

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.calls.append(str(request.url))
        path = request.url.path
        if path.endswith("/tenders"):
            return self._page(request)
        tid = path.rsplit("/", 1)[-1]
        if tid in self.missing or tid not in self.tenders:
            return httpx.Response(404, json={"status": "error"})
        return httpx.Response(200, json={"data": self.tenders[tid]})

    def _page(self, request: httpx.Request) -> httpx.Response:
        feed = self._feed()
        offset = request.url.params.get("offset", "0")
        limit = min(int(request.url.params.get("limit", "100")), self.page_size)
        if offset in self._cursors:
            start = self._cursors[offset]
        else:
            ts = float(offset)
            start = next(
                (
                    i
                    for i, t in enumerate(feed)
                    if datetime.fromisoformat(t["dateModified"]).timestamp() >= ts
                ),
                len(feed),
            )
        chunk = feed[start : start + limit]
        nxt_idx = start + len(chunk)
        last_ts = (
            datetime.fromisoformat(chunk[-1]["dateModified"]).timestamp()
            if chunk
            else float(offset.split(".")[0])
            if "." in offset or offset.replace(".", "").isdigit()
            else 0.0
        )
        cursor = f"{last_ts:.3f}.1.cursor{nxt_idx}"
        self._cursors[cursor] = nxt_idx
        opt = [f for f in request.url.params.get("opt_fields", "").split(",") if f]
        data = [
            {"id": t["id"], "dateModified": t["dateModified"], **{f: t.get(f) for f in opt}}
            for t in chunk
        ]
        return httpx.Response(200, json={"data": data, "next_page": {"offset": cursor}})

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.handler)
