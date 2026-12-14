from travel_booking.models import FlightOffer, HotelOffer
from travel_booking.providers.fixture import load_flights, load_hotels
from travel_booking.tools.hotels import CITIES


def test_catalogs(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    flights = load_flights()
    hotels = load_hotels()
    assert flights and all(isinstance(item, FlightOffer) for item in flights)
    assert hotels and all(isinstance(item, HotelOffer) for item in hotels)


def test_csv_coverage():
    flights, hotels = load_flights(), load_hotels()
    assert len(flights) == len({f.id for f in flights}) == 500
    assert len(hotels) == len({h.id for h in hotels}) == 500
    assert len({(f.origin, f.destination) for f in flights}) == 10
    assert {f.adults for f in flights} == {1, 2}
    assert all(o.total_price > 0 and o.mandatory_fees_included for o in flights + hotels)
    assert all(f.depart_on == f.arrival_at_destination.date() and
               f.return_on == f.departure_from_destination.date() for f in flights)
    assert {(CITIES[f.destination], f.depart_on, f.return_on, f.adults, f.currency)
            for f in flights} == {
        (h.city, h.check_in, h.check_out, h.adults, h.currency) for h in hotels
    }
