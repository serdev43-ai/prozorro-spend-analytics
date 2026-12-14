import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import duckdb
import pytest
from typer.testing import CliRunner

from psa.config import Settings
from psa.dq.reconcile import reconcile
from psa.load.duckdb_loader import load_range
from psa.ops.dbt_artifacts import ingest_run_results, parse_run_results
from psa.pipeline import ingest_prozorro
from psa.sources.faults import FaultConfig
from psa.sources.prozorro.client import ProzorroClient
from psa.testing import FakeProzorro, iso, load_tender_fixtures

pytestmark = pytest.mark.integration
D0 = datetime(2026, 12, 10, tzinfo=UTC)


@pytest.fixture
def loaded(tmp_path: Path) -> Settings:
    s = Settings(
        _env_file=None,
        data_dir=tmp_path / "d",
        duckdb_path=tmp_path / "w.duckdb",
        prozorro_sample_pct=100,
    )
    tenders = load_tender_fixtures()
    for i, t in enumerate(tenders):
        t["dateModified"] = iso(D0 + timedelta(hours=i))
    fake = FakeProzorro(tenders)
    client = ProzorroClient(
        "https://x/api/2.5",
        rps=1000,
        user_agent="t",
        transport=fake.transport(),
        sleep=lambda s: None,
        faults=FaultConfig(),
    )
    ingest_prozorro(s, D0, D0 + timedelta(days=2), client=client)
    load_range(s)
    return s


def failures(results: list) -> dict[str, list]:  # type: ignore[type-arg]
    out: dict[str, list] = {}  # type: ignore[type-arg]
    for r in results:
        if r.status == "fail":
            out.setdefault(r.check_name, []).append(r)
    return out


def test_reconcile_passes_after_clean_load(loaded: Settings) -> None:
    results = reconcile(loaded, "r1")
    assert results and not failures(results)
    with duckdb.connect(str(loaded.duckdb_path), read_only=True) as con:
        assert con.execute("select count(*) from ops.dq_results").fetchall()[0][0] == len(results)


def test_reconcile_detects_lost_rows_and_orphan_partition(loaded: Settings) -> None:
    with duckdb.connect(str(loaded.duckdb_path)) as con:
        con.execute(
            "delete from raw.prozorro_tenders where tender_id = "
            "(select min(tender_id) from raw.prozorro_tenders)"
        )
        con.execute(
            "insert into raw.prozorro_tenders by name select * replace "
            "(date '2026-01-01' as modified_date) from raw.prozorro_tenders limit 1"
        )
    f = failures(reconcile(loaded, "r2"))
    assert f["bronze_vs_raw_row_count"][0].actual == f["bronze_vs_raw_row_count"][0].expected - 1
    assert [r.partition_date.isoformat() for r in f["raw_partition_has_bronze_source"]] == [
        "2026-01-01"
    ]


def test_reconcile_detects_bronze_changed_since_load(loaded: Settings) -> None:
    with duckdb.connect(str(loaded.duckdb_path)) as con:
        con.execute("update ops.warehouse_loads set manifest_sha256 = 'stale'")
    f = failures(reconcile(loaded, "r3"))
    assert set(f) == {"raw_loaded_from_current_bronze"}


def test_cli_reconcile_exit_code(loaded: Settings, monkeypatch: pytest.MonkeyPatch) -> None:
    from psa import cli

    monkeypatch.setattr(cli, "get_settings", lambda: loaded)
    res = CliRunner().invoke(cli.app, ["dq", "reconcile"])
    assert res.exit_code == 0, res.output
    assert json.loads(res.stdout)["failed"] == 0


RUN_RESULTS = {
    "metadata": {
        "invocation_id": "inv-1",
        "generated_at": "2026-12-13T10:00:00Z",
        "dbt_version": "1.12.8",
    },
    "args": {"which": "build", "target": "ci"},
    "results": [
        {
            "unique_id": "model.prozorro_spend_analytics.fct_tenders",
            "status": "success",
            "failures": None,
            "execution_time": 0.5,
            "message": "OK",
        },
        {
            "unique_id": "test.prozorro_spend_analytics.not_null_fct_tenders_tender_id.abc",
            "status": "fail",
            "failures": 3,
            "execution_time": 0.1,
            "message": "Got 3 results, configured to fail if != 0",
        },
    ],
}


def test_parse_run_results() -> None:
    rows = parse_run_results(RUN_RESULTS)
    assert [(r["resource_type"], r["status"], r["failures"]) for r in rows] == [
        ("model", "success", None),
        ("test", "fail", 3),
    ]
    assert rows[1]["node_name"] == "abc"


def test_ingest_run_results_is_idempotent(tmp_path: Path) -> None:
    path = tmp_path / "run_results.json"
    path.write_text(json.dumps(RUN_RESULTS))
    with duckdb.connect(str(tmp_path / "w.duckdb")) as con:
        assert ingest_run_results(con, path) == 2
        assert ingest_run_results(con, path) == 2
        rows = con.execute(
            "select status, failures from ops.dbt_runs order by unique_id"
        ).fetchall()
    assert rows == [("success", None), ("fail", 3)]


def test_reconcile_scope_ignores_partitions_published_after_the_load(loaded: Settings) -> None:
    """Observed in an Airflow backfill: bronze for a new day landed between load and reconcile."""
    import shutil

    root = loaded.bronze_dir / "prozorro" / "tenders"
    considered = {
        "raw.prozorro_tenders": {
            datetime.strptime(p.name.split("=")[1], "%Y-%m-%d").date() for p in root.iterdir()
        }
    }
    late = root / "modified_date=2026-12-20"
    shutil.copytree(sorted(root.iterdir())[0], late)  # a partition the load never saw
    assert failures(reconcile(loaded, "unscoped"))  # whole-bronze check flags it
    scoped = reconcile(loaded, "scoped", partitions=considered)
    assert scoped and not failures(scoped)
