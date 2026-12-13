"""The repository is public: recorded fixtures must not carry personal data."""

import json
import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit
FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
PHONE = re.compile(r"\+?380\d{9}")


def _walk(obj, path=""):  # type: ignore[no-untyped-def]
    if isinstance(obj, dict):
        ident = obj.get("identifier")
        if isinstance(ident, dict) and ident.get("scheme") == "UA-EDR":
            yield path, str(ident.get("id", ""))
        for k, v in obj.items():
            yield from _walk(v, f"{path}.{k}")
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from _walk(v, f"{path}[{i}]")


@pytest.mark.parametrize(
    "path", sorted((FIXTURES / "prozorro").glob("*.json")), ids=lambda p: p.name
)
def test_no_personal_data(path: Path) -> None:
    text = path.read_text()
    for _, ident in _walk(json.loads(text)):
        if len(ident) == 10:
            assert ident.startswith("00000"), f"real RNOKPP-like id in {path.name}"
    assert all(e.endswith("@example.org") for e in EMAIL.findall(text))
    assert all(p.startswith("+38000") for p in PHONE.findall(text))
