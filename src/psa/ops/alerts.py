"""Alerts to Telegram; without TELEGRAM_* settings they are only logged.

Kept free of Airflow imports so that it is unit-testable and usable from the CLI. The Airflow
callbacks in dags/_common.py turn a task context into the plain fields used here.
"""

from __future__ import annotations

import html
from collections.abc import Mapping
from dataclasses import dataclass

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
