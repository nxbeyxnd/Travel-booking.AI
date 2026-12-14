"""Пересоздать демонстрационные CSV из контрольных JSON и заданных маршрутов."""
import csv
import json
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from itertools import product
from zoneinfo import ZoneInfo

from travel_booking.providers.fixture import FIXTURES_DIR
from travel_booking.destinations import CITIES, PERIODS, ROUTES


HOTELS = ["Garden", "Park", "Riverside", "Terrace", "Plaza"]


def write_csv(name, rows):
    """Записать заголовок и ровно 500 строк, сохраняя десятичные цены."""
    if len(rows) != 500:
        raise ValueError(f"{name}: получено {len(rows)} строк")
    with (FIXTURES_DIR / name).open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=rows[0].keys(), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def generate():
    """Сохранить исходный пример и добавить совместимые рейсы и проживание."""
    flights = json.loads((FIXTURES_DIR / "flights.json").read_text(encoding="utf-8"))
    hotels = json.loads((FIXTURES_DIR / "hotels.json").read_text(encoding="utf-8"))
    for origin, dest, zone, currency, fare, nightly in ROUTES:
        tz = ZoneInfo(zone)
        for (month, nights), adults, variant in product(PERIODS, (1, 2), range(5)):
            start = date(2027, month, 15)
            end = start + timedelta(days=nights)
            key = f"{origin}-{dest}-{start}-{adults}-{variant + 1}"
            common = dict(currency=currency, adults=adults, mandatory_fees_included=True)
            if len(flights) < 500:
                price = Decimal(fare * adults * (100 + month + [15, -15, 28, -5, 5][variant])) / 100
                flights.append(dict(
                    id=f"flight-{key}", origin=origin, destination=dest,
                    depart_on=start, return_on=end, **common,
                    arrival_at_destination=datetime.combine(start, time(12 + variant * 2, 15), tz).isoformat(),
                    departure_from_destination=datetime.combine(end, time(18 - variant * 2, 30), tz).isoformat(),
                    outbound_stops=variant % 2, inbound_stops=int(variant in (1, 3, 4)),
                    total_price=f"{price:.2f}",
                ))
            if len(hotels) < 500:
                price = Decimal(nightly * nights * (75 + variant * 15 + month + (adults - 1) * 12)) / 100
                hotels.append(dict(
                    id=f"hotel-{key}", name=f"Demo {CITIES[dest]} {HOTELS[variant]} {month:02d}{adults}",
                    city=CITIES[dest], distance_to_center_km=[4.5, 2.3, 1.2, 0.8, 0.3][variant],
                    check_in=start, check_out=end, rooms=1, **common, total_price=f"{price:.2f}",
                ))
    write_csv("flights.csv", flights)
    write_csv("hotels.csv", hotels)


if __name__ == "__main__":
    generate()
