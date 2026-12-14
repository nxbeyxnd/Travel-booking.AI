"""Исполнитель поиска рейсов."""
from ..tools.flights import get_flight_offer_details, search_round_trip


def find(request, provider):
    """Проверить детали первого найденного рейса в пределах выдачи."""
    flights = search_round_trip(request, provider.flights(request))
    if flights:
        selected = get_flight_offer_details(flights[0].id, flights)
        updated = provider.details(selected, request)
        if updated and updated.id == selected.id:
            flights[0] = updated
        else:
            flights.pop(0)
    return search_round_trip(request, flights)
