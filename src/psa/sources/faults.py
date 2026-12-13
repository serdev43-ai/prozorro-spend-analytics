"""Fault injection for failure drills (docs/runbook.md). Everything is OFF by default.

Env flags:
    FAULT_HTTP_429_RATE   share of requests answered with 429 + Retry-After: 1
    FAULT_HTTP_500_RATE   share of requests answered with 500
    FAULT_TIMEOUT_RATE    share of requests raising a read timeout
    FAULT_DRIFT_RATE      share of tender records whose required `procurementMethodType`
                          is renamed (applied after fetch, see pipeline.py)
    FAULT_DUPLICATE_PAGES 1 = every feed page is served twice (tests feed dedup)
    FAULT_KILL_AFTER_N    raise after N detail fetches (simulates a crash mid-window)
    FAULT_SEED            RNG seed for reproducible drills
"""

from __future__ import annotations

import os
import random
from dataclasses import dataclass, field

import httpx


class InjectedCrash(RuntimeError):
    """Raised by FAULT_KILL_AFTER_N to simulate a process dying mid-window."""


def _f(name: str) -> float:
    return float(os.environ.get(name, "0") or 0)


@dataclass
class FaultConfig:
    http_429_rate: float = 0.0
    http_500_rate: float = 0.0
    timeout_rate: float = 0.0
    drift_rate: float = 0.0
    duplicate_pages: bool = False
    kill_after_n: int = 0
    seed: int = 42
    rng: random.Random = field(init=False, repr=False)

    def __post_init__(self) -> None:
        self.rng = random.Random(self.seed)

    @classmethod
    def from_env(cls) -> FaultConfig:
        return cls(
            http_429_rate=_f("FAULT_HTTP_429_RATE"),
            http_500_rate=_f("FAULT_HTTP_500_RATE"),
            timeout_rate=_f("FAULT_TIMEOUT_RATE"),
            drift_rate=_f("FAULT_DRIFT_RATE"),
            duplicate_pages=os.environ.get("FAULT_DUPLICATE_PAGES", "0") == "1",
            kill_after_n=int(_f("FAULT_KILL_AFTER_N")),
            seed=int(_f("FAULT_SEED") or 42),
        )

    @property
    def any_http_enabled(self) -> bool:
        return (self.http_429_rate + self.http_500_rate + self.timeout_rate) > 0

    @property
    def any_enabled(self) -> bool:
        return (
            self.any_http_enabled
            or self.drift_rate > 0
            or self.duplicate_pages
            or self.kill_after_n > 0
        )


class FaultInjectingTransport(httpx.BaseTransport):
    def __init__(self, inner: httpx.BaseTransport, cfg: FaultConfig) -> None:
        self.inner = inner
        self.cfg = cfg

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        roll = self.cfg.rng.random()
        c = self.cfg
        if roll < c.timeout_rate:
            raise httpx.ReadTimeout("injected timeout", request=request)
        roll -= c.timeout_rate
        if roll < c.http_429_rate:
            return httpx.Response(429, headers={"Retry-After": "1"}, request=request)
        roll -= c.http_429_rate
        if roll < c.http_500_rate:
            return httpx.Response(500, request=request)
        return self.inner.handle_request(request)

    def close(self) -> None:
        self.inner.close()
