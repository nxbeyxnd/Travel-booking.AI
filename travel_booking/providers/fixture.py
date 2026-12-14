"""Чтение демонстрационных CSV-каталогов."""

import csv
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from typing import TypeVar
from zoneinfo import ZoneInfo

from travel_booking.destinations import CITIES, TIME_ZONES
from ..airports import accepts
from travel_booking.models import FlightOffer, HotelOffer


FIXTURES_DIR = Path(__file__).resolve().parents[1] / "fixtures"
OfferType = TypeVar("OfferType", FlightOffer, HotelOffer)


def read_catalog(filename: str, model: type[OfferType]) -> list[OfferType]:
    """Проверить каждую запись и указать строку при ошибке в CSV."""
    with (FIXTURES_DIR / filename).open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        offers = []
        ids = set()
        for row in reader:
            try:
                offer = model.model_validate(row)
                if offer.id in ids:
                    raise ValueError(f"Повтор ID {offer.id}")
                ids.add(offer.id)
                offers.append(offer)
            except ValueError as exc:
                raise ValueError(f"{filename}, строка {reader.line_num}: {exc}") from exc
        return offers


def load_flights() -> list[FlightOffer]:
    """Прочитать и проверить каталог перелётов."""
    return read_catalog("flights.csv", FlightOffer)


def load_hotels() -> list[HotelOffer]:
    """Прочитать и проверить каталог отелей."""
    return read_catalog("hotels.csv", HotelOffer)


def template_rows(rows, request, fields):
    """Сначала точные даты, иначе ближайший сезон в повторяющемся календаре."""
    periods = {}
    for row in rows:
        period = tuple(getattr(row, key) for key in fields)
        periods.setdefault(period, []).append(row)
    wanted = (request.depart_on, request.return_on)
    if not periods or wanted in periods:
        return periods.get(wanted, []), False

    def distance(period):
        # 2000 год позволяет сопоставить в том числе 29 февраля.
        delta = abs((period[0].replace(year=2000) - request.depart_on.replace(year=2000)).days)
        return min(delta, 366 - delta)

    # Узкий контрольный пример используется только на его исходные даты.
    regular = [period for period, group in periods.items() if not group[0].id.startswith("demo-")]
    return periods[min(regular or periods, key=distance)], True


class FixtureProvider:
    """Чтение демонстрационного каталога без сети."""

    name = "fixture"

    def flights(self, request):
        """Перенести расписание на даты пользователя с местным смещением."""
        rows = [f for f in load_flights() if accepts(request.origin, f.origin)
                and accepts(request.destination, f.destination) and f.adults == request.adults]
        if request.flexible_dates:
            return rows
        selected, shifted = template_rows(rows, request, ("depart_on", "return_on"))
        if not shifted:
            return selected
        zone = ZoneInfo(TIME_ZONES[request.destination])
        return [f.model_copy(update={
            "id": f"{f.id}@{request.depart_on}_{request.return_on}",
            "depart_on": request.depart_on, "return_on": request.return_on,
            "arrival_at_destination": datetime.combine(request.depart_on, f.arrival_at_destination.time(), zone),
            "departure_from_destination": datetime.combine(request.return_on, f.departure_from_destination.time(), zone),
        }) for f in selected]

    def hotels(self, request):
        """Пересчитать стоимость номера пропорционально числу ночей."""
        rows = [h for h in load_hotels() if h.city == CITIES.get(request.destination)
                and h.adults == request.adults and h.rooms == 1 and h.check_out > h.check_in]
        if request.flexible_dates:
            return rows
        selected, shifted = template_rows(rows, request, ("check_in", "check_out"))
        if not shifted:
            return selected
        nights = (request.return_on - request.depart_on).days
        return [h.model_copy(update={
            "id": f"{h.id}@{request.depart_on}_{request.return_on}",
            "check_in": request.depart_on, "check_out": request.return_on,
            "total_price": (h.total_price * nights / (h.check_out - h.check_in).days).quantize(
                Decimal("0.01"), rounding=ROUND_HALF_UP),
        }) for h in selected]

    def details(self, selected, request):
        """В локальной записи уже есть все детали."""
        return selected
