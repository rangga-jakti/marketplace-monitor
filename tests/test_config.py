"""Environment parsing tests for config.settings helpers."""

import pytest

from config.settings import _env_float, _env_int


def test_env_int_default_and_value(monkeypatch):
    monkeypatch.delenv("SCRAPE_INTERVAL_MINUTES", raising=False)
    assert _env_int("SCRAPE_INTERVAL_MINUTES", 60) == 60
    monkeypatch.setenv("SCRAPE_INTERVAL_MINUTES", "15")
    assert _env_int("SCRAPE_INTERVAL_MINUTES", 60) == 15


def test_env_int_invalid_names_the_variable(monkeypatch):
    monkeypatch.setenv("SCRAPE_INTERVAL_MINUTES", "abc")
    with pytest.raises(ValueError, match="SCRAPE_INTERVAL_MINUTES"):
        _env_int("SCRAPE_INTERVAL_MINUTES", 60)


def test_env_int_rejects_non_positive(monkeypatch):
    monkeypatch.setenv("REQUEST_TIMEOUT", "0")
    with pytest.raises(ValueError, match="REQUEST_TIMEOUT"):
        _env_int("REQUEST_TIMEOUT", 30)


def test_env_float_invalid_names_the_variable(monkeypatch):
    monkeypatch.setenv("PRICE_DROP_THRESHOLD", "high")
    with pytest.raises(ValueError, match="PRICE_DROP_THRESHOLD"):
        _env_float("PRICE_DROP_THRESHOLD", 5.0)
