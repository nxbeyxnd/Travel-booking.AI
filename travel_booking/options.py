"""Проверки общих условий выполняются до фильтрации по бюджету."""
from datetime import datetime, timezone
from decimal import Decimal
from itertools import product
from .currency import convert

from .models import TripOption, TripRequest
from .tools.flights import search_round_trip
from .tools.hotels import search_hotels


def build_options(request: TripRequest, flights, hotels) -> tuple[list[TripOption], Decimal | None]:
    """Вернуть доступные пары и минимум среди всех совместимых предложений."""
    now = datetime.now(timezone.utc)

    def valid(offer):
        return (offer.mandatory_fees_included
                and (offer.expires_at is None or offer.expires_at > now))

    options = []
    minimum = None
    for f, h in product(search_round_trip(request, flights), search_hotels(request, hotels)):
        if not valid(f) or not valid(h):
            continue
        if (f.arrival_at_destination.date() != h.check_in
                or f.departure_from_destination.date() != h.check_out):
            continue
        airfare = convert(f.total_price, f.currency, request.currency)
        stay = convert(h.total_price, h.currency, request.currency)
        if airfare is None or stay is None:
            continue
        total = airfare + stay
        minimum = total if minimum is None else min(minimum, total)
        if total <= request.budget:
            options.append(TripOption(id=f"{f.id}:{h.id}", flight=f, hotel=h,
                                      total_price=total, currency=request.currency))
    return options, minimum
