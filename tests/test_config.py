import pytest
from pydantic import ValidationError

from travel_booking.config import load_settings


@pytest.mark.parametrize("provider, expected", [("", "fixture"), ("duffel", "duffel")])
def test_provider(monkeypatch, provider, expected):
    monkeypatch.setattr("travel_booking.config.load_dotenv", lambda: None)
    monkeypatch.setenv("TRAVEL_PROVIDER", provider)
    assert load_settings().travel_provider == expected


def test_unknown_provider(monkeypatch):
    monkeypatch.setattr("travel_booking.config.load_dotenv", lambda: None)
    monkeypatch.setenv("TRAVEL_PROVIDER", "unknown")
    with pytest.raises(ValidationError):
        load_settings()
