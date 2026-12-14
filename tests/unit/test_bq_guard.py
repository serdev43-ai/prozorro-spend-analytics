import sys
from pathlib import Path
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from check_bq_materializations import main, violations  # noqa: E402

pytestmark = pytest.mark.unit


def model(mat: str = "table", sql: str = "select 1", enabled: bool = True, **cfg: Any) -> Any:
    return {
        "resource_type": "model",
        "raw_code": sql,
        "config": {"materialized": mat, "enabled": enabled, **cfg},
    }


def manifest(nodes: dict[str, Any], snapshots: dict[str, Any] | None = None) -> dict[str, Any]:
    return {"metadata": {"adapter_type": "bigquery"}, "nodes": nodes, "snapshots": snapshots or {}}


def test_tables_and_views_pass() -> None:
    m = manifest({"m.a": model("table"), "m.b": model("view"), "m.c": model("ephemeral")})
    assert violations(m) == []


def test_incremental_and_snapshot_fail() -> None:
    snap = {"resource_type": "snapshot", "raw_code": "", "config": {"enabled": True}}
    m = manifest({"m.inc": model("incremental")}, {"s.x": snap})
    found = violations(m)
    assert any("materialized=incremental" in v for v in found)
    assert any("snapshots emit MERGE" in v for v in found)


def test_disabled_nodes_are_ignored() -> None:
    snap = {"resource_type": "snapshot", "raw_code": "", "config": {"enabled": False}}
    assert violations(manifest({"m.inc": model("incremental", enabled=False)}, {"s": snap})) == []


@pytest.mark.parametrize(
    "sql",
    [
        "merge into t using s on true when matched then delete",
        "INSERT INTO raw.x select 1",
        "update `p.d.t` set a = 1 where true",
        "delete from t where a = 1",
        "truncate table t",
    ],
)
def test_dml_in_sql_fails(sql: str) -> None:
    assert violations(manifest({"m": model(sql=sql)}))


def test_dml_in_hooks_fails_and_comments_pass() -> None:
    hook = model(**{"post-hook": [{"sql": "delete from x where 1=1"}]})
    assert violations(manifest({"m": hook}))
    commented = model(sql="-- no MERGE into here\n{# insert into nothing #}\nselect 1")
    assert violations(manifest({"m": commented})) == []


def test_main_rejects_non_bigquery_manifest(tmp_path: Path) -> None:
    p = tmp_path / "manifest.json"
    p.write_text('{"metadata": {"adapter_type": "duckdb"}, "nodes": {}}')
    assert main(["x", str(p)]) == 1
