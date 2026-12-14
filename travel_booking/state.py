"""Общее состояние диалога и типы обновлений параллельных веток."""
from operator import add
from typing import Annotated, TypedDict

from .models import TripRequest, TripOption, FlightOffer, HotelOffer
from .protocol import Message


class TravelState(TypedDict, total=False):
    """На входе достаточно текста или готового TripRequest."""
    request: TripRequest | None
    user_text: str
    draft: dict
    missing_field: str | None
    flexible: bool
    question: str
    history: list[str]
    summary: str
    turn: int
    review: str
    attempts: int
    messages: Annotated[list[Message], add]
    jobs: dict[str, Message]
    flights: list[FlightOffer]
    hotels: list[HotelOffer]
    flights_links: list[str]
    hotels_links: list[str]
    flight_status: str
    hotel_status: str
    options: list[TripOption]
    proposed: list[TripOption]
    reasons: list[str]
    warnings: Annotated[list[str], add]
    result: dict
    answer: str
    status: str


TripState = TravelState
