"""Alerts to Telegram; without TELEGRAM_* settings they are only logged.

Kept free of Airflow imports so that it is unit-testable and usable from the CLI. The Airflow
callbacks in dags/_common.py turn a task context into the plain fields used here.
"""

from __future__ import annotations

import html
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

import httpx

from psa.config import Settings
from psa.logging import get_logger

log = get_logger(__name__)
TELEGRAM_API = "https://api.telegram.org"
MAX_LEN = 4000  # Telegram limit is 4096 characters per message


@dataclass(frozen=True)
class TaskFailure:
    dag_id: str
    task_id: str
    run_id: str
    try_number: int
    max_tries: int
    log_url: str | None
    exception: str | None

    def render(self) -> str:
        e = html.escape(self.exception or "")[:1500]
        lines = [
            f"🔴 <b>{html.escape(self.dag_id)}.{html.escape(self.task_id)}</b> failed",
            f"run: <code>{html.escape(self.run_id)}</code>",
            f"try: {self.try_number}/{self.max_tries}",
        ]
        if e:
            lines.append(f"error: <code>{e}</code>")
        if self.log_url:
            lines.append(f'<a href="{html.escape(self.log_url)}">log</a>')
        return "\n".join(lines)


def render_success(dag_id: str, run_id: str, counts: Mapping[str, int]) -> str:
    rows = "\n".join(f"{html.escape(k)}: {v:,}".replace(",", " ") for k, v in counts.items())
    return (
        f"🟢 <b>{html.escape(dag_id)}</b> succeeded\nrun: <code>{html.escape(run_id)}</code>\n"
        f"<pre>{rows}</pre>"
    )


def render_freshness(rows: Sequence[Mapping[str, Any]]) -> str | None:
    """Message for tables whose freshness status is not `ok` (rows of marts.ops_freshness)."""
    stale = [r for r in rows if r["freshness_status"] != "ok"]
    if not stale:
        return None
    icon = "🔴" if any(r["freshness_status"] == "error" for r in stale) else "🟠"
    lines = [f"{icon} <b>freshness</b>: {len(stale)} table(s) late"]
    for r in stale:
        lag = r["pipeline_lag_h"]
        lag_txt = "no data" if lag is None else f"{lag:.1f} h since last ingestion"
        data_lag = r.get("data_lag_h")
        data_txt = "" if data_lag is None else f", newest record {data_lag:.1f} h old"
        lines.append(
            f"{html.escape(str(r['table_name']))}: <b>{r['freshness_status']}</b>, {lag_txt}"
            f"{data_txt} (warn {r['warn_after_h']} h, error {r['error_after_h']} h)"
        )
    return "\n".join(lines)


def send(settings: Settings, text: str, *, transport: httpx.BaseTransport | None = None) -> bool:
    """Send an HTML message. Never raises: an alert must not fail the pipeline it reports on."""
    if not (settings.telegram_bot_token and settings.telegram_chat_id):
        log.warning("alert_not_sent_no_telegram_config", text=text)
        return False
    url = f"{TELEGRAM_API}/bot{settings.telegram_bot_token}/sendMessage"
    try:
        with httpx.Client(timeout=10, transport=transport) as client:
            r = client.post(
                url,
                json={
                    "chat_id": settings.telegram_chat_id,
                    "text": text[:MAX_LEN],
                    "parse_mode": "HTML",
                    "disable_web_page_preview": True,
                },
            )
        r.raise_for_status()
        return True
    except httpx.HTTPError as exc:
        # The token is part of the URL: log only the error type, never the request.
        log.error("alert_send_failed", error_type=type(exc).__name__)
        return False
