"""Polite HTTP client shared by all sources: token-bucket rate limit, retries, circuit breaker."""

from __future__ import annotations

import random
import threading
import time
from collections import Counter
from collections.abc import Callable, Mapping
from email.utils import parsedate_to_datetime
from typing import Any

import httpx
from tenacity import (
    RetryCallState,
    Retrying,
    retry_if_exception_type,
    stop_after_attempt,
)

from psa.logging import get_logger
from psa.sources.faults import FaultConfig, FaultInjectingTransport

RETRYABLE_STATUS = {429, 500, 502, 503, 504}
MAX_RETRY_AFTER_S = 120.0

log = get_logger(__name__)


class TokenBucket:
    """Blocking token bucket: at most `rate` acquisitions per second, bursts up to `capacity`."""

    def __init__(
        self,
        rate: float,
        capacity: float | None = None,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.rate = rate
        self.capacity = capacity if capacity is not None else max(1.0, rate)
        self._tokens = self.capacity
        self._clock = clock
        self._sleep = sleep
        self._last = clock()
        self._lock = threading.Lock()

    def acquire(self) -> float:
        """Take one token, sleeping if needed. Returns seconds waited."""
        with self._lock:
            now = self._clock()
            self._tokens = min(self.capacity, self._tokens + (now - self._last) * self.rate)
            self._last = now
            wait = 0.0
            if self._tokens < 1:
                wait = (1 - self._tokens) / self.rate
                self._sleep(wait)
                self._last = self._clock()
                self._tokens = 0.0
            else:
                self._tokens -= 1
            return wait


class CircuitOpenError(RuntimeError):
    """Too many consecutive failures: stop hammering the API."""


class CircuitBreaker:
    def __init__(self, threshold: int) -> None:
        self.threshold = threshold
        self.consecutive_failures = 0

    @property
    def is_open(self) -> bool:
        return self.consecutive_failures >= self.threshold

    def check(self) -> None:
        if self.is_open:
            raise CircuitOpenError(
                f"circuit open after {self.consecutive_failures} consecutive failures"
            )

    def record_success(self) -> None:
        self.consecutive_failures = 0

    def record_failure(self) -> None:
        self.consecutive_failures += 1


class RetryableHTTPError(Exception):
    def __init__(self, status: int, url: str, retry_after: float | None) -> None:
        super().__init__(f"HTTP {status} for {url}")
        self.status = status
        self.retry_after = retry_after


def parse_retry_after(value: str | None) -> float | None:
    """Retry-After is either delta-seconds or an HTTP date."""
    if not value:
        return None
    try:
        return max(0.0, float(value))
    except ValueError:
        pass
    try:
        dt = parsedate_to_datetime(value)
    except (TypeError, ValueError):
        return None
    return max(0.0, dt.timestamp() - time.time())


class PoliteClient:
    """httpx.Client wrapper; every request goes through the limiter, retries and breaker."""

    def __init__(
        self,
        base_url: str,
        *,
        rps: float,
        user_agent: str,
        max_retries: int = 6,
        breaker_threshold: int = 10,
        timeout_s: float = 30.0,
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
        backoff_base_s: float = 1.0,
        backoff_max_s: float = 60.0,
        faults: FaultConfig | None = None,
    ) -> None:
        faults = faults if faults is not None else FaultConfig.from_env()
        inner = transport or httpx.HTTPTransport(retries=0)
        if faults.any_http_enabled:
            inner = FaultInjectingTransport(inner, faults)
        # Cookies persist in the client session (Prozorro sets a SESSION cookie for read
        # consistency across replicas).
        self.client = httpx.Client(
            base_url=base_url,
            headers={"User-Agent": user_agent, "Accept": "application/json"},
            timeout=timeout_s,
            transport=inner,
            follow_redirects=True,
        )
        self.limiter = TokenBucket(rps, sleep=sleep)
        self.breaker = CircuitBreaker(breaker_threshold)
        self.max_retries = max_retries
        self._sleep = sleep
        self._backoff_base = backoff_base_s
        self._backoff_max = backoff_max_s
        self.stats: Counter[str] = Counter()

    def close(self) -> None:
        self.client.close()

    def __enter__(self) -> PoliteClient:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def _wait(self, state: RetryCallState) -> float:
        exc = state.outcome.exception() if state.outcome else None
        if isinstance(exc, RetryableHTTPError) and exc.retry_after is not None:
            return min(exc.retry_after, MAX_RETRY_AFTER_S)
        # exponential backoff with full jitter
        cap = min(self._backoff_max, self._backoff_base * 2 ** (state.attempt_number - 1))
        return random.uniform(0, cap)

    def _before_sleep(self, state: RetryCallState) -> None:
        self.stats["retries"] += 1
        exc = state.outcome.exception() if state.outcome else None
        log.warning(
            "http_retry",
            attempt=state.attempt_number,
            error=str(exc),
            sleep_s=round(state.upcoming_sleep, 2),
        )

    def _send(self, path: str, params: Mapping[str, Any] | None) -> httpx.Response:
        self.breaker.check()
        self.limiter.acquire()
        self.stats["requests"] += 1
        try:
            resp = self.client.get(path, params=params)
        except (httpx.TimeoutException, httpx.TransportError):
            self.stats["timeouts"] += 1
            self.breaker.record_failure()
            raise
        if resp.status_code in RETRYABLE_STATUS:
            self.stats[f"http_{resp.status_code}"] += 1
            self.breaker.record_failure()
            raise RetryableHTTPError(
                resp.status_code, str(resp.url), parse_retry_after(resp.headers.get("Retry-After"))
            )
        self.breaker.record_success()
        return resp

    def get(self, path: str, params: Mapping[str, Any] | None = None) -> httpx.Response:
        """GET with retries. 404 and other non-retryable codes are returned to the caller."""
        retrying = Retrying(
            stop=stop_after_attempt(self.max_retries),
            wait=self._wait,
            retry=retry_if_exception_type(
                (RetryableHTTPError, httpx.TimeoutException, httpx.TransportError)
            ),
            before_sleep=self._before_sleep,
            sleep=self._sleep,
            reraise=True,
        )
        resp: httpx.Response = retrying(self._send, path, params)
        return resp
