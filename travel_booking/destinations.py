"""Города и параметры синтетических тарифов."""

CITIES = {
    "FCO": "Rome", "BER": "Berlin", "CDG": "Paris", "MAD": "Madrid", "LHR": "London",
    "PEK": "Beijing", "IST": "Istanbul", "SVO": "Moscow", "VIE": "Vienna", "AMS": "Amsterdam",
}


# Аэропорты, часовой пояс назначения, валюта, тариф за пассажира и номер за ночь.
ROUTES = [
    ("BER", "FCO", "Europe/Rome", "EUR", 180, 85),
    ("SVO", "PEK", "Asia/Shanghai", "USD", 470, 65),
    ("SVO", "IST", "Europe/Istanbul", "RUB", 24000, 5500),
    ("IST", "SVO", "Europe/Moscow", "RUB", 26000, 6000),
    ("FCO", "BER", "Europe/Berlin", "EUR", 160, 90),
    ("LHR", "CDG", "Europe/Paris", "EUR", 135, 120),
    ("CDG", "MAD", "Europe/Madrid", "EUR", 150, 80),
    ("MAD", "LHR", "Europe/London", "GBP", 155, 110),
    ("AMS", "VIE", "Europe/Vienna", "EUR", 140, 95),
    ("VIE", "AMS", "Europe/Amsterdam", "EUR", 145, 105),
]

TIME_ZONES = {dest: zone for _, dest, zone, *_ in ROUTES}
PERIODS = [(1, 3), (3, 5), (6, 3), (7, 7), (9, 4)]
