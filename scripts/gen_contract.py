"""Generate the property tree of contracts/prozorro_tender.v2.yaml from recorded fixtures.

The drift detector compares observed JSON paths against the contract, so the contract must
list every path we already know about (otherwise every batch would report hundreds of "new"
fields). This script walks the recorded fixtures (depth <= 3, arrays as `[]`), infers
logical types and merges in the hand-written rules below (required fields, patterns, enums).

Run once per contract version, review the diff, commit:
    uv run python scripts/gen_contract.py [data/bronze/prozorro/tenders] \
        > contracts/prozorro_tender.v2.yaml
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[1]
MAX_DEPTH = 3
# Bulky subtrees we never model: declared as arrays without item properties ("opaque"), so the
# drift detector does not report their children as new fields.
OPAQUE = {
    "signerInfo",  # personal data of the signatory; never modelled
    "documents",
    "complaints",
    "questions",
    "requirementResponses",
    "eligibilityDocuments",
    "financialDocuments",
    "qualificationDocuments",
}

# v2 (ADR-0011): `value` is optional - `reporting` tenders may have no expected value. Nested
# required fields apply only when their parent object is present.
REQUIRED = {
    "id",
    "tenderID",
    "dateModified",
    "status",
    "procurementMethod",
    "procurementMethodType",
    "value.amount",
    "value.currency",
    "procuringEntity",
    "procuringEntity.identifier",
    "procuringEntity.identifier.id",
}
RULES: dict[str, dict[str, Any]] = {
    "id": {
        "logicalTypeOptions": {"pattern": "^[0-9a-f]{32}$"},
        "primaryKey": True,
        "primaryKeyPosition": 1,
    },
    "dateModified": {
        "logicalType": "timestamp",
        "primaryKey": True,
        "primaryKeyPosition": 2,
        "description": "RFC 3339 with Kyiv offset (+02:00/+03:00); normalised to UTC",
    },
    "dateCreated": {"logicalType": "timestamp"},
    "date": {"logicalType": "timestamp"},
    "tenderID": {"logicalTypeOptions": {"pattern": "^UA-\\d{4}-\\d{2}-\\d{2}-\\d{6}-[a-z]$"}},
    "status": {
        "enum": [
            "draft",
            "active.enquiries",
            "active.tendering",
            "active.pre-qualification",
            "active.pre-qualification.stand-still",
            "active.auction",
            "active.qualification",
            "active.qualification.stand-still",
            "active.awarded",
            "active",
            "complete",
            "unsuccessful",
            "cancelled",
        ]
    },
    "procurementMethod": {"enum": ["open", "selective", "limited"]},
    "mainProcurementCategory": {"enum": ["goods", "services", "works"]},
    "value.amount": {"logicalTypeOptions": {"minimum": 0}},
    "value.currency": {"logicalTypeOptions": {"pattern": "^[A-Z]{3}$"}},
    "procuringEntity.identifier.id": {"logicalTypeOptions": {"minLength": 1}},
}


def logical_type(values: set[str]) -> str:
    values = values - {"NoneType"}
    # JSON does not distinguish 5 from 5.0 reliably across API versions: treat all as number.
    if values <= {"int", "float"}:
        return "number"
    if values == {"bool"}:
        return "boolean"
    if values == {"dict"}:
        return "object"
    if values == {"list"}:
        return "array"
    return "string"


def walk(obj: Any, path: str, depth: int, out: dict[str, set[str]]) -> None:
    if depth > MAX_DEPTH:
        return
    if isinstance(obj, dict):
        for k, v in obj.items():
            p = f"{path}.{k}" if path else k
            out.setdefault(p, set()).add(type(v).__name__)
            if k not in OPAQUE:
                walk(v, p, depth + 1, out)
    elif isinstance(obj, list):
        for v in obj:
            if isinstance(v, dict):
                walk(v, path + "[]", depth, out)


def build_tree(paths: dict[str, set[str]]) -> list[dict[str, Any]]:
    def children(prefix: str) -> list[str]:
        res = []
        for p in sorted(paths):
            base = (
                p[len(prefix) :] if prefix and p.startswith(prefix) else (p if not prefix else None)
            )
            if base is None:
                continue
            if base and "." not in base:
                res.append(p)
        return res

    def node(p: str) -> dict[str, Any]:
        name = p.rsplit(".", 1)[-1]
        lt = logical_type(paths[p])
        n: dict[str, Any] = {"name": name, "logicalType": lt}
        if p in REQUIRED:
            n["required"] = True
        rules = dict(RULES.get(p, {}))
        if "enum" in rules:  # ODCS 3.2 (RFC 0033): enum entries are objects with `value`
            rules["enum"] = [{"value": v} for v in rules["enum"]]
        n.update(rules)
        if lt == "object":
            props = [node(c) for c in children(p + ".")]
            if props:
                n["properties"] = props
        elif lt == "array":
            kids = [node(c) for c in children(p + "[].")]
            n["items"] = (
                {"logicalType": "object", "properties": kids} if kids else {"logicalType": "string"}
            )
        return n

    return [node(p) for p in children("")]


def main() -> None:
    paths: dict[str, set[str]] = {}
    for f in sorted((ROOT / "tests/fixtures/prozorro").glob("tender_*.json")):
        walk(json.loads(f.read_text())["data"], "", 1, paths)
    # Optionally also learn from full payloads already in local bronze (documents included).
    for f in sorted(Path(sys.argv[1]).rglob("part-*.parquet")) if len(sys.argv) > 1 else []:
        import pyarrow.parquet as pq

        for payload in pq.read_table(f, columns=["payload"]).column("payload").to_pylist():
            walk(json.loads(payload), "", 1, paths)
    for key in OPAQUE:  # make sure top-level opaque arrays exist even if unseen
        paths.setdefault(key, {"list"})
    contract = {
        "apiVersion": "v3.2.0",
        "kind": "DataContract",
        "id": "prozorro-tender",
        "name": "Prozorro tender (raw, projected)",
        "version": "2.0.0",
        "status": "active",
        "domain": "public-procurement",
        "dataProduct": "prozorro-spend-analytics",
        "description": {
            "purpose": "Tender documents from the OpenProcurement public API "
            "(GET /api/2.5/tenders/{id}) as ingested into bronze and projected into raw.",
            "limitations": "Paths deeper than 3 levels are not tracked. Enum values are "
            "informational: an unknown value is logged, not quarantined.",
            "usage": "Validated per record at ingestion (src/psa/contracts/validate.py); "
            "drift computed per batch (src/psa/contracts/drift.py).",
        },
        "schema": [
            {
                "name": "tender",
                "physicalName": "prozorro_tenders",
                "physicalType": "table",
                "logicalType": "object",
                "dataGranularityDescription": "One row per tender version (id, dateModified)",
                "properties": build_tree(paths),
            }
        ],
    }
    yaml.safe_dump(contract, sys.stdout, allow_unicode=True, sort_keys=False, width=100)


if __name__ == "__main__":
    main()
