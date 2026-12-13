import httpx
import pytest

from psa.sources.faults import FaultConfig
from psa.sources.http import (
    CircuitOpenError,
    PoliteClient,
    RetryableHTTPError,
    TokenBucket,
    parse_retry_after,
)

pytestmark = pytest.mark.unit


class FakeClock:
    def __init__(self) -> None:
        self.t = 0.0
        self.sleeps: list[float] = []

    def now(self) -> float:
        return self.t

    def sleep(self, s: float) -> None:
        self.sleeps.append(s)
        self.t += s


def make_client(handler, sleeps: list[float] | None = None, **kw) -> PoliteClient:  # type: ignore[no-untyped-def]
    rec = sleeps if sleeps is not None else []
    return PoliteClient(
        "https://api.test",
        rps=1000,
        user_agent="test",
        transport=httpx.MockTransport(handler),
        sleep=rec.append,
        faults=FaultConfig(),
        **kw,
    )


def test_token_bucket_limits_rate() -> None:
    clock = FakeClock()
    bucket = TokenBucket(rate=5, capacity=1, clock=clock.now, sleep=clock.sleep)
    for _ in range(11):
        bucket.acquire()
    # first token is free, the other 10 cost 1/5 s each
    assert clock.t == pytest.approx(2.0)


def test_retry_after_parsing() -> None:
    assert parse_retry_after("3") == 3.0
    assert parse_retry_after(None) is None
    assert parse_retry_after("garbage") is None
    assert parse_retry_after("Wed, 21 Oct 2015 07:28:00 GMT") == 0.0  # in the past


def test_retries_429_honouring_retry_after() -> None:
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] < 3:
            return httpx.Response(429, headers={"Retry-After": "7"})
        return httpx.Response(200, json={"ok": True})

    sleeps: list[float] = []
    client = make_client(handler, sleeps)
    resp = client.get("/x")
    assert resp.json() == {"ok": True}
    assert calls["n"] == 3
    assert sleeps.count(7.0) == 2
    assert client.stats["retries"] == 2
    assert client.stats["http_429"] == 2


def test_gives_up_after_max_retries() -> None:
    client = make_client(lambda r: httpx.Response(503), max_retries=4)
    with pytest.raises(RetryableHTTPError):
        client.get("/x")
    assert client.stats["requests"] == 4


def test_timeouts_are_retried() -> None:
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] == 1:
            raise httpx.ReadTimeout("slow", request=request)
        return httpx.Response(200, json={})

    client = make_client(handler)
    assert client.get("/x").status_code == 200
    assert client.stats["timeouts"] == 1


def test_circuit_breaker_opens() -> None:
    client = make_client(lambda r: httpx.Response(500), max_retries=3, breaker_threshold=5)
    with pytest.raises(RetryableHTTPError):
        client.get("/a")  # 3 failures
    with pytest.raises(CircuitOpenError):
        client.get("/b")  # 2 more failures -> open -> third attempt refused
    assert client.breaker.is_open


def test_404_is_returned_not_retried() -> None:
    client = make_client(lambda r: httpx.Response(404))
    assert client.get("/missing").status_code == 404
    assert client.stats["requests"] == 1


def test_injected_faults_are_survived() -> None:
    faults = FaultConfig(http_429_rate=0.15, http_500_rate=0.1, timeout_rate=0.05, seed=7)
    client = PoliteClient(
        "https://api.test",
        rps=1000,
        user_agent="t",
        transport=httpx.MockTransport(lambda r: httpx.Response(200, json={})),
        sleep=lambda s: None,
        faults=faults,
        max_retries=10,
        breaker_threshold=50,
    )
    for _ in range(30):
        assert client.get("/x").status_code == 200
    assert client.stats["retries"] > 0
