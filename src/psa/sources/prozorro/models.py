"""Pydantic v2 mirror of contracts/prozorro_tender.v2.yaml (required fields only).

`extra="allow"` keeps the models forward-compatible: new API fields never break validation;
they are reported by the drift detector instead. A unit test keeps the required paths here in
sync with the YAML contract.
"""

from __future__ import annotations

import types
from typing import Union, get_args, get_origin

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

CONTRACT_VERSION = "prozorro_tender.v2"


class _Open(BaseModel):
    model_config = ConfigDict(extra="allow")


class Value(_Open):
    amount: float = Field(ge=0)
    currency: str = Field(pattern=r"^[A-Z]{3}$")


class Identifier(_Open):
    id: str = Field(min_length=1)


class ProcuringEntity(_Open):
    identifier: Identifier


class TenderV1(_Open):
    id: str = Field(pattern=r"^[0-9a-f]{32}$")
    tenderID: str  # noqa: N815 - API field name
    dateModified: AwareDatetime  # noqa: N815
    status: str
    procurementMethod: str  # noqa: N815
    procurementMethodType: str  # noqa: N815
    # Optional since v2: `reporting` tenders may have no expected value (ADR-0011).
    value: Value | None = None
    procuringEntity: ProcuringEntity  # noqa: N815


def _model_of(ann: object) -> type[BaseModel] | None:
    if isinstance(ann, type) and issubclass(ann, BaseModel):
        return ann
    if get_origin(ann) in (Union, types.UnionType):
        for arg in get_args(ann):
            if isinstance(arg, type) and issubclass(arg, BaseModel):
                return arg
    return None


def required_paths(model: type[BaseModel] = TenderV1, prefix: str = "") -> set[str]:
    """Dotted paths of required fields (nested ones count when their parent is present)."""
    out: set[str] = set()
    for name, f in model.model_fields.items():
        path = f"{prefix}{name}"
        if f.is_required():
            out.add(path)
        sub = _model_of(f.annotation)
        if sub is not None:
            out |= required_paths(sub, path + ".")
    return out
