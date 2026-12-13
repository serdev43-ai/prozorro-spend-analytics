from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from psa.bronze.manifest import read_manifest, sha256_file
from psa.bronze.writer import dedup_latest, read_keys, write_partitioned

pytestmark = pytest.mark.unit
SCHEMA = pa.schema(
    [
        ("tender_id", pa.string()),
        ("date_modified", pa.timestamp("us", tz="UTC")),
        ("modified_date", pa.date32()),
        ("status", pa.string()),
        ("_ingested_at", pa.timestamp("us", tz="UTC")),
    ]
)
KEY = ("tender_id", "date_modified")
T0 = datetime(2026, 12, 10, 8, tzinfo=UTC)


def row(tid: str, dm: datetime, status: str = "active", ingested: datetime | None = None) -> dict:  # type: ignore[type-arg]
    return {
        "tender_id": tid,
        "date_modified": dm,
        "modified_date": dm.date(),
        "status": status,
        "_ingested_at": ingested or T0 + timedelta(days=3),
    }


def write(root: Path, rows: list[dict], run: str = "r") -> list:  # type: ignore[type-arg]
    return write_partitioned(
        rows,
        table_root=root,
        schema=SCHEMA,
        partition_col="modified_date",
        key=KEY,
        event_ts_col="date_modified",
        contract_version="v1",
        run_id=run,
    )


def test_same_batch_twice_is_byte_identical(tmp_path: Path) -> None:
    rows = [row("a", T0), row("b", T0 + timedelta(hours=1)), row("c", T0 + timedelta(days=1))]
    first = write(tmp_path, rows)
    hashes = {p.partition: sha256_file(p.file) for p in first}
    manifests = {p.partition: read_manifest(p.file.parent) for p in first}
    second = write(tmp_path, list(reversed(rows)), run="r2")
    assert {p.partition: sha256_file(p.file) for p in second} == hashes
    assert not any(p.changed for p in second)
    assert {p.partition: read_manifest(p.file.parent) for p in second} == manifests


def test_refetch_with_fewer_versions_keeps_history(tmp_path: Path) -> None:
    # Live capture saw two versions of "a"; a later re-fetch of the same window only sees "b"
    # (because "a" moved forward in the feed). Union-then-truncate must keep both "a" versions.
    write(
        tmp_path,
        [row("a", T0), row("a", T0 + timedelta(hours=2)), row("b", T0 + timedelta(hours=3))],
    )
    res = write(tmp_path, [row("b", T0 + timedelta(hours=3), ingested=T0 + timedelta(days=9))])
    assert res[0].rows_after == 3
    t = pq.read_table(res[0].file)
    assert t.column("tender_id").to_pylist() == ["a", "a", "b"]


def test_late_update_lands_in_later_partition_and_both_versions_are_kept(tmp_path: Path) -> None:
    write(tmp_path, [row("a", T0, "active.tendering")])
    write(tmp_path, [row("a", T0 + timedelta(days=3), "complete")])
    keys = read_keys(tmp_path, "modified_date", [date(2026, 12, 10), date(2026, 12, 13)], KEY)
    assert keys == {("a", T0), ("a", T0 + timedelta(days=3))}


def test_duplicate_key_keeps_latest_ingestion(tmp_path: Path) -> None:
    old = row("a", T0, "v-old", ingested=T0 + timedelta(days=1))
    new = row("a", T0, "v-new", ingested=T0 + timedelta(days=2))
    res = write(tmp_path, [old, new])
    assert pq.read_table(res[0].file).column("status").to_pylist() == ["v-new"]


def test_writes_are_atomic_and_leave_no_temp_files(tmp_path: Path) -> None:
    write(tmp_path, [row("a", T0)])
    part = tmp_path / "modified_date=2026-12-10"
    assert sorted(p.name for p in part.iterdir() if p.name.startswith(".")) == []
    assert len(list(part.glob("part-*.parquet"))) == 1
    m = read_manifest(part)
    assert (
        m
        and m["row_count"] == 1
        and m["files"][0]["sha256"] == sha256_file(next(part.glob("part-*")))
    )


def test_dedup_latest_empty_table() -> None:
    assert dedup_latest(SCHEMA.empty_table(), KEY).num_rows == 0
