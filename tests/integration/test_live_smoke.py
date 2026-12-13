"""Live smoke test (RUN_LIVE=1): one real feed page from the public API."""

from datetime import UTC, datetime, timedelta

import pytest

from psa.config import Settings
from psa.sources.prozorro.client import ProzorroClient

pytestmark = pytest.mark.live


def test_one_feed_page() -> None:
    s = Settings(_env_file=None)
    with ProzorroClient.from_settings(s) as c:
        page = c.feed_page(
            (datetime.now(UTC) - timedelta(days=2)).timestamp(), 10, s.prozorro_opt_fields
        )
    assert page["data"]
    assert {"id", "dateModified", "procurementMethodType"} <= set(page["data"][0])
    assert "offset" in page["next_page"]
