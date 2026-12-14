"""BigQuery loader against a fake client: destinations, job config, idempotency, rehydrate.

The real behaviour of the Sandbox (decorator loads, MERGE refusal) is recorded in ADR-0003;
these tests pin what the loader sends.
"""

from __future__ import annotations

import io
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from google.api_core.exceptions import NotFound, ServiceUnavailable
from google.cloud import bigquery

from psa.config import Settings
from psa.load import bigquery_loader as bql
from psa.pipeline import ingest_prozorro
from psa.sources.faults import FaultConfig
from psa.sources.prozorro.client import ProzorroClient
from psa.testing import FakeProzorro, iso, load_tender_fixtures

pytestmark = pytest.mark.integration
D0 = datetime(2026, 12, 10, tzinfo=UTC)


@dataclass
class FakeJob:
    job_id: str
    output_rows: int
    output_bytes: int

    def result(self) -> FakeJob:
        return self


@dataclass
class FakeBigQuery:
    """Keeps loaded tables in memory, emulating WRITE_TRUNCATE on a table or a `$N` partition."""

    project: str = "test-project"
    tables: dict[str, pa.Table] = field(default_factory=dict)
    configs: list[tuple[str, bigquery.LoadJobConfig]] = field(default_factory=list)
    fail_next: int = 0

    def get_table(self, table_id: str) -> object:
        if table_id not in self.tables:
            raise NotFound(table_id)
        return object()

    def load_table_from_file(
        self, buf: io.BytesIO, destination: str, *, job_config: Any, job_id_prefix: str
    ) -> FakeJob:
        if self.fail_next:
            self.fail_next -= 1
            raise ServiceUnavailable("try again")
        assert job_config.write_disposition == "WRITE_TRUNCATE"
        self.configs.append((destination, job_config))
        data = pq.read_table(buf)
        table_id, _, part = destination.partition("$")
        if part:
            col = job_config.range_partitioning.field
            old = self.tables.get(table_id)
            if old is not None:
                keep = [v != int(part) for v in old[col].to_pylist()]
                data = pa.concat_tables([old.filter(pa.array(keep)), data])
        self.tables[table_id] = data
        return FakeJob(f"{job_id_prefix}{len(self.configs)}", data.num_rows, 1)


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    s = Settings(
        _env_file=None,
        data_dir=tmp_path / "d",
        duckdb_path=tmp_path / "w.duckdb",
        prozorro_sample_pct=100,
        gcp_project_id="test-project",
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
    ingest_prozorro(s, D0, D0 + timedelta(days=3), client=client)
    return s


TENDERS_ID = "test-project.raw.prozorro_tenders"


def rows_per_day(bq: FakeBigQuery) -> dict[int, int]:
    days = bq.tables[TENDERS_ID]["modified_day_num"].to_pylist()
    return {d: days.count(d) for d in sorted(set(days))}


def test_partition_loads_are_idempotent(settings: Settings) -> None:
    bq = FakeBigQuery()
    first = bql.load_range(settings, client=bq, tables=[bql.TENDERS], run_id="Run:1")
    before = rows_per_day(bq)
    assert sum(before.values()) == sum(r.rows for r in first if r.partition)
    bql.load_range(settings, client=bq, tables=[bql.TENDERS])
    assert rows_per_day(bq) == before  # same rows per partition after a second full load

    dest, cfg = bq.configs[0]
    day = date(2026, 12, 10)
    assert dest == f"{TENDERS_ID}${(day - date(2015, 1, 1)).days}"
    assert cfg.labels == {"pipeline": "psa", "run_id": "run_1"}
    assert cfg.range_partitioning.field == "modified_day_num"
    assert cfg.clustering_fields == ["procurement_method_type", "status", "buyer_id"]
    assert {f.name for f in cfg.schema} >= {"tender_id", "modified_day_num"}
    assert "payload" not in {f.name for f in cfg.schema}


def test_changed_only_skips_and_missing_table_reloads(settings: Settings) -> None:
    bq = FakeBigQuery()
    bql.load_range(settings, client=bq, tables=[bql.TENDERS])
    again = bql.load_range(settings, client=bq, tables=[bql.TENDERS], changed_only=True)
    assert all(r.skipped for r in again if r.partition)
    # Sandbox expiration: the table disappears, the ledger must not hide it.
    expected = rows_per_day(bq)
    del bq.tables[TENDERS_ID]
    rehydrated = bql.load_range(settings, client=bq, tables=[bql.TENDERS], changed_only=True)
    assert not any(r.skipped for r in rehydrated if r.partition)
    assert rows_per_day(bq) == expected


def test_table_mode_truncates_whole_table(settings: Settings) -> None:
    bq = FakeBigQuery()
    bql.load_range(settings, client=bq, tables=[bql.TENDERS])
    expected = rows_per_day(bq)
    bql.load_range(settings, client=bq, tables=[bql.TENDERS], mode="table")
    assert bq.configs[-3][0] == TENDERS_ID  # last 3 jobs: tenders table + 2 ops tables
    assert rows_per_day(bq) == expected


def test_transient_error_is_retried(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(bql._load.retry, "sleep", lambda s: None)  # type: ignore[attr-defined]
    bq = FakeBigQuery(fail_next=2)
    bql.load_range(settings, client=bq, tables=[bql.TENDERS])
    assert sum(rows_per_day(bq).values()) > 0


def test_ops_tables_loaded_whole(settings: Settings) -> None:
    bq = FakeBigQuery()
    bql.load_range(settings, client=bq, tables=[])
    runs = bq.tables["test-project.ops.ingest_runs"]
    assert runs.num_rows >= 1
    assert "test-project.raw.schema_drift_log" in bq.tables


def test_schema_mapping() -> None:
    types = {f.name: (f.field_type, f.mode) for f in bql.to_bq_schema(bql.TENDERS.schema)}
    assert types["tender_id"] == ("STRING", "REQUIRED")
    assert types["date_modified"] == ("TIMESTAMP", "REQUIRED")
    assert types["modified_date"] == ("DATE", "REQUIRED")
    assert types["value_amount"] == ("NUMERIC", "NULLABLE")
    assert types["value_vat_included"] == ("BOOL", "NULLABLE")
    fx = {f.name: f.field_type for f in bql.to_bq_schema(bql.FX.schema)}
    assert fx["rate_uah"] == "NUMERIC"
    assert fx["rate_day_num"] == "INT64"
