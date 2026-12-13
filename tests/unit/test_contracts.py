import json
from pathlib import Path

import jsonschema
import pytest
import yaml

from psa.contracts import drift
from psa.contracts.validate import QuarantineThresholdExceeded, enforce_threshold, validate_records
from psa.sources.prozorro.models import required_paths
from psa.testing import load_tender_fixtures

pytestmark = pytest.mark.unit
ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize("name", ["prozorro_tender.v1", "prozorro_tender.v2", "nbu_fx_rate.v1"])
def test_contracts_are_valid_odcs(name: str) -> None:
    schema = json.loads((ROOT / "contracts/_schema/odcs-json-schema-v3.2.0.json").read_text())
    doc = yaml.safe_load((ROOT / f"contracts/{name}.yaml").read_text())
    jsonschema.Draft202012Validator(schema).validate(doc)


def test_pydantic_model_matches_yaml_required_fields() -> None:
    yaml_required = {f.path for f in drift.load_contract().values() if f.required}
    assert required_paths() == yaml_required


def test_fixtures_have_no_drift() -> None:
    report = drift.detect(load_tender_fixtures())
    assert not report.new_fields and not report.type_changes and not report.missing_required


def test_new_optional_field_is_reported_not_quarantined() -> None:
    doc = load_tender_fixtures()[0] | {"brandNewField": {"x": 1}}
    report = drift.detect([doc])
    assert report.new_fields["brandNewField"] == 1
    assert report.new_fields["brandNewField.x"] == 1
    assert not report.is_breaking
    assert not validate_records([doc]).quarantined


def test_opaque_subtrees_are_ignored() -> None:
    doc = load_tender_fixtures()[0] | {"documents": [{"anything": 1, "nested": {"deep": 2}}]}
    assert not drift.detect([doc]).new_fields


def test_missing_required_goes_to_quarantine() -> None:
    doc = dict(load_tender_fixtures()[0])
    del doc["procurementMethodType"]
    report = drift.detect([doc])
    assert report.missing_required["procurementMethodType"] == 1
    res = validate_records([doc])
    assert len(res.quarantined) == 1
    assert "procurementMethodType" in res.quarantined[0].reason


def test_type_change_is_detected_and_quarantined() -> None:
    doc = json.loads(json.dumps(load_tender_fixtures()[0]))
    doc["value"]["amount"] = "a lot"
    report = drift.detect([doc])
    assert report.type_changes["value.amount"] == 1
    assert validate_records([doc]).quarantined


def test_unknown_enum_value_is_logged_and_kept() -> None:
    doc = load_tender_fixtures()[0] | {"status": "active.new-stage"}
    assert drift.detect([doc]).unknown_enum_values["status"] == 1
    assert not validate_records([doc]).quarantined


def test_threshold() -> None:
    docs = load_tender_fixtures()
    bad = dict(docs[0])
    del bad["id"]
    res = validate_records([*docs, bad])
    enforce_threshold(res, 0.10)  # 1/19 ~ 5% is fine
    with pytest.raises(QuarantineThresholdExceeded):
        enforce_threshold(res, 0.01)


def test_drift_rows_shape() -> None:
    doc = load_tender_fixtures()[0] | {"x": 1}
    rows = drift.detect([doc]).rows("run-1")
    assert rows == [
        {
            "run_id": "run-1",
            "json_path": "x",
            "change_type": "new_field",
            "example_value_truncated": "1",
            "count": 1,
        }
    ]


def test_reporting_tender_without_value_is_valid() -> None:
    """Regression for the 2026-12-08 backfill failure (ADR-0011)."""
    doc = dict(load_tender_fixtures()[0])
    doc.pop("value", None)
    doc.pop("lots", None)
    doc["procurementMethodType"] = "reporting"
    assert not drift.detect([doc]).missing_required
    assert not validate_records([doc]).quarantined


def test_value_without_amount_is_still_quarantined() -> None:
    doc = dict(load_tender_fixtures()[0])
    doc["value"] = {"currency": "UAH"}
    assert drift.detect([doc]).missing_required["value.amount"] == 1
    assert validate_records([doc]).quarantined


def test_signer_info_is_known_and_opaque() -> None:
    doc = dict(load_tender_fixtures()[0])
    doc["procuringEntity"] = dict(doc["procuringEntity"]) | {
        "signerInfo": {"name": "x", "position": "y", "telephone": "+380000000000"}
    }
    doc["contractTemplateName"] = "00000000-0.0001.01"
    assert not drift.detect([doc]).new_fields
