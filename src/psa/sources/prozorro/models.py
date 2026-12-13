"""Pydantic v2 mirror of contracts/prozorro_tender.v1.yaml (required fields only).

`extra="allow"` keeps the models forward-compatible: new API fields never break validation;
they are reported by the drift detector instead. A unit test keeps the required paths here in
sync with the YAML contract.
"""

from __future__ import annotations

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

CONTRACT_VERSION = "prozorro_tender.v1"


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
    value: Value
    procuringEntity: ProcuringEntity  # noqa: N815


def required_paths(model: type[BaseModel] = TenderV1, prefix: str = "") -> set[str]:
    """Dotted paths of required fields, used to cross-check the YAML contract."""
    out: set[str] = set()
    for name, f in model.model_fields.items():
        if not f.is_required():
            continue
        path = f"{prefix}{name}"
        out.add(path)
        ann = f.annotation
        if isinstance(ann, type) and issubclass(ann, BaseModel):
            out |= required_paths(ann, path + ".")
    return out
