"""Динамические даты в демонстрационном каталоге."""
from datetime import date, timedelta
from decimal import Decimal

from travel_booking.agents.orchestrator import dates, extract
from travel_booking.graph import Session, build_graph
from travel_booking.models import TripRequest
from travel_booking.options import build_options
from travel_booking.providers.fixture import load_flights, load_hotels
from travel_booking.tools.flights import search_round_trip
from travel_booking.tools.hotels import search_hotels


def test_any_dates_after_question():
    session = Session(build_graph())
    assert session.send("BER FCO 1 взрослый 800 EUR")["missing_field"] == "dates"
    state = session.send("Любые")
    assert state["status"] == "recommendations" and state["flexible"]
    assert state["request"].depart_on is None and state["request"].return_on is None
    assert {f.id for f in state["flights"]} == {
        f.id for f in load_flights() if f.origin == "BER" and f.destination == "FCO" and f.adults == 1}
    assert {h.id for h in state["hotels"]} == {
        h.id for h in load_hotels() if h.city == "Rome" and h.adults == 1}
    pairs, _ = build_options(state["request"], state["flights"], state["hotels"])
    assert {p.flight.depart_on.month for p in pairs} == {1, 3, 5, 6, 7, 9}
    assert all((p.flight.depart_on, p.flight.return_on) == (p.hotel.check_in, p.hotel.check_out)
               for p in pairs)
    assert all(str(p.hotel.check_in) in state["answer"] for p in state["options"])
    assert state["options"][0].total_price == Decimal("348.60")
    limited = session.send("теперь бюджет 100 EUR")
    assert limited["status"] == "over_budget" and limited["flexible"]
    assert limited["result"]["minimum_total_price"] == "348.60"
    fixed = session.send("15–18 мая 2027")
    assert not fixed["flexible"] and fixed["request"].depart_on == date(2027, 5, 15)


def test_any_dates_before_other_fields():
    session = Session(build_graph())
    assert session.send("BER FCO любые даты")["missing_field"] == "adults"
    assert session.send("1")["missing_field"] == "budget"
    assert session.send("800 EUR")["status"] == "recommendations"


def test_switch_from_specific_to_any_dates():
    session = Session(build_graph())
    session.send("BER FCO 12–19 апреля 2028, один взрослый 800 EUR")
    state = session.send("Даты любые")
    assert state["status"] == "recommendations" and "даты: любые" in state["summary"]
    assert all("@" not in p.id for p in state["options"])
    assert session.send("Теперь в Париж")["status"] == "no_matches"


def test_arbitrary_dates_and_nightly_rate():
    req = TripRequest(**extract("BER FCO 28 февраля по 1 марта 2028, два взрослых, 900 EUR"))
    flights = search_round_trip(req)
    hotels = search_hotels(req)
    assert flights and hotels
    assert all(f.arrival_at_destination.date() == req.depart_on for f in flights)
    assert all(h.check_out == req.return_on and h.adults == 2 for h in hotels)
    one_night = req.model_copy(update={"return_on": date(2028, 2, 29)})
    assert hotels[0].total_price == 2 * search_hotels(one_night)[0].total_price
    assert search_round_trip(req, []) == [] and search_hotels(req, []) == []


def test_summer_offset_changes_during_stay():
    req = TripRequest(**extract("BER FCO 27–30 марта 2027, 1 взрослый, 800 EUR"))
    flight = search_round_trip(req)[0]
    assert flight.arrival_at_destination.utcoffset() == timedelta(hours=1)
    assert flight.departure_from_destination.utcoffset() == timedelta(hours=2)


def test_relative_and_changed_dates():
    assert dates("завтра на неделю") == [date.today() + timedelta(days=n) for n in (1, 8)]
    session = Session(build_graph())
    state = session.send("Из Москвы в Пекин завтра на неделю, один взрослый, бюджет 2000 USD")
    assert len(state["options"]) == 3
    totals = [o.total_price for o in state["options"]]
    assert totals == sorted(totals)
    assert session.send("10–10 августа 2028")["missing_field"] == "dates"
    updated = session.send("10–12 августа 2028")
    assert updated["options"][0].hotel.check_in == date(2028, 8, 10)
    assert updated["options"][0].flight.return_on == date(2028, 8, 12)
