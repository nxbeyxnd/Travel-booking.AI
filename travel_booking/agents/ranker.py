"""Локальное сравнение проверенных вариантов."""
from ..tools.flights import direct


def order(request, options):
    """Сначала учесть предпочтения, затем общую цену."""
    def key(pair):
        return (request.direct_flight == "preferred" and not direct(pair.flight),
                pair.hotel.distance_to_center_km if request.center == "preferred" else 0,
                pair.total_price, pair.id)

    return sorted(options, key=key)


def rank(request, options):
    """Локальный выбор трёх лучших пар."""
    return order(request, options)[:3]
