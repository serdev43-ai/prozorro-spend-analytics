"""Deterministic pseudonymisation of personal data in Prozorro fixtures.

The repository is public, so recorded API responses must not carry personal data:
- identifiers of individual entrepreneurs (10-digit RNOKPP under scheme UA-EDR) and their names;
- contact persons (names, emails, phones) anywhere in the document.

The fake is deterministic (same input -> same output) so joins inside tests still work.
Fake RNOKPP values start with "00000": the first five digits of a real RNOKPP encode the
birth date as days since 1900-01-01, so "00000" cannot belong to a living person.
Legal-entity codes (8-digit EDRPOU) are kept as-is.

Usage: uv run python scripts/pseudonymise_fixtures.py tests/fixtures/prozorro/*.json
"""

from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any

SALT = "psa-fixtures-v1"  # public on purpose: fixtures only need consistency, not secrecy
EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
CONTACT_KEYS = {"contactPoint", "additionalContactPoints", "signerInfo"}


def _h(value: str, n: int = 8) -> str:
    return hashlib.sha256(f"{SALT}|{value}".encode()).hexdigest()[:n]


def fake_rnokpp(real: str) -> str:
    if real.startswith("00000"):
        return real  # already fake (idempotent)
    digits = str(int(_h(real, 12), 16))[-5:].zfill(5)
    return "00000" + digits


def is_individual(identifier: dict[str, Any]) -> bool:
    ident = str(identifier.get("id", ""))
    return identifier.get("scheme") == "UA-EDR" and len(ident) == 10 and ident.isdigit()


def _fake_contact(cp: dict[str, Any]) -> dict[str, Any]:
    out = dict(cp)
    key = json.dumps(cp, sort_keys=True, ensure_ascii=False)
    for field in ("name", "name_en", "authorizedBy", "position"):
        if out.get(field):
            out[field] = f"Contact {_h(key + field, 6)}"
    if out.get("email"):
        out["email"] = f"contact-{_h(key, 6)}@example.org"
    for field in ("telephone", "faxNumber"):
        if out.get(field):
            out[field] = "+38000" + str(int(_h(key + field, 10), 16))[-7:].zfill(7)
    if out.get("iban"):
        out["iban"] = "UA00TEST" + _h(key + "iban", 10)
    return out


def pseudonymise(obj: Any) -> Any:
    if isinstance(obj, list):
        return [pseudonymise(v) for v in obj]
    if not isinstance(obj, dict):
        if isinstance(obj, str) and EMAIL_RE.search(obj):
            return EMAIL_RE.sub(lambda m: f"contact-{_h(m.group(0), 6)}@example.org", obj)
        return obj

    out: dict[str, Any] = {}
    for k, v in obj.items():
        if k in CONTACT_KEYS:
            if isinstance(v, list):
                out[k] = [_fake_contact(x) if isinstance(x, dict) else x for x in v]
            elif isinstance(v, dict):
                out[k] = _fake_contact(v)
            else:
                out[k] = v
        else:
            out[k] = pseudonymise(v)

    ident = out.get("identifier")
    if isinstance(ident, dict) and is_individual(ident):
        fake_id = fake_rnokpp(str(ident["id"]))
        label = f"ФОП {_h(fake_id, 6)}"
        out["identifier"] = {**ident, "id": fake_id}
        if "legalName" in ident:
            out["identifier"]["legalName"] = label
        if "legalName_en" in ident:
            out["identifier"]["legalName_en"] = f"Individual entrepreneur {_h(fake_id, 6)}"
        if "name" in out:
            out["name"] = label
        if "name_en" in out:
            out["name_en"] = f"Individual entrepreneur {_h(fake_id, 6)}"
    return out


def main(paths: list[str]) -> None:
    for p in map(Path, paths):
        data = json.loads(p.read_text())
        p.write_text(json.dumps(pseudonymise(data), ensure_ascii=False, indent=1) + "\n")


if __name__ == "__main__":
    main(sys.argv[1:])
