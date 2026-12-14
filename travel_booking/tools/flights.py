"""Отбор билетов туда и обратно."""
from ..airports import accepts
from ..models import FlightOffer, TripRequest
from ..providers.fixture import FixtureProvider


def direct(flight: FlightOffer) -> bool:
    """Прямой перелёт в обе стороны."""
    return flight.outbound_stops == flight.inbound_stops == 0


def matches(request: TripRequest, flight: FlightOffer) -> bool:
    """Проверить маршрут и обязательные условия."""
    return (accepts(request.origin, flight.origin) and accepts(request.destination, flight.destination)
            and (request.flexible_dates or
                 (flight.depart_on == request.depart_on and flight.return_on == request.return_on))
            and flight.adults == request.adults
            and (request.direct_flight != "required" or direct(flight)))


def search_round_trip(request: TripRequest, offers=None) -> list[FlightOffer]:
    """Найти рейсы среди переданных предложений или в локальном каталоге."""
    source = FixtureProvider().flights(request) if offers is None else offers
    return [f for f in source if matches(request, f)]


def get_flight_offer_details(offer_id: str, offers: list[FlightOffer]) -> FlightOffer | None:
    """Разрешить только ID из текущей выдачи."""
    return next((f for f in offers if f.id == offer_id), None)
