"""Run a failure drill for real against the public API, in an isolated data directory.

Each scenario sets the FAULT_* flags (psa/sources/faults.py), ingests one small window with a cap on
detail requests, and prints the run summary. Nothing touches the main `data/` directory, so drills
can run next to the normal pipeline (but not next to a backfill: keep the API at ≤ 5 rps).

    uv run python scripts/faults.py storm     --day 2026-12-09 --max 40
    uv run python scripts/faults.py storm-fail --day 2026-12-09 --max 40
    uv run python scripts/faults.py kill      --day 2026-12-09 --max 40
    uv run python scripts/faults.py drift     --day 2026-12-09 --max 40
    uv run python scripts/faults.py dupes     --day 2026-12-09 --max 40
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

SCENARIOS: dict[str, dict[str, str]] = {
    # ~35 % of requests fail; retries with backoff should absorb it.
    "storm": {
        "FAULT_HTTP_429_RATE": "0.15",
        "FAULT_HTTP_500_RATE": "0.1",
        "FAULT_TIMEOUT_RATE": "0.1",
    },
    # Every request fails: the run must fail cleanly and publish nothing.
    "storm-fail": {"FAULT_HTTP_500_RATE": "1.0"},
    # Crash after N details: nothing published; the re-run must match a clean run.
    "kill": {"FAULT_KILL_AFTER_N": "15"},
    # Rename a required field in half of the records: quarantine above threshold, batch fails.
    "drift": {"FAULT_DRIFT_RATE": "0.5"},
    # Every feed page twice: dedup must keep one row per version.
    "dupes": {"FAULT_DUPLICATE_PAGES": "1"},
}


def run(day: date, max_tenders: int, data_dir: Path, env: dict[str, str]) -> dict[str, object]:
    for k in [k for k in os.environ if k.startswith("FAULT_")]:
        del os.environ[k]
    os.environ.update(env)
    from psa.config import Settings
    from psa.pipeline import ingest_prozorro

    s = Settings(data_dir=data_dir)
    start = datetime(day.year, day.month, day.day, tzinfo=UTC)
    t0 = time.monotonic()
    try:
        res = ingest_prozorro(s, start, start + timedelta(days=1), max_tenders=max_tenders)
        r = res.run
        out: dict[str, object] = {
            "status": r.status,
            "fetched": r.details_fetched,
            "rows_written": r.rows_written,
            "retries": r.http_retries,
            "quarantined": r.quarantined,
        }
    except Exception as exc:  # the drill reports the failure instead of raising
        out = {"status": "raised", "error": f"{type(exc).__name__}: {exc}"[:300]}
    out["seconds"] = round(time.monotonic() - t0, 1)
    bronze = data_dir / "bronze" / "prozorro" / "tenders"
    out["bronze_files"] = sorted(str(p.relative_to(bronze)) for p in bronze.rglob("*.parquet"))
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("scenario", choices=sorted(SCENARIOS))
    ap.add_argument("--day", type=date.fromisoformat, required=True)
    ap.add_argument("--max", type=int, default=40, help="cap on detail requests")
    ap.add_argument("--data-dir", type=Path, default=Path("data/drills"))
    a = ap.parse_args()
    d = a.data_dir / a.scenario
    result = {"scenario": a.scenario, "flags": SCENARIOS[a.scenario]}
    result["faulty_run"] = run(a.day, a.max, d, SCENARIOS[a.scenario])
    if a.scenario in ("kill", "storm-fail", "storm"):
        # Recovery: the same window again without faults, into the same directory.
        result["rerun_without_faults"] = run(a.day, a.max, d, {})
    print(json.dumps(result, indent=2, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
