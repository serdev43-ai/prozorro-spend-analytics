"""National Bank of Ukraine FX rates: one request per date range (all currencies, all days).

Verified 2026-12-13 (docs/sources.md): `NBU_Exchange/exchange_site?start=&end=&json` returns every
calendar day in [start, end] inclusive, weekends and holidays included (rate carried over from
the last business day, `calcdate` shows when it was computed), for all ~45 currencies unless
`valcode` is given. `rate_per_unit` = rate / units (UAH per 1 unit of currency).
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any

import pyarrow as pa

from psa import EXTRACTOR_VERSION
from psa.config import Settings
from psa.sources.http import PoliteClient
from psa.sources.prozorro.project import META_FIELDS

CONTRACT_VERSION = "nbu_fx_rate.v1"
RANGE_PATH = "/NBU_Exchange/exchange_site"

FX_SCHEMA = pa.schema(
    [
        pa.field("rate_date", pa.date32(), nullable=False),
        pa.field("currency_code", pa.string(), nullable=False),
        pa.field("currency_numeric", pa.int32()),
        pa.field("currency_name", pa.string()),
        pa.field("currency_name_en", pa.string()),
        pa.field("rate_uah", pa.decimal128(18, 6), nullable=False),
        pa.field("units", pa.int32()),
        pa.field("calc_date", pa.date32()),
        *META_FIELDS,
    ]
)
FX_KEY = ("rate_date", "currency_code")


def _d(s: str | None) -> date | None:
    return datetime.strptime(s, "%d.%m.%Y").date() if s else None


class NbuClient(PoliteClient):
    @classmethod
    def from_settings(cls, s: Settings, **kwargs: Any) -> NbuClient:
        # One request per range: rate limit is irrelevant, keep it gentle anyway.
        return cls(s.nbu_base_url, rps=1.0, user_agent=s.user_agent, **kwargs)

    def fetch_range(self, start: date, end_exclusive: date) -> tuple[list[dict[str, Any]], str]:
        params = {
            "start": start.strftime("%Y%m%d"),
            "end": (end_exclusive - timedelta(days=1)).strftime("%Y%m%d"),
            "sort": "exchangedate",
            "order": "asc",
            "json": "",
        }
        resp = self.get(RANGE_PATH, params)
        resp.raise_for_status()
        data: list[dict[str, Any]] = resp.json()
        return data, str(resp.url)


def project_rates(
    raw: list[dict[str, Any]],
    currencies: list[str],
    *,
    run_id: str,
    ingested_at: datetime,
    source_url: str,
) -> list[dict[str, Any]]:
    wanted = {c.upper() for c in currencies}
    rows = []
    for r in raw:
        if r.get("cc") not in wanted:
            continue
        per_unit = r.get("rate_per_unit")
        if per_unit is None:
            per_unit = Decimal(str(r["rate"])) / Decimal(str(r.get("units") or 1))
        rows.append(
            {
                "rate_date": _d(r["exchangedate"]),
                "currency_code": r["cc"],
                "currency_numeric": r.get("r030"),
                "currency_name": r.get("txt"),
                "currency_name_en": r.get("enname"),
                "rate_uah": Decimal(str(per_unit)).quantize(Decimal("0.000001")),
                "units": r.get("units"),
                "calc_date": _d(r.get("calcdate")),
                "_ingested_at": ingested_at,
                "_run_id": run_id,
                "_source_url": source_url,
                "_http_status": 200,
                "_payload_sha256": None,
                "_contract_version": CONTRACT_VERSION,
                "_extractor_version": EXTRACTOR_VERSION,
            }
        )
    return rows
