"""Project a tender document onto the raw data contract (typed columns + slim child JSON)."""

from __future__ import annotations

import hashlib
import json
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

import pyarrow as pa

from psa import EXTRACTOR_VERSION
from psa.sources.prozorro.feed import to_utc
from psa.sources.prozorro.models import CONTRACT_VERSION

# Keys removed from child arrays before they reach the warehouse: bulky free text, documents
# and contact persons (privacy). The full document stays in bronze `payload` (local only).
DROP_EVERYWHERE = frozenset(
    {
        "documents",
        "questions",
        "complaints",
        "requirementResponses",
        "eligibilityDocuments",
        "financialDocuments",
        "qualificationDocuments",
        "contactPoint",
        "additionalContactPoints",
        "signerInfo",
        "milestones",
        "complaintPeriod",
    }
)
# Long free text on the child element itself (item/lot/award descriptions). Nested
# descriptions such as `classification.description` (CPV name) are kept.
DROP_ON_ELEMENT = frozenset(
    {"description", "description_en", "description_ru", "title_en", "title_ru"}
)
CHILD_ARRAYS = ("items", "lots", "bids", "awards", "contracts", "cancellations")

MONEY = pa.decimal128(20, 2)
TS = pa.timestamp("us", tz="UTC")

META_FIELDS = [
    pa.field("_ingested_at", TS, nullable=False),
    pa.field("_run_id", pa.string(), nullable=False),
    pa.field("_source_url", pa.string()),
    pa.field("_http_status", pa.int16()),
    pa.field("_payload_sha256", pa.string()),
    pa.field("_contract_version", pa.string(), nullable=False),
    pa.field("_extractor_version", pa.string(), nullable=False),
]

TENDER_SCHEMA = pa.schema(
    [
        pa.field("tender_id", pa.string(), nullable=False),
        pa.field("tender_public_id", pa.string()),
        pa.field("date_modified", TS, nullable=False),
        pa.field("modified_date", pa.date32(), nullable=False),
        pa.field("date_created", TS),
        pa.field("tender_date", TS),
        pa.field("status", pa.string()),
        pa.field("procurement_method", pa.string()),
        pa.field("procurement_method_type", pa.string()),
        pa.field("main_procurement_category", pa.string()),
        pa.field("value_amount", MONEY),
        pa.field("value_currency", pa.string()),
        pa.field("value_vat_included", pa.bool_()),
        pa.field("buyer_scheme", pa.string()),
        pa.field("buyer_id", pa.string()),
        pa.field("buyer_name", pa.string()),
        pa.field("buyer_kind", pa.string()),
        pa.field("buyer_region", pa.string()),
        pa.field("buyer_locality", pa.string()),
        pa.field("tender_period_start", TS),
        pa.field("tender_period_end", TS),
        pa.field("number_of_bids", pa.int32()),
        pa.field("is_test", pa.bool_()),
        pa.field("items_json", pa.string()),
        pa.field("lots_json", pa.string()),
        pa.field("bids_json", pa.string()),
        pa.field("awards_json", pa.string()),
        pa.field("contracts_json", pa.string()),
        pa.field("cancellations_json", pa.string()),
        *META_FIELDS,
        pa.field("payload", pa.string()),
    ]
)
TENDER_KEY = ("tender_id", "date_modified")
# Columns that go to the warehouse raw layer (everything except the full payload).
RAW_COLUMNS = [f.name for f in TENDER_SCHEMA if f.name != "payload"]


def _slim(obj: Any) -> Any:
    if isinstance(obj, dict):
        return {k: _slim(v) for k, v in obj.items() if k not in DROP_EVERYWHERE}
    if isinstance(obj, list):
        return [_slim(v) for v in obj]
    return obj


def slim(elements: Any) -> Any:
    """Slim a child array: drop element-level free text, then bulky/personal keys anywhere."""
    if not isinstance(elements, list):
        return _slim(elements)
    return [
        _slim({k: v for k, v in e.items() if k not in DROP_ON_ELEMENT})
        if isinstance(e, dict)
        else e
        for e in elements
    ]


def _ts(v: Any) -> datetime | None:
    return to_utc(v) if isinstance(v, str) and v else None


def _money(v: Any) -> Decimal | None:
    if v is None:
        return None
    try:
        return Decimal(str(v)).quantize(Decimal("0.01"))
    except (InvalidOperation, ValueError):
        return None


def _json(v: Any) -> str | None:
    if not v:
        return None
    return json.dumps(slim(v), ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def payload_json(doc: dict[str, Any]) -> str:
    return json.dumps(doc, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def project(
    doc: dict[str, Any],
    *,
    run_id: str,
    ingested_at: datetime,
    source_url: str | None,
    http_status: int | None,
) -> dict[str, Any]:
    pe = doc.get("procuringEntity") or {}
    ident = pe.get("identifier") or {}
    addr = pe.get("address") or {}
    value = doc.get("value") or {}
    period = doc.get("tenderPeriod") or {}
    dm = to_utc(doc["dateModified"])
    payload = payload_json(doc)
    modified_date: date = dm.date()
    row: dict[str, Any] = {
        "tender_id": doc["id"],
        "tender_public_id": doc.get("tenderID"),
        "date_modified": dm,
        "modified_date": modified_date,
        "date_created": _ts(doc.get("dateCreated")),
        "tender_date": _ts(doc.get("date")),
        "status": doc.get("status"),
        "procurement_method": doc.get("procurementMethod"),
        "procurement_method_type": doc.get("procurementMethodType"),
        "main_procurement_category": doc.get("mainProcurementCategory"),
        "value_amount": _money(value.get("amount")),
        "value_currency": value.get("currency"),
        "value_vat_included": value.get("valueAddedTaxIncluded"),
        "buyer_scheme": ident.get("scheme"),
        "buyer_id": str(ident["id"]) if ident.get("id") is not None else None,
        "buyer_name": pe.get("name"),
        "buyer_kind": pe.get("kind"),
        "buyer_region": addr.get("region"),
        "buyer_locality": addr.get("locality"),
        "tender_period_start": _ts(period.get("startDate")),
        "tender_period_end": _ts(period.get("endDate")),
        "number_of_bids": doc.get("numberOfBids"),
        "is_test": doc.get("mode") == "test",
        **{f"{k}_json": _json(doc.get(k)) for k in CHILD_ARRAYS},
        "_ingested_at": ingested_at,
        "_run_id": run_id,
        "_source_url": source_url,
        "_http_status": http_status,
        "_payload_sha256": hashlib.sha256(payload.encode()).hexdigest(),
        "_contract_version": CONTRACT_VERSION,
        "_extractor_version": EXTRACTOR_VERSION,
        "payload": payload,
    }
    return row
