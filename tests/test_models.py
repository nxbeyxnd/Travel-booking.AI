from decimal import Decimal

import pytest
from pydantic import ValidationError

from travel_booking.models import TripRequest


REQUEST = dict(origin="BER", destination="FCO", depart_on="2027-05-15",
               return_on="2027-05-18", adults=1, budget="800.50", currency="EUR")


def test_request():
    request = TripRequest(**REQUEST)
    assert request.budget == Decimal("800.50")
    assert request.direct_flight == "any"


@pytest.mark.parametrize("change", [
    {"destination": "BER"}, {"return_on": "2027-05-14"}, {"budget": 0}, {"adults": 3},
])
def test_invalid_request(change):
    with pytest.raises(ValidationError):
        TripRequest.model_validate(REQUEST | change)
