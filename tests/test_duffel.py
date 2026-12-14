"""Все запросы к внешнему провайдеру перехватываются локально."""
import json

import httpx
import pytest

from travel_booking.__main__ import make_provider
from travel_booking.config import Settings
from travel_booking.graph import Session, build_graph
from travel_booking.providers.duffel import DuffelProvider


def test_missing_token():
    with pytest.raises(SystemExit):
        make_provider(Settings(travel_provider="Duffel"))


def test_mock_search():
    airports = [{"iata_code": code, "time_zone": zone}
                for code, zone in [("BER", "Europe/Berlin"), ("FCO", "Europe/Rome")]]
    flight = {"id": "off_test", "total_amount": "210.00", "total_currency": "EUR",
              "passengers": [{}], "tax_amount": "10", "slices": [
                  {"segments": [{"origin": airports[i], "destination": airports[1-i],
                                 "departing_at": day+"T10:00:00", "arriving_at": day+"T12:00:00"}]}
                  for i, day in enumerate(["2027-05-15", "2027-05-18"])]}
    calls = []

    def handler(req):
        calls.append(req.url.path)
        assert req.headers["Duffel-Version"] == "v2"
        if req.method == "GET":
            assert req.url.path == "/air/offers/off_test"
            data = dict(flight, total_amount="215.00")
        else:
            body = json.loads(req.content)["data"]
            if req.url.path == "/air/offer_requests":
                assert len(body["slices"]) == 2
                data = {"offers": [flight]}
            else:
                rate = dict(total_currency="EUR", total_amount="270", tax_amount="20", fee_amount="0")
                hotel = dict(name="Test", location=body["location"], rooms=[{"rates": [rate]}])
                data = {"results": [dict(body, id="stay", accommodation=hotel,
                                         cheapest_rate_currency="EUR", cheapest_rate_total_amount="270")]}
        return httpx.Response(200, json={"data": data})

    provider = DuffelProvider("mock", httpx.MockTransport(handler))
    state = Session(build_graph(provider)).send("BER FCO 15–18 мая 2027 1 взрослый 800 EUR")
    assert state["options"][0].total_price == 485
    assert len(calls) == 3 and "/stays/search" in calls
    assert state["flights"][0].arrival_at_destination.utcoffset().total_seconds() == 7200
