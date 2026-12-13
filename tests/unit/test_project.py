import json
from datetime import UTC, datetime

import pyarrow as pa
import pytest

from psa.contracts.validate import validate_records
from psa.sources.prozorro.project import TENDER_SCHEMA, project, slim
from psa.testing import load_tender_fixtures

pytestmark = pytest.mark.unit
NOW = datetime(2026, 12, 13, tzinfo=UTC)


@pytest.mark.parametrize(
    "doc", load_tender_fixtures(), ids=lambda d: f"{d['procurementMethodType']}-{d['id'][:6]}"
)
def test_every_fixture_validates_and_projects(doc: dict) -> None:  # type: ignore[type-arg]
    assert not validate_records([doc]).quarantined
    row = project(doc, run_id="r", ingested_at=NOW, source_url="u", http_status=200)
    table = pa.Table.from_pylist([row], schema=TENDER_SCHEMA)  # raises on type mismatch
    assert table.num_rows == 1
    assert row["date_modified"].tzinfo is not None
    assert row["modified_date"] == row["date_modified"].date()
    assert row["value_amount"] is None or row["value_amount"] >= 0
    for col in ("items_json", "awards_json", "contracts_json"):
        if row[col]:
            assert "documents" not in row[col]
            assert "contactPoint" not in row[col]


def test_slim_keeps_cpv_description_but_drops_item_text() -> None:
    items = [
        {
            "id": "1",
            "description": "long text",
            "classification": {"id": "0", "description": "CPV name"},
            "documents": [{"url": "x"}],
        }
    ]
    assert slim(items) == [{"id": "1", "classification": {"id": "0", "description": "CPV name"}}]


def test_payload_hash_is_stable() -> None:
    doc = load_tender_fixtures()[0]
    a = project(doc, run_id="a", ingested_at=NOW, source_url=None, http_status=200)
    b = project(
        json.loads(json.dumps(doc)), run_id="b", ingested_at=NOW, source_url=None, http_status=200
    )
    assert a["_payload_sha256"] == b["_payload_sha256"]
