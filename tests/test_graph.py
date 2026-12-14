"""Проверки поиска, диалога и обмена между агентами."""
import json
from datetime import datetime, timezone
from decimal import Decimal
from threading import Barrier

import pytest

from evals.run import ROOT, run_case, summarize
from travel_booking.agents.orchestrator import extract
from travel_booking.graph import Session, build_graph
from travel_booking.models import TripRequest
from travel_booking.options import build_options
from travel_booking.providers.fixture import FixtureProvider, load_flights, load_hotels
from travel_booking.tools.flights import get_flight_offer_details, search_round_trip

CASES = json.loads((ROOT / "cases.json").read_text(encoding="utf8"))
FULL = CASES[0]["turns"][0]


@pytest.mark.parametrize("case", CASES, ids=lambda c: c["id"])
def test_dialog(case):
    result = run_case(case)
    assert result["passed"], result["errors"]


def test_metrics():
    assert len(CASES) == len({c["id"] for c in CASES}) == 12
    assert summarize([dict(active_seconds=i, passed=i!=1) for i in range(1,13)]) == (11/12, 12)


def test_budget_and_details():
    req = TripRequest(**extract(FULL))
    strict = req.model_copy(update={"direct_flight": "required"})
    flights = search_round_trip(strict)
    assert get_flight_offer_details("demo-flight-connection", flights) is None
    assert get_flight_offer_details(flights[0].id, flights) == flights[0]
    limited = req.model_copy(update={"budget": Decimal("440")})
    options, minimum = build_options(limited, load_flights(), load_hotels())
    assert len(options) == 1 and minimum == options[0].total_price == 440
    expired = load_hotels()[0].model_copy(update={"expires_at": datetime(2020,1,1,tzinfo=timezone.utc)})
    assert build_options(req, load_flights(), [expired]) == ([], None)


def test_parallel_join_and_protocol():
    barrier = Barrier(2, timeout=5)

    class Concurrent(FixtureProvider):
        def flights(self, request):
            barrier.wait()
            return load_flights()

        def hotels(self, request):
            barrier.wait()
            return load_hotels()

    graph = build_graph(Concurrent())
    config = {"configurable": {"thread_id": "test"}}
    events = list(graph.stream({"request": TripRequest(**extract(FULL))}, config, stream_mode="updates"))
    assert sum("join" in e for e in events) == 1
    state = graph.get_state(config).values
    assert [p.total_price for p in state["options"]] == [480, 440]
    messages = state["messages"]
    tasks = {m.reply_with: m for m in messages if m.performative == "request"}
    assert len(tasks) == 3 and len(messages) == 6
    for m in messages:
        assert m.conversation_id == "test"
        if m.in_reply_to:
            assert tasks[m.in_reply_to].receiver == m.sender


def test_dialog_changes():
    session = Session(build_graph())
    assert session.send("BER FCO")["missing_field"] == "dates"
    assert session.send("2027-05-15 2027-05-18")["missing_field"] == "adults"
    assert session.send("1")["missing_field"] == "budget"
    assert session.send("800 EUR")["options"][0].total_price == 440
    assert session.send("Только прямой")["options"][0].total_price == 480
    assert session.send("Не дальше 0,5 км от центра")["status"] == "no_matches"
    assert session.send("стоп")["status"] == "finish"


def test_failed_branches():
    class Unavailable(FixtureProvider):
        def flights(self, request):
            raise TimeoutError

    provider = Unavailable()
    state = Session(build_graph(provider)).send(FULL)
    assert state["result"]["minimum_hotel_price"] == "270.00"
    provider.hotels = provider.flights
    assert Session(build_graph(provider)).send(FULL)["status"] == "error"


def test_switch_search_mode():
    session = Session(build_graph())
    hotels = session.send("Найди отель в Риме 15–18 мая 2027, 1 взрослый, 300 EUR")
    assert hotels["flight_status"] == "skipped" and hotels["flights"] == []
    assert hotels["result"]["selected_ids"] == ["demo-hotel-centro"]
    assert hotels["request"].origin is None and "None" not in hotels["answer"]
    assert session.send("Добавь перелёт")["missing_field"] == "route"
    package = session.send("Из Берлина, бюджет 500 EUR")
    assert package["result"]["first_total_price"] == "440.00"
    flights = session.send("Теперь только авиабилеты без отеля")
    assert flights["hotel_status"] == "skipped" and flights["hotels"] == []
    assert len(flights["messages"]) == 2 and not flights["options"]
    assert flights["result"]["selected_ids"] == ["demo-flight-connection", "demo-flight-direct"]
    assert session.send("до 100 EUR")["result"]["minimum_total_price"] == "170.00"


def test_only_hotel_city_prompt():
    session = Session(build_graph())
    assert session.send("Подбери гостиницу")["missing_field"] == "city"
    assert session.send("В Риме, любые даты, 2 взрослых, 40000 RUB")["status"] == "recommendations"
