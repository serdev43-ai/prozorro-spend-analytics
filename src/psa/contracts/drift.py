"""Schema drift detection: observed JSON paths and types vs the versioned data contract."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

MAX_DEPTH = 3
_REPO_CONTRACTS = Path(__file__).resolve().parents[3] / "contracts"
_PACKAGED_CONTRACTS = Path(__file__).resolve().parents[1] / "_contracts"
# Editable/dev install reads the repo's contracts/; an installed wheel reads its packaged copy.
CONTRACTS_DIR = _REPO_CONTRACTS if _REPO_CONTRACTS.is_dir() else _PACKAGED_CONTRACTS

# JSON value -> ODCS logical type
_JSON_TYPES = {
    bool: "boolean",
    int: "integer",
    float: "number",
    str: "string",
    dict: "object",
    list: "array",
}
# Logical types the contract may declare for a given observed JSON type.
_COMPATIBLE = {
    "integer": {"integer", "number"},
    "number": {"number"},
    "string": {"string", "timestamp", "date"},
    "boolean": {"boolean"},
    "object": {"object"},
    "array": {"array"},
}


@dataclass(frozen=True)
class ContractField:
    path: str
    logical_type: str
    required: bool
    enum: tuple[str, ...] = ()
    opaque: bool = False  # array/object declared without children: its subtree is not tracked


@dataclass
class DriftReport:
    new_fields: Counter[str] = field(default_factory=Counter)
    missing_required: Counter[str] = field(default_factory=Counter)
    type_changes: Counter[str] = field(default_factory=Counter)
    unknown_enum_values: Counter[str] = field(default_factory=Counter)
    examples: dict[str, str] = field(default_factory=dict)

    @property
    def is_breaking(self) -> bool:
        return bool(self.missing_required or self.type_changes)

    def rows(self, run_id: str) -> list[dict[str, Any]]:
        out = []
        for change_type, counter in (
            ("new_field", self.new_fields),
            ("missing_required", self.missing_required),
            ("type_changed", self.type_changes),
            ("unknown_enum_value", self.unknown_enum_values),
        ):
            for path, cnt in sorted(counter.items()):
                out.append(
                    {
                        "run_id": run_id,
                        "json_path": path,
                        "change_type": change_type,
                        "example_value_truncated": self.examples.get(f"{change_type}:{path}"),
                        "count": cnt,
                    }
                )
        return out


def _flatten(props: list[dict[str, Any]], prefix: str, out: dict[str, ContractField]) -> None:
    for p in props:
        path = f"{prefix}{p['name']}"
        enum = tuple(str(e["value"]) for e in p.get("enum", []))
        items = p.get("items") or {}
        opaque = (p["logicalType"] == "array" and not items.get("properties")) or (
            p["logicalType"] == "object" and not p.get("properties")
        )
        out[path] = ContractField(path, p["logicalType"], bool(p.get("required")), enum, opaque)
        if p.get("properties"):
            _flatten(p["properties"], path + ".", out)
        if items.get("properties"):
            _flatten(items["properties"], path + "[].", out)


@lru_cache(maxsize=8)
def load_contract(name: str = "prozorro_tender.v2") -> dict[str, ContractField]:
    doc = yaml.safe_load((CONTRACTS_DIR / f"{name}.yaml").read_text())
    out: dict[str, ContractField] = {}
    _flatten(doc["schema"][0]["properties"], "", out)
    return out


def observed_paths(doc: Any, max_depth: int = MAX_DEPTH) -> dict[str, tuple[str, Any]]:
    """Map json_path -> (logical type, example value). Arrays of objects become `name[]`."""
    out: dict[str, tuple[str, Any]] = {}

    def walk(obj: Any, prefix: str, depth: int) -> None:
        if depth > max_depth or not isinstance(obj, dict):
            return
        for k, v in obj.items():
            if v is None:
                continue
            path = f"{prefix}{k}"
            out.setdefault(path, (_JSON_TYPES.get(type(v), "string"), v))
            if isinstance(v, dict):
                walk(v, path + ".", depth + 1)
            elif isinstance(v, list):
                for el in v:
                    if isinstance(el, dict):
                        walk(el, path + "[].", depth + 1)

    walk(doc, "", 1)
    return out


def _truncate(v: Any, n: int = 80) -> str:
    s = v if isinstance(v, str) else repr(v)
    return s[:n]


def detect(
    docs: list[dict[str, Any]], contract: dict[str, ContractField] | None = None
) -> DriftReport:
    contract = contract if contract is not None else load_contract()
    report = DriftReport()
    required_top = [f for f in contract.values() if f.required and "[]" not in f.path]
    opaque_prefixes = tuple(
        (f.path + "[]." if f.logical_type == "array" else f.path + ".")
        for f in contract.values()
        if f.opaque
    )
    for doc in docs:
        seen = observed_paths(doc)
        for path, (ltype, example) in seen.items():
            if path.startswith(opaque_prefixes):
                continue
            cf = contract.get(path)
            if cf is None:
                report.new_fields[path] += 1
                report.examples.setdefault(f"new_field:{path}", _truncate(example))
            elif cf.logical_type not in _COMPATIBLE.get(ltype, {ltype}):
                report.type_changes[path] += 1
                report.examples.setdefault(f"type_changed:{path}", f"{ltype}: {_truncate(example)}")
            elif cf.enum and str(example) not in cf.enum:
                report.unknown_enum_values[path] += 1
                report.examples.setdefault(f"unknown_enum_value:{path}", _truncate(example))
        for f in required_top:
            parent = f.path.rsplit(".", 1)[0] if "." in f.path else None
            if parent is not None and parent not in seen:
                continue  # nested requirement applies only when the parent object exists
            if f.path not in seen:
                report.missing_required[f.path] += 1
    return report
