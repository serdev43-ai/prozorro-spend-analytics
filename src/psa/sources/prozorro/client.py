"""Prozorro (OpenProcurement) public API client."""

from __future__ import annotations

from typing import Any

from psa.config import Settings
from psa.sources.http import PoliteClient


class ProzorroClient(PoliteClient):
    @classmethod
    def from_settings(cls, s: Settings, **kwargs: Any) -> ProzorroClient:
        return cls(
            s.prozorro_base_url,
            rps=s.prozorro_rps,
            user_agent=s.user_agent,
            max_retries=s.prozorro_max_retries,
            breaker_threshold=s.prozorro_circuit_breaker_threshold,
            timeout_s=s.prozorro_timeout_s,
            **kwargs,
        )

    def feed_page(
        self, offset: str | float, limit: int, opt_fields: str = "", descending: bool = False
    ) -> dict[str, Any]:
        params: dict[str, Any] = {"offset": offset, "limit": limit}
        if opt_fields:
            params["opt_fields"] = opt_fields
        if descending:
            params["descending"] = 1
        resp = self.get("/tenders", params)
        resp.raise_for_status()
        page: dict[str, Any] = resp.json()
        return page

    def tender(self, tender_id: str) -> tuple[int, dict[str, Any] | None, str]:
        """Return (status_code, tender document or None on 404, source url)."""
        resp = self.get(f"/tenders/{tender_id}")
        url = str(resp.url)
        if resp.status_code == 404:
            return 404, None, url
        resp.raise_for_status()
        doc: dict[str, Any] = resp.json()["data"]
        return resp.status_code, doc, url
