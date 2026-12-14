"""Поиск проживания на весь срок."""
from ..models import HotelOffer, TripRequest
from ..providers.fixture import FixtureProvider
from ..destinations import CITIES


def search_hotels(request: TripRequest, offers=None) -> list[HotelOffer]:
    """Проверить город, период, вместимость и требование к центру."""
    source = FixtureProvider().hotels(request) if offers is None else offers
    return [h for h in source if (h.destination_code == request.destination if h.provider == "web"
                                  else h.city == CITIES.get(request.destination))
            and (request.flexible_dates or
                 (h.check_in == request.depart_on and h.check_out == request.return_on))
            and h.adults == request.adults and h.rooms == 1
            and (request.center != "required" or h.distance_to_center_km <= request.center_limit_km)]
