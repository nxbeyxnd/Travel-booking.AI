"""Разбор ограниченного набора русских формулировок без вызова LLM."""
import re
from datetime import date, timedelta
from decimal import Decimal

from pydantic import ValidationError

from ..models import TripRequest

MONTHS = "января февраля марта апреля мая июня июля августа сентября октября ноября декабря".split()
from ..airports import locations, moscow_code

AIRPORTS = {
    "берлин": "BER", "рим": "FCO", "париж": "CDG", "лондон": "LHR", "мадрид": "MAD",
    "милан": "MXP", "барселон": "BCN", "стамбул": "IST", "пекин": "PEK",
    "вен": "VIE", "прага": "PRG", "мюнхен": "MUC", "амстердам": "AMS",
}
QUESTIONS = {
    "city": "В каком городе искать отель?",
    "route": "Откуда и куда летим? Например, BER → FCO.",
    "dates": "Укажите даты, например 15–18 мая 2027, или ответьте «любые».",
    "adults": "Сколько взрослых поедет (1 или 2)?",
    "budget": "Какой общий бюджет с валютой? Например, 800 EUR.",
    "change": "Что изменить? Укажите маршрут, даты, число взрослых или бюджет.",
}


def flexible_dates(text, waiting):
    """Короткий ответ «любые» относится только к вопросу о датах."""
    text = text.lower().strip(" .!?")
    if waiting == "dates" and text in {"любые", "любая", "неважно", "без разницы", "когда угодно"}:
        return True
    return bool(re.search(r"\b(?:любые даты|на любые даты|даты любые|даты неважны|даты не важны)\b", text))


def dates(text):
    """Распознать диапазон, включая разные месяцы и две даты ISO."""
    relative = re.search(r"\b(сегодня|завтра|послезавтра)\s+на\s+(неделю|\d+\s*(?:дней|дня|день|ночей|ночи|ночь))\b", text)
    if relative:
        start = date.today() + timedelta(days={"сегодня": 0, "завтра": 1, "послезавтра": 2}[relative[1]])
        nights = 7 if relative[2] == "неделю" else int(re.match(r"\d+", relative[2])[0])
        return [start, start + timedelta(days=nights)]
    iso = re.findall(r"\d{4}-\d\d-\d\d", text)
    if len(iso) == 2:
        return [date.fromisoformat(x) for x in iso]
    numeric = re.findall(r"(\d{1,2})[./](\d{1,2})[./](\d{4})", text)
    if len(numeric) == 2:
        return [date(int(y), int(m), int(d)) for d, m, y in numeric]
    month = "|".join(MONTHS)
    found = re.search(rf"\b(\d{{1,2}})(?:\s+({month}))?\s*(?:[-–—]|по|до)\s*"
                      rf"(\d{{1,2}})\s+({month})\s+(\d{{4}})", text)
    if found:
        day, first, end, last, year = found.groups()
        return [date(int(year), MONTHS.index(first or last) + 1, int(day)),
                date(int(year), MONTHS.index(last) + 1, int(end))]
    if iso or numeric or re.search(rf"\b({month})\b", text):
        raise ValueError("Нужны две даты")
    return None


def intent(text):
    """Распознать смену задачи без модели. Уточнения сохраняют прежнюю задачу."""
    stay = r"(?:отел\w*|гостиниц\w*|проживани\w*|жиль\w*)"
    air = r"(?:(?:авиа)?билет\w*|перелет\w*|авиаперелет\w*|авиарейс\w*)"
    if re.search(rf"\bбез\s+{stay}\b|\bтолько\s+{air}\b", text):
        return "flights"
    if re.search(rf"\bбез\s+{air}\b|\bтолько\s+{stay}\b", text):
        return "hotels"
    flights = re.search(rf"\b{air}\b", text)
    hotels = re.search(rf"\b{stay}\b", text)
    if (flights and hotels) or re.search(r"\b(путевк\w*|тур|пакет\w*|всю поездку|все вместе|и то,? и (?:то|другое)|оба варианта|добавь)\b", text):
        return "package"
    if hotels:
        return "hotels"
    if flights:
        return "flights"
    return None


def extract(text: str, waiting=None) -> dict:
    """Извлечь только явно указанные изменения."""
    text = text.lower().replace("ё", "е").strip()
    update = {}
    mode = intent(text)
    if mode:
        update["mode"] = mode
    codes = []
    for m in locations(text):
        word = m[0]
        if m.lastgroup == 'moscow':
            code = moscow_code(word)
        elif word.isascii():
            code = word.upper() if word not in {"eur", "usd", "rub", "gbp", "cny", "any"} else None
        else:
            code = next((v for k, v in AIRPORTS.items() if word in (k, k+"а", k+"ы", k+"у", k+"е")), None)
        if code:
            codes.append((code, m.start()))
    if re.search(r"\bвместо\b", text) and len(codes) == 2:
        update["destination"] = codes[-1][0]
    elif len(codes) >= 2:
        update.update(origin=codes[0][0], destination=codes[1][0])
    elif codes:
        code, pos = codes[0]
        update["origin" if text[:pos].rstrip().endswith("из") else "destination"] = code

    try:
        period = dates(text)
        if period:
            update.update(depart_on=period[0], return_on=period[1])
    except (ValueError, OverflowError):
        update.update(depart_on=None, return_on=None)

    adults = re.search(r"\b(\d+|один|одна|два|двое|три|трое)\s*(?:взросл|чел|пассажир|гост)", text)
    if adults:
        numbers = {"один": 1, "одна": 1, "два": 2, "двое": 2, "три": 3, "трое": 3}
        update["adults"] = int(numbers.get(adults[1], adults[1]))
    elif waiting == "adults" and text in {"1", "2", "один", "одна", "два", "двое"}:
        update["adults"] = 1 if text in {"1", "один", "одна"} else 2
    elif re.search(r"\b(?:вдвоем|нас двое)\b", text):
        update["adults"] = 2

    amount = r"(?<!\d)(-?(?:\d{1,3}(?:[ \u00a0\u202f]\d{3})+|\d+)(?:[.,]\d{1,2})?)"
    money = re.search(amount + r"\s*(€|евро|eur|usd|\$|доллар\w*|руб\w*|rub|₽|gbp|£|фунт\w*|cny|юан\w*)", text)
    if money:
        unit = money[2]
        update["currency"] = ("EUR" if unit in ("€", "евро", "eur") else
                              "USD" if unit.startswith(("доллар", "$", "usd")) else
                              "GBP" if unit.startswith(("gbp", "£", "фунт")) else
                              "CNY" if unit.startswith(("cny", "юан")) else "RUB")
    else:
        money = re.search(r"бюджет\w*\s*(?:до|на|:)?\s*" + amount, text)
    if money:
        update["budget"] = Decimal("".join(money[1].split()).replace(",", "."))
    if re.search(r"прям\w*|без пересад", text):
        soft = re.search(r"(желательно|предпочт)[^,.]*?(прям|без пересад)", text)
        update["direct_flight"] = "preferred" if soft else "required"
    elif re.search(r"с пересад|любой рейс", text):
        update["direct_flight"] = "any"
    if "центр" in text:
        km = re.search(r"(\d+(?:[.,]\d+)?)\s*км", text)
        update["center"] = "required" if km or re.search(r"(только|строго|обязательно)[^,]*центр", text) else "preferred"
        if km:
            update["center_limit_km"] = float(km[1].replace(",", "."))
    if flexible_dates(text, waiting):
        update["flexible_dates"] = True
    return update


def merge_fields(previous, changes):
    """Выбор любых дат отменяет прежний период, явная дата возвращает точный поиск."""
    draft = {**previous, **changes}
    if changes.get("flexible_dates"):
        draft.pop("depart_on", None)
        draft.pop("return_on", None)
    elif "depart_on" in changes or "return_on" in changes:
        draft["flexible_dates"] = False
    return draft


def missing(draft):
    """Определить первое поле, которое мешает поиску."""
    if draft.get("mode") == "hotels":
        if not draft.get("destination"):
            return "city"
    elif not draft.get("origin") or not draft.get("destination") or draft["origin"] == draft["destination"]:
        return "route"
    if not draft.get("flexible_dates") and (
        not draft.get("depart_on") or not draft.get("return_on") or draft["return_on"] <= draft["depart_on"]
    ):
        return "dates"
    if draft.get("adults") not in (1, 2):
        return "adults"
    if not draft.get("currency") or draft.get("budget", 0) <= 0:
        return "budget"
    return None


def decide(text, previous, waiting):
    """Обновить черновик и разрешить поиск только после валидации."""
    changes = extract(text, waiting)
    draft = merge_fields(previous, changes)
    field = missing(draft)
    if field:
        return draft, field, None
    try:
        request = TripRequest.model_validate(draft)
    except ValidationError:
        return previous, "change", None
    return (draft, None, request) if changes else (draft, "change", None)
