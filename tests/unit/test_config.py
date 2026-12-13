import pytest

from psa.config import Settings

pytestmark = pytest.mark.unit


def test_defaults_are_polite() -> None:
    s = Settings(_env_file=None)
    assert s.prozorro_rps <= 5
    assert s.nbu_currency_list == ["USD", "EUR"]
    assert s.prozorro_max_tenders_per_window is None


def test_env_overrides(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("NBU_CURRENCIES", "usd, eur ,pln")
    monkeypatch.setenv("PROZORRO_MAX_TENDERS_PER_WINDOW", "200")
    monkeypatch.setenv("PROZORRO_METHOD_TYPES", "reporting,belowThreshold")
    s = Settings(_env_file=None)
    assert s.nbu_currency_list == ["USD", "EUR", "PLN"]
    assert s.prozorro_max_tenders_per_window == 200
    assert s.method_type_filter == {"reporting", "belowThreshold"}
