import json

import httpx
import pytest

from psa.config import Settings
from psa.ops.alerts import TaskFailure, render_success, send

pytestmark = pytest.mark.unit

FAILURE = TaskFailure(
    dag_id="prozorro_ingest",
    task_id="ingest_window",
    run_id="scheduled__2026-12-10T00:00:00+00:00",
    try_number=2,
    max_tries=4,
    log_url="http://localhost:8080/dags/prozorro_ingest/runs/x",
    exception="QuarantineThresholdExceeded: 7/561 <records>",
)


def test_failure_message_contains_context_and_escapes_html() -> None:
    text = FAILURE.render()
    assert "prozorro_ingest.ingest_window" in text
    assert "try: 2/4" in text
    assert "&lt;records&gt;" in text
    assert 'href="http://localhost:8080' in text


def test_success_message_lists_counts() -> None:
    text = render_success("dbt_build", "r1", {"fct_tenders": 3016, "fct_contracts": 2650})
    assert "fct_tenders: 3 016" in text


def test_without_config_alert_is_only_logged() -> None:
    s = Settings(_env_file=None, telegram_bot_token=None, telegram_chat_id=None)
    assert send(s, "x") is False


def test_sends_to_telegram_api() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"ok": True})

    s = Settings(_env_file=None, telegram_bot_token="123:abc", telegram_chat_id="42")
    assert send(s, FAILURE.render(), transport=httpx.MockTransport(handler)) is True
    assert seen[0].url.path == "/bot123:abc/sendMessage"
    body = json.loads(seen[0].content)
    assert body["chat_id"] == "42" and body["parse_mode"] == "HTML"


def test_telegram_error_does_not_raise() -> None:
    s = Settings(_env_file=None, telegram_bot_token="123:abc", telegram_chat_id="42")
    t = httpx.MockTransport(lambda r: httpx.Response(401, json={"ok": False}))
    assert send(s, "x", transport=t) is False
