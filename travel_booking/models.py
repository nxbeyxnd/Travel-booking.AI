from datetime import date
from decimal import Decimal
from typing import Literal, Self

from pydantic import AwareDatetime, BaseModel, Field, model_validator


SearchMode = Literal["package", "flights", "hotels"]


class TripRequest(BaseModel):
    """Параметры поездки, по которым можно начать поиск."""

    mode: SearchMode = "package"
    origin: str | None = Field(default=None, pattern=r"^[A-Z]{3}$")
    destination: str = Field(pattern=r"^[A-Z]{3}$")
    flexible_dates: bool = False
    depart_on: date | None = None
    return_on: date | None = None
    adults: Literal[1, 2]
    budget: Decimal = Field(gt=0)
    currency: str = Field(pattern=r"^[A-Z]{3}$")
    direct_flight: Literal["any", "preferred", "required"] = "any"
    center: Literal["any", "preferred", "required"] = "any"
    center_limit_km: float = Field(default=1, gt=0)

    @model_validator(mode="after")
    def validate_itinerary(self) -> Self:
        """Проверить согласованность маршрута и дат."""
        if self.mode != "hotels" and not self.origin:
            raise ValueError("Укажите аэропорт вылета.")
        if self.mode != "hotels" and self.origin == self.destination:
            raise ValueError("Укажите разные аэропорты вылета и назначения.")
        if self.flexible_dates:
            if self.depart_on is not None or self.return_on is not None:
                raise ValueError("При свободном выборе дат конкретный период не задаётся.")
            return self
        if self.depart_on is None or self.return_on is None:
            raise ValueError("Укажите обе даты или разрешите любые даты.")

        if self.return_on <= self.depart_on:
            raise ValueError("Для проживания нужна хотя бы одна ночь.")

        return self


class Offer(BaseModel):
    """Источник и период актуальности цены."""

    provider: str = "fixture"
    source_url: str | None = None
    fetched_at: AwareDatetime | None = None
    expires_at: AwareDatetime | None = None


class FlightOffer(Offer):
    """Предложение перелёта туда и обратно."""

    id: str
    origin: str
    destination: str
    depart_on: date
    return_on: date
    adults: int = Field(gt=0)
    currency: str
    mandatory_fees_included: bool
    arrival_at_destination: AwareDatetime
    departure_from_destination: AwareDatetime
    outbound_stops: int = Field(ge=0)
    inbound_stops: int = Field(ge=0)
    total_price: Decimal = Field(ge=0)


class HotelOffer(Offer):
    """Предложение проживания на весь срок."""

    id: str
    name: str
    city: str
    destination_code: str | None = None
    distance_to_center_km: float = Field(ge=0)
    check_in: date
    check_out: date
    adults: int = Field(gt=0)
    rooms: int = Field(gt=0)
    total_price: Decimal = Field(ge=0)
    currency: str
    mandatory_fees_included: bool


class TripOption(BaseModel):
    """Совместимая пара с полной стоимостью для всех гостей."""

    id: str
    flight: FlightOffer
    hotel: HotelOffer
    total_price: Decimal
    currency: str
