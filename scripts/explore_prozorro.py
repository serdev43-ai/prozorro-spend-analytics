"""Discovery spike for the Prozorro public API (phase 2, step A).

Politely calls the real API (<= 2 req/s), prints findings as JSON and saves
pseudonymised detail fixtures to tests/fixtures/prozorro/.

Usage:
    uv run python scripts/explore_prozorro.py --days-ago 3 --count-day 2026-12-10 --details 20
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from collections import Counter
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from pseudonymise_fixtures import pseudonymise  # noqa: E402

BASE = "https://public.api.openprocurement.org/api/2.5"
UA = "prozorro-spend-analytics/0.1 (open-source portfolio pipeline; discovery spike)"
FIXTURES = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "prozorro"
WANTED_TYPES = [
    "reporting",
    "belowThreshold",
    "aboveThreshold",
    "aboveThresholdUA",
    "aboveThresholdEU",
    "negotiation",
    "negotiation.quick",
    "priceQuotation",
]


class Polite:
    def __init__(self, rps: float = 2.0) -> None:
        self.client = httpx.Client(
            base_url=BASE, headers={"User-Agent": UA}, timeout=30, follow_redirects=True
        )
        self.min_interval = 1.0 / rps
        self.last = 0.0
        self.calls = 0

    def get(self, path: str, **params: Any) -> httpx.Response:
        wait = self.min_interval - (time.monotonic() - self.last)
        if wait > 0:
            time.sleep(wait)
        self.last = time.monotonic()
        self.calls += 1
        return self.client.get(path, params=params)


def strip_documents(obj: Any) -> Any:
    """Drop bulky free-text arrays so fixtures stay small."""
    if isinstance(obj, dict):
        return {
            k: strip_documents(v)
            for k, v in obj.items()
            if k not in {"documents", "questions", "complaints"}
        }
    if isinstance(obj, list):
        return [strip_documents(v) for v in obj]
    return obj


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--days-ago", type=int, default=3)
    ap.add_argument("--count-day", type=date.fromisoformat, default=None)
    ap.add_argument("--details", type=int, default=20)
    ap.add_argument("--save", action="store_true", help="write fixtures")
    ap.add_argument("--multilot-tries", type=int, default=25)
    ap.add_argument("--skip-count", action="store_true")
    args = ap.parse_args()

    api = Polite()
    findings: dict[str, Any] = {"checked_at": datetime.now(UTC).isoformat()}
    start = datetime.now(UTC) - timedelta(days=args.days_ago)

    # 1. feed page with and without opt_fields
    r_plain = api.get("/tenders", offset=start.timestamp(), limit=100)
    r_opt = api.get(
        "/tenders",
        offset=start.timestamp(),
        limit=100,
        opt_fields="procurementMethodType,status,tenderID",
    )
    plain, opt = r_plain.json(), r_opt.json()
    findings["feed_item_keys_plain"] = sorted(plain["data"][0].keys())
    findings["feed_item_keys_opt_fields"] = sorted(opt["data"][0].keys())
    findings["next_page_offset_example"] = plain["next_page"]["offset"]
    findings["response_headers"] = {
        k: v
        for k, v in r_plain.headers.items()
        if k.lower() not in {"date", "content-length", "x-request-id"}
    }
    findings["cookies"] = list(api.client.cookies.keys())
    mods = [x["dateModified"] for x in plain["data"]]
    findings["ascending_ordered"] = mods == sorted(
        mods, key=lambda s: datetime.fromisoformat(s).timestamp()
    )
    findings["tz_offsets_seen"] = sorted({m[-6:] for m in mods})

    # 2. limit cap
    r_big = api.get("/tenders", offset=start.timestamp(), limit=5000)
    findings["limit_5000_status"] = r_big.status_code
    findings["limit_5000_items"] = len(r_big.json().get("data", [])) if r_big.is_success else None

    # 3. descending + head behaviour
    r_desc = api.get("/tenders", limit=3, descending=1)
    findings["descending_first"] = [x["dateModified"] for x in r_desc.json()["data"]]
    head = api.get("/tenders", offset=time.time() + 3600, limit=10).json()
    findings["head_page"] = {"data_len": len(head["data"]), "has_next_page": "next_page" in head}

    # 4. count of tenders modified during one UTC day (feed only, no details)
    if args.count_day and not args.skip_count:
        day_start = datetime.combine(args.count_day, datetime.min.time(), tzinfo=UTC)
        day_end = day_start + timedelta(days=1)
        offset: Any = day_start.timestamp()
        types: Counter[str] = Counter()
        pages = 0
        t0 = time.monotonic()
        done = False
        while not done:
            page = api.get(
                "/tenders",
                offset=offset,
                limit=1000,
                opt_fields="procurementMethodType,status",
            ).json()
            pages += 1
            if not page["data"]:
                break
            for item in page["data"]:
                if datetime.fromisoformat(item["dateModified"]) >= day_end:
                    done = True
                    break
                types[item.get("procurementMethodType", "?")] += 1
            offset = page["next_page"]["offset"]
        findings["day_count"] = {
            "day": args.count_day.isoformat(),
            "tenders_modified": sum(types.values()),
            "pages": pages,
            "walk_seconds": round(time.monotonic() - t0, 1),
            "by_method_type": dict(types.most_common()),
        }

    # 5. sample details across method types
    pool = api.get(
        "/tenders",
        offset=(start - timedelta(days=4)).timestamp(),
        limit=1000,
        opt_fields="procurementMethodType,status",
    ).json()["data"]
    picked: list[dict[str, Any]] = []
    seen: Counter[str] = Counter()
    for want in WANTED_TYPES:
        for item in pool:
            if item.get("procurementMethodType") == want and seen[want] < 2:
                picked.append(item)
                seen[want] += 1
    for status in ("complete", "cancelled", "unsuccessful", "active.awarded"):
        extra = [x for x in pool if x.get("status") == status and x not in picked][:1]
        picked += extra
    picked = picked[: args.details]

    sizes, statuses, mtypes = [], Counter(), Counter()
    multi_lot = 0
    saved = []
    for item in picked:
        r = api.get(f"/tenders/{item['id']}")
        if r.status_code == 404:
            continue
        sizes.append(len(r.content))
        tender = r.json()["data"]
        statuses[tender.get("status")] += 1
        mtypes[tender.get("procurementMethodType")] += 1
        if len(tender.get("lots", [])) > 1:
            multi_lot += 1
        if args.save:
            FIXTURES.mkdir(parents=True, exist_ok=True)
            clean = pseudonymise(strip_documents({"data": tender}))
            mtype, status = tender["procurementMethodType"], tender["status"]
            name = f"tender_{mtype}_{status}_{tender['id'][:8]}.json"
            (FIXTURES / name).write_text(json.dumps(clean, ensure_ascii=False, indent=1) + "\n")
            saved.append(name)
    findings["details"] = {
        "fetched": len(sizes),
        "size_kb_median": round(statistics.median(sizes) / 1024, 1) if sizes else None,
        "size_kb_max": round(max(sizes) / 1024, 1) if sizes else None,
        "statuses": dict(statuses),
        "method_types": dict(mtypes),
        "multi_lot": multi_lot,
        "saved": saved,
    }
    # one multi-lot tender with bids (needed for lot-level competition tests)
    candidates = [
        x
        for x in pool
        if x.get("procurementMethodType") in {"aboveThreshold", "belowThreshold"}
        and x.get("status") in {"complete", "active.awarded", "active.qualification"}
        and x not in picked
    ]
    for item in candidates[: args.multilot_tries]:
        tender = api.get(f"/tenders/{item['id']}").json().get("data", {})
        if len(tender.get("lots", [])) > 1 and tender.get("bids"):
            findings["details"]["multi_lot_found"] = tender["id"]
            if args.save:
                clean = pseudonymise(strip_documents({"data": tender}))
                name = f"tender_{tender['procurementMethodType']}_multilot_{tender['id'][:8]}.json"
                (FIXTURES / name).write_text(json.dumps(clean, ensure_ascii=False, indent=1) + "\n")
                findings["details"]["saved"].append(name)
            break

    r404 = api.get("/tenders/00000000000000000000000000000000")
    findings["detail_404_status"] = r404.status_code
    findings["requests_made"] = api.calls
    print(json.dumps(findings, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
