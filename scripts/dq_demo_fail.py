"""Deliberately corrupt a COPY of the CI fixture warehouse and show which checks catch what.

    make dbt-ci            # builds data/ci/psa_ci.duckdb
    make dq-demo-fail      # this script

The original warehouse is never touched: corruption happens in data/ci/psa_dq_demo.duckdb, which is
deleted at the end ("restore"). Exit code 0 means every planted defect was caught by the expected
check, 1 means a check missed its defect (the demo itself failed).
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "data/ci/psa_ci.duckdb"
DEMO = ROOT / "data/ci/psa_dq_demo.duckdb"

Defect = tuple[str, str, str, str]
# (description, SQL applied to the copy, check that must catch it, expected dbt status)
LOSE_PARTITION = (
    "delete from raw.prozorro_tenders where modified_date = "
    "(select max(modified_date) from raw.prozorro_tenders)"
)
# Each round starts from a fresh copy. An error-level test skips everything downstream of it
# (the circuit breaker), so defects whose checks sit on the same path get separate rounds.
ROUNDS: list[tuple[str, list[Defect], list[str]]] = [
    (
        "source-level defect: the circuit breaker keeps the marts unchanged",
        [
            (
                "raw row without a tender_id (broken projection)",
                "insert into raw.prozorro_tenders by name "
                "select * replace (null as tender_id) from raw.prozorro_tenders limit 1",
                "source_not_null_raw_prozorro_tenders_tender_id",
                "fail",
            ),
        ],
        [],
    ),
    (
        "mart-level defect on tenders",
        [
            (
                "negative expected value (sign error in the source)",
                "update raw.prozorro_tenders set value_amount = -value_amount "
                "where tender_id = (select min(tender_id) from raw.prozorro_tenders "
                "where value_amount > 0)",
                "dbt_utils_expression_is_true_fct_tenders_expected_value_uah___0",
                "fail",
            ),
        ],
        [],
    ),
    (
        "contract and FX defects, plus a raw partition lost after load",
        [
            (
                "contract dates five years ahead (timezone/parsing bug)",
                "update raw.prozorro_tenders set contracts_json = "
                'replace(contracts_json, \'"date":"2026-\', \'"date":"2031-\')',
                "assert_contract_dates_not_in_future",
                "fail",
            ),
            (
                "USD rate per 100 units instead of per unit",
                "update raw.nbu_fx_rates set rate_uah = rate_uah * 100 where currency_code = 'USD' "
                "and rate_date = (select max(rate_date) from raw.nbu_fx_rates)",
                "assert_fx_rates_within_plausible_band",
                "warn",
            ),
        ],
        [LOSE_PARTITION],
    ),
]


def run_dbt(env: dict[str, str]) -> dict[str, tuple[str, int | None]]:
    subprocess.run(
        ["uv", "run", "dbt", "build", "--target", "ci", "--project-dir", "dbt",
         "--profiles-dir", "dbt", "--quiet"],
        cwd=ROOT, env=env, check=False,
    )  # fmt: skip
    results = json.loads((ROOT / "dbt/target/run_results.json").read_text())["results"]
    return {r["unique_id"].split(".")[2]: (r["status"], r.get("failures")) for r in results}


def report(defects: list[Defect], status: dict[str, tuple[str, int | None]]) -> bool:
    ok = True
    for desc, _, check, expected in defects:
        got = next((v for k, v in status.items() if k.startswith(check)), ("missing", None))
        caught = got[0] == expected
        ok &= caught
        print(f"{desc:55} {check:62} {got[0]} ({got[1]} rows) {'OK' if caught else 'MISSED'}")
    return ok


def plant(defects: list[Defect], extra: list[str]) -> None:
    shutil.copyfile(SRC, DEMO)
    with duckdb.connect(str(DEMO)) as con:
        for _, sql, _, _ in defects:
            con.execute(sql)
        for sql in extra:
            con.execute(sql)


def main() -> int:
    if not SRC.exists():
        print("data/ci/psa_ci.duckdb is missing: run `make dbt-ci` first", file=sys.stderr)
        return 2
    env = {**os.environ, "DBT_DUCKDB_PATH": str(DEMO)}
    env.setdefault("PII_SALT", "ci-only-salt")
    ok = True
    try:
        for i, (title, defects, extra) in enumerate(ROUNDS, 1):
            print(f"\n== round {i}: {title}")
            plant(defects, extra)
            status = run_dbt(env)
            ok &= report(defects, status)
            skipped = [k for k, v in status.items() if v[0] == "skipped"]
            marts = [k for k in skipped if k.startswith(("fct_", "dim_", "agg_"))]
            print(f"{'':55} downstream nodes skipped: {len(skipped)} (marts: {len(marts)})")
            if LOSE_PARTITION in extra:
                rec = subprocess.run(
                    ["uv", "run", "psa", "dq", "reconcile"],
                    cwd=ROOT,
                    env={**env, "DUCKDB_PATH": str(DEMO), "DATA_DIR": str(ROOT / "data/ci")},
                    capture_output=True,
                    text=True,
                    check=False,
                )
                fails = json.loads(rec.stdout)["failures"]
                lost = rec.returncode == 1 and any(
                    f["check"] == "bronze_vs_raw_row_count" for f in fails
                )
                ok &= lost
                check = "psa dq reconcile: bronze_vs_raw_row_count"
                print(
                    f"{'raw partition lost after load':55} {check:62} exit {rec.returncode} "
                    f"{'OK' if lost else 'MISSED'}"
                )
        print("\nRESULT:", "every planted defect was caught" if ok else "a defect was MISSED")
        return 0 if ok else 1
    finally:
        DEMO.unlink(missing_ok=True)  # restore: the clean CI warehouse was never modified
        print("demo warehouse removed; data/ci/psa_ci.duckdb unchanged")


if __name__ == "__main__":
    sys.exit(main())
