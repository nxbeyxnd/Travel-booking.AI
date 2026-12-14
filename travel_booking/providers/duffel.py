"""Поиск Duffel v2. Создание заказов и оплата не поддерживаются."""
from datetime import datetime, timezone
from decimal import Decimal
from math import asin, cos, radians, sin, sqrt
from zoneinfo import ZoneInfo

import httpx

from ..models import FlightOffer, HotelOffer
from ..tools.hotels import CITIES

CENTERS = {"FCO": (41.9028, 12.4964), "BER": (52.52, 13.405), "CDG": (48.8566, 2.3522),
           "MAD": (40.4168, -3.7038), "LHR": (51.5072, -0.1276)}


def local_time(value, airport):
    """Duffel передаёт время сегмента в часовом поясе аэропорта."""
    dt = datetime.fromisoformat(value)
    return dt if dt.tzinfo else dt.replace(tzinfo=ZoneInfo(airport["time_zone"]))


def distance(center, coords):
    """Вычислить расстояние по дуге в километрах."""
    a, b = map(radians, center)
    c, d = radians(coords["latitude"]), radians(coords["longitude"])
    return 12742 * asin(sqrt(sin((a-c)/2)**2 + cos(a)*cos(c)*sin((b-d)/2)**2))


def flight(data):
    """Преобразовать две части маршрута с учётом местного времени."""
    out, back = (s["segments"] for s in data["slices"])
    if (out[-1]["destination"]["iata_code"] != back[0]["origin"]["iata_code"]
            or out[0]["origin"]["iata_code"] != back[-1]["destination"]["iata_code"]):
        raise ValueError("Несовместимые аэропорты")
    return FlightOffer(
        id=data["id"], origin=out[0]["origin"]["iata_code"],
        destination=out[-1]["destination"]["iata_code"],
        depart_on=datetime.fromisoformat(out[0]["departing_at"]).date(),
        return_on=datetime.fromisoformat(back[0]["departing_at"]).date(),
        adults=len(data["passengers"]), currency=data["total_currency"],
        total_price=data["total_amount"], mandatory_fees_included=data.get("tax_amount") is not None,
        arrival_at_destination=local_time(out[-1]["arriving_at"], out[-1]["destination"]),
        departure_from_destination=local_time(back[0]["departing_at"], back[0]["origin"]),
        outbound_stops=len(out)-1, inbound_stops=len(back)-1, provider="duffel",
        fetched_at=datetime.now(timezone.utc), expires_at=data.get("expires_at"))


def hotel(data, destination):
    """Учитывать полную цену при наличии детализации тарифа со сборами."""
    item = data["accommodation"]
    amount = Decimal(data["cheapest_rate_total_amount"])
    currency = data["cheapest_rate_currency"]
    verified = any(
        rate.get("total_currency") == currency and rate.get("total_amount") is not None
        and Decimal(rate["total_amount"]) == amount and rate.get("fee_amount") is not None
        and rate.get("tax_amount") is not None
        for room in item.get("rooms") or [] for rate in room.get("rates") or [])
    coords = item["location"]["geographic_coordinates"]
    return HotelOffer(
        id=data["id"], name=item["name"], city=CITIES[destination],
        distance_to_center_km=distance(CENTERS[destination], coords),
        check_in=data["check_in_date"], check_out=data["check_out_date"],
        adults=len(data["guests"]), rooms=data["rooms"], total_price=amount,
        currency=currency, mandatory_fees_included=verified, provider="duffel",
        fetched_at=datetime.now(timezone.utc), expires_at=data.get("expires_at"))


def parse_rows(rows, convert):
    """Пропустить повреждённую запись, отличать полный сбой от пустого результата."""
    offers = []
    for row in rows:
        try:
            offers.append(convert(row))
        except (KeyError, TypeError, IndexError, ValueError, ArithmeticError):
            continue
    if rows and not offers:
        raise ValueError("Не удалось проверить данные Duffel")
    return offers


class DuffelProvider:
    """Клиент чтения предложений с ограничением времени ожидания."""

    name = "duffel"

    def __init__(self, token, transport=None):
        self.transport = transport
        self.headers = {"Authorization": f"Bearer {token}", "Duffel-Version": "v2",
                        "Accept": "application/json"}

    def fetch(self, path, body=None):
        """Запросить данные, не сохраняя авторизацию в состоянии графа."""
        with httpx.Client(base_url="https://api.duffel.com", headers=self.headers,
                          timeout=12, transport=self.transport) as client:
            response = client.get(path) if body is None else client.post(path, json={"data": body})
            response.raise_for_status()
            data = response.json().get("data")
            if not isinstance(data, dict):
                raise ValueError("Некорректный ответ Duffel")
            return data

    def flights(self, request):
        """Запросить перелёты на всех взрослых."""
        body = {"slices": [
            {"origin": request.origin, "destination": request.destination,
             "departure_date": request.depart_on.isoformat()},
            {"origin": request.destination, "destination": request.origin,
             "departure_date": request.return_on.isoformat()}],
            "passengers": [{"type": "adult"} for _ in range(request.adults)]}
        data = self.fetch("/air/offer_requests?return_offers=true", body)
        return parse_rows(data.get("offers", []), flight)

    def details(self, selected, request):
        """Обновить цену найденного предложения."""
        try:
            return flight(self.fetch("/air/offers/" + selected.id))
        except (KeyError, TypeError, IndexError, ValueError, ArithmeticError):
            return None
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code in (404, 410):
                return None
            raise

    def hotels(self, request):
        """Искать один номер в радиусе 10 км от центра."""
        if request.destination not in CENTERS:
            raise NotImplementedError
        lat, lon = CENTERS[request.destination]
        body = {"location": {"geographic_coordinates": {"latitude": lat, "longitude": lon}, "radius": 10},
                "rooms": 1, "guests": [{"type": "adult"} for _ in range(request.adults)],
                "check_in_date": request.depart_on.isoformat(), "check_out_date": request.return_on.isoformat()}
        data = self.fetch("/stays/search", body)
        return parse_rows(data.get("results", []), lambda row: hotel(row, request.destination))
