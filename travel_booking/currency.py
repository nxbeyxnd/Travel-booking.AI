"""Локальные учебные курсы. Все котировки выражены в рублях за единицу."""
import csv
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path


def load_rates():
    """Загрузить курсы один раз при запуске программы."""
    path = Path(__file__).with_name("fixtures") / "exchange_rates.csv"
    rates = {}
    with path.open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            code = row["currency"]
            rate = Decimal(row["rub_per_unit"])
            if not rate.is_finite() or rate <= 0 or code in rates:
                raise ValueError(f"Некорректный или повторный курс {code}")
            rates[code] = rate
    if rates.get("RUB") != 1:
        raise ValueError("Базовый курс RUB должен быть равен 1")
    return rates


RATES = load_rates()


def convert(amount: Decimal, source: str, target: str) -> Decimal | None:
    """Округлить каждую составляющую поездки до сотых в валюте бюджета."""
    if source != target:
        if source not in RATES or target not in RATES:
            return None
        amount = amount * RATES[source] / RATES[target]
    return amount.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def display_price(offer, target):
    """Показать пересчитанную цену рядом с исходной."""
    price = convert(offer.total_price, offer.currency, target)
    original = f"{offer.total_price} {offer.currency}"
    if price is None:
        return f"{original} (нет курса)"
    if offer.currency == target:
        return f"{price} {target}"
    return f"{price} {target} ({original})"
