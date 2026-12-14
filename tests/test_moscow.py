from travel_booking.agents.orchestrator import extract
from travel_booking.airports import accepts, normalize_moscow


def test_moscow():
    assert extract("из Москвы в Рим")["origin"] == "MOW"
    assert extract("BER Москва (Внуково)")["destination"] == "VKO"
    assert extract("Moscow FCO")["destination"] == "FCO"
    for code in ("SVO", "DME", "VKO", "ZIA"):
        assert accepts("MOW", code)
    assert not accepts("SVO", "DME")
    assert not accepts("MOW", "MOV")


def test_model_route():
    changes = dict(origin="MOV", destination="BER")
    normalize_moscow("Москва Берлин", changes)
    assert changes == dict(origin="MOW", destination="BER")
    changes = dict(origin="MOV")
    normalize_moscow("MOV", changes)
    assert changes["origin"] == "MOV"
