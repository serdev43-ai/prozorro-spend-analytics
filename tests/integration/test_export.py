from pathlib import Path

import duckdb
import pyarrow.parquet as pq
import pytest

from psa.export import ExportGuardFailed, contains_rnokpp, export_marts

pytestmark = pytest.mark.integration


def make_db(path: Path, supplier_name: str) -> None:
    with duckdb.connect(str(path)) as con:
        con.execute("create schema marts; create schema raw")
        con.execute(
            "create table raw.prozorro_tenders as "
            "select date '2026-12-10' as modified_date union all select date '2026-12-12'"
        )
        con.execute(
            "create table marts.agg_supplier_spend_monthly as "
            f"select 'IND:ab12' as supplier_key, '{supplier_name}' as supplier_name, 202612 as ym"
        )
        con.execute("create table marts.dim_region as select 'UA-30' as region_code")
        con.execute("create table marts.fct_contracts as select 1 as x")  # facts stay private


def test_exports_aggregates_and_lookups_only(tmp_path: Path) -> None:
    db = tmp_path / "w.duckdb"
    make_db(db, "Individual entrepreneur #1a2b3c4d")
    res = export_marts(db, tmp_path / "out")
    assert set(res.tables) == {"agg_supplier_spend_monthly", "dim_region"}
    assert pq.read_table(tmp_path / "out" / "dim_region.parquet").num_rows == 1
    meta = (tmp_path / "out" / "_export.json").read_text()
    assert '"bronze_modified_date_max": "2026-12-12"' in meta


def test_privacy_guard_blocks_rnokpp_and_keeps_previous_export(tmp_path: Path) -> None:
    good, bad = tmp_path / "good.duckdb", tmp_path / "bad.duckdb"
    make_db(good, "ТОВ Ромашка")
    make_db(bad, "ФОП Іваненко 1234567890")
    export_marts(good, tmp_path / "out")
    with pytest.raises(ExportGuardFailed, match="10-digit"):
        export_marts(bad, tmp_path / "out")
    kept = pq.read_table(tmp_path / "out" / "agg_supplier_spend_monthly.parquet")
    assert kept.column("supplier_name").to_pylist() == ["ТОВ Ромашка"]


def test_size_guard(tmp_path: Path) -> None:
    db = tmp_path / "w.duckdb"
    make_db(db, "x")
    with pytest.raises(ExportGuardFailed, match="MB"):
        export_marts(db, tmp_path / "out", max_total_mb=0.000001)


@pytest.mark.parametrize(
    ("text", "hit"),
    [
        ("1234567890", True),
        ("id 1234567890.", True),
        ("12345678", False),
        ("12345678901", False),
        ("45000000-7", False),
    ],
)
def test_rnokpp_shape(text: str, hit: bool) -> None:
    assert contains_rnokpp(text) is hit


def test_empty_table_is_refused(tmp_path: Path) -> None:
    db = tmp_path / "w.duckdb"
    make_db(db, "x")
    with duckdb.connect(str(db)) as con:
        con.execute("create table marts.ops_dbt_test_trend (invocation_id varchar)")
    with pytest.raises(ExportGuardFailed, match="ops_dbt_test_trend is empty"):
        export_marts(db, tmp_path / "out")


def test_pseudonyms_with_ten_digits_in_their_hex_are_not_flagged(tmp_path: Path) -> None:
    # Seen in real data: a hex digest can contain ten decimal digits in a row.
    db = tmp_path / "w.duckdb"
    make_db(db, "Individual entrepreneur #12345678")
    with duckdb.connect(str(db)) as con:
        con.execute(
            "update marts.agg_supplier_spend_monthly set supplier_key = 'IND:a1234567890bcdef'"
        )
    assert "agg_supplier_spend_monthly" in export_marts(db, tmp_path / "out").tables


@pytest.mark.parametrize(
    ("value", "blocked"),
    [
        ("e5472af5-e6bb-4ff8-bbf3-2f2525457228", False),  # dbt invocation id, seen 2026-12-20
        ("e5472af5-e6bb-4ff8-bbf3-2f2525457228 1234567890", True),
    ],
)
def test_uuids_with_ten_digits_are_not_flagged(tmp_path: Path, value: str, blocked: bool) -> None:
    db = tmp_path / "w.duckdb"
    make_db(db, "x")
    with duckdb.connect(str(db)) as con:
        con.execute("create table marts.ops_dbt_test_trend as select ? as invocation_id", [value])
    if blocked:
        with pytest.raises(ExportGuardFailed, match="invocation_id"):
            export_marts(db, tmp_path / "out")
    else:
        assert "ops_dbt_test_trend" in export_marts(db, tmp_path / "out").tables


@pytest.mark.parametrize("key", ["UA-EDR: 1234567890", "UA-EDR:АВ123456", "UA-EDR:123456789"])
def test_ua_edr_keys_must_be_an_edrpou(tmp_path: Path, key: str) -> None:
    db = tmp_path / "w.duckdb"
    make_db(db, "x")
    with duckdb.connect(str(db)) as con:
        con.execute("update marts.agg_supplier_spend_monthly set supplier_key = ?", [key])
    with pytest.raises(ExportGuardFailed, match="supplier_key"):
        export_marts(db, tmp_path / "out")
