"""Конвертация до проверки бюджета, включая частичную выдачу."""
from decimal import Decimal

from travel_booking.currency import convert
from travel_booking.graph import Session, build_graph
from travel_booking.providers.fixture import FixtureProvider


def test_cross_rates():
    assert convert(Decimal("1"), "GBP", "USD") == Decimal("1.28")
    assert convert(Decimal("1.005"), "EUR", "EUR") == Decimal("1.01")
    assert convert(Decimal("125"), "RUB", "CNY") == Decimal("10.00")
    assert convert(Decimal("5"), "XYZ", "USD") is None


def test_budget_in_rubles():
    session = Session(build_graph())
    state = session.send("BER FCO 15–18 мая 2027, 1 взрослый, до 44 000 RUB")
    assert state["status"] == "recommendations"
    assert len(state["options"]) == 1
    pair = state["options"][0]
    assert pair.currency == "RUB" and pair.total_price == 44000
    assert pair.flight.currency == "EUR" and pair.flight.total_price == 170
    assert "17000.00 RUB (170.00 EUR)" in state["answer"]
    smaller = session.send("Бюджет 43999,99 рублей")
    assert smaller["status"] == "over_budget"
    assert smaller["result"]["minimum_total_price"] == "44000.00"


def test_partial_cross_rate():
    class NoHotels(FixtureProvider):
        def hotels(self, request):
            raise TimeoutError

    state = Session(build_graph(NoHotels())).send("BER FCO 15–18 мая 2027, 1 взрослый, 5000 юаней")
    assert state["result"]["minimum_flight_price"] == "1360.00"
    assert "1360.00 CNY" in state["answer"]
