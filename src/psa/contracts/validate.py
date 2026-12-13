"""Per-record contract validation and the quarantine threshold."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

from pydantic import ValidationError

from psa.sources.prozorro.models import TenderV1


class QuarantineThresholdExceeded(RuntimeError):
    pass


@dataclass
class Quarantined:
    doc: dict[str, Any]
    reason: str


@dataclass
class ValidationResult:
    valid: list[dict[str, Any]] = field(default_factory=list)
    quarantined: list[Quarantined] = field(default_factory=list)

    @property
    def total(self) -> int:
        return len(self.valid) + len(self.quarantined)

    @property
    def quarantined_share(self) -> float:
        return len(self.quarantined) / self.total if self.total else 0.0


def _reason(err: ValidationError) -> str:
    parts = []
    for e in err.errors()[:5]:
        loc = ".".join(str(x) for x in e["loc"])
        parts.append(f"{loc}: {e['type']}")
    return "; ".join(parts)


def validate_records(docs: Iterable[dict[str, Any]]) -> ValidationResult:
    res = ValidationResult()
    for doc in docs:
        try:
            TenderV1.model_validate(doc)
        except ValidationError as err:
            res.quarantined.append(Quarantined(doc, _reason(err)))
        else:
            res.valid.append(doc)
    return res


def enforce_threshold(res: ValidationResult, max_share: float) -> None:
    if res.total and res.quarantined_share > max_share:
        raise QuarantineThresholdExceeded(
            f"{len(res.quarantined)}/{res.total} records quarantined "
            f"({res.quarantined_share:.2%} > {max_share:.2%}); "
            f"first reason: {res.quarantined[0].reason}"
        )
