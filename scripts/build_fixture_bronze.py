"""Build a deterministic bronze + DuckDB warehouse from recorded fixtures (CI, offline demo).

Replays a small history day by day through the real ingestion code against an in-process fake
API, including late updates that exercise SCD2:

  2026-12-06..08  every fixture tender at its recorded version
  2026-12-09      tender A completes (late update); buyer of tender B is renamed
  2026-12-10      buyer of tender B changes `kind`; supplier of tender C is renamed

With --replay-snapshots, after each day the DuckDB warehouse is reloaded and `dbt snapshot`
runs, so the snapshot history can be compared with the history-derived SCD2 dims.

Usage:
    uv run python scripts/build_fixture_bronze.py --data-dir data/ci [--replay-snapshots]
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx

from psa.config import Settings
from psa.load.duckdb_loader import load_range
from psa.logging import configure_logging
from psa.pipeline import day_bounds, ingest_nbu, ingest_prozorro
from psa.sources.faults import FaultConfig
from psa.sources.nbu.client import NbuClient
from psa.sources.prozorro.client import ProzorroClient
from psa.testing import FIXTURES, FakeProzorro, iso, load_tender_fixtures

ROOT = Path(__file__).resolve().parents[1]
DAYS = [date(2026, 12, d) for d in (6, 7, 8, 9, 10)]


def pick(tenders: dict[str, dict[str, Any]], pred: Any) -> str:
    return next(tid for tid, t in sorted(tenders.items()) if pred(t))


def apply_day(fake: FakeProzorro, day: date) -> None:
    ts = datetime.combine(day, datetime.min.time(), tzinfo=UTC) + timedelta(hours=10)
    t = fake.tenders
    if day == date(2026, 12, 9):
        a = pick(t, lambda x: x["status"] == "active.awarded")
        fake.modify(a, ts, status="complete")
        b = pick(t, lambda x: x["procurementMethodType"] == "reporting")
        pe = dict(t[b]["procuringEntity"])
        pe["name"] = pe["name"] + " (перейменовано)"
        fake.modify(b, ts + timedelta(minutes=5), procuringEntity=pe)
    if day == date(2026, 12, 10):
        b = pick(t, lambda x: x["procurementMethodType"] == "reporting")
        pe = dict(t[b]["procuringEntity"])
        pe["kind"] = "authority" if pe.get("kind") != "authority" else "general"
        fake.modify(b, ts, procuringEntity=pe)
        c = pick(t, lambda x: x["procurementMethodType"] == "negotiation.quick" and x.get("awards"))
        awards = json.loads(json.dumps(t[c]["awards"]))
        awards[0]["suppliers"][0]["name"] = awards[0]["suppliers"][0]["name"] + " (нова назва)"
        fake.modify(c, ts + timedelta(minutes=5), awards=awards)


def run_dbt(args: list[str], duckdb_path: Path) -> None:
    env = {**os.environ, "DBT_DUCKDB_PATH": str(duckdb_path.resolve())}
    subprocess.run(["dbt", *args, "--target", "ci"], cwd=ROOT / "dbt", env=env, check=True)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", type=Path, default=ROOT / "data" / "ci")
    ap.add_argument("--replay-snapshots", action="store_true")
    args = ap.parse_args()
    configure_logging("WARNING", json=False)

    if args.data_dir.exists():
        shutil.rmtree(args.data_dir)
    settings = Settings(
        _env_file=None,
        data_dir=args.data_dir,
        duckdb_path=args.data_dir / "psa_ci.duckdb",
        prozorro_sample_pct=100,
    )
    fake = FakeProzorro(load_tender_fixtures(), page_size=5)
    client = ProzorroClient(
        "https://fake/api/2.5",
        rps=1000,
        user_agent="fixture",
        transport=fake.transport(),
        sleep=lambda s: None,
        faults=FaultConfig(),
    )
    nbu_payload = json.loads(
        (FIXTURES / "nbu" / "exchange_site_20261101_20261212.json").read_text()
    )
    nbu = NbuClient(
        "https://fake-nbu",
        rps=1000,
        user_agent="fixture",
        sleep=lambda s: None,
        transport=httpx.MockTransport(lambda r: httpx.Response(200, json=nbu_payload)),
        faults=FaultConfig(),
    )
    ingest_nbu(settings, date(2026, 11, 1), date(2026, 12, 13), run_id="fixture-nbu", client=nbu)

    for day in DAYS:
        apply_day(fake, day)
        start, end = day_bounds(day, day + timedelta(days=1))
        if day == DAYS[0]:
            start = datetime(2026, 11, 1, tzinfo=UTC)  # first run picks up all recorded versions
        ingest_prozorro(settings, start, end, run_id=f"fixture-{day}", client=client)
        if args.replay_snapshots:
            load_range(settings)
            run_dbt(["seed"], settings.duckdb_path)
            run_dbt(
                ["run", "--select", "+int_buyers__current", "+int_suppliers__current"],
                settings.duckdb_path,
            )
            run_dbt(["snapshot"], settings.duckdb_path)

    # Re-running a day must be a no-op (idempotency is exercised on every CI run).
    ingest_prozorro(settings, *day_bounds(DAYS[3], DAYS[4]), run_id="fixture-rerun", client=client)
    results = load_range(settings)
    print(
        json.dumps(
            {
                "data_dir": str(args.data_dir),
                "duckdb": str(settings.duckdb_path),
                "partitions_loaded": sum(not r.skipped for r in results),
                "rows": sum(r.rows for r in results if not r.skipped),
                "generated_at": iso(datetime.now(UTC)),
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
