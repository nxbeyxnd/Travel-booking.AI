"""Городские коды и аэропорты московского авиаузла."""
import json
import re
from importlib.resources import files

CATALOG = json.loads(files(__package__).joinpath("data", "airports.json").read_text(encoding="utf-8"))
_moscow = CATALOG["MOW"]
AIRPORTS = {alias.lower(): code for code, aliases in _moscow["airports"].items()
            for alias in aliases}
CODES = frozenset(_moscow["airports"])
CITY = "(?:" + "|".join(map(re.escape, ["MOW", *_moscow["aliases"]])) + ")"
PORT = "(?:" + "|".join(map(re.escape, [*AIRPORTS, *sorted(CODES)])) + ")"
MOSCOW = rf"\b(?P<moscow>{CITY}(?:[ ,(–-]+{PORT})?|{PORT})\b"
locations = re.compile(MOSCOW + r"|\b([а-я]+|[a-z]{3})\b", re.I).finditer


def moscow_code(word):
    port = re.search(PORT + r"$", word, re.I)
    if not port:
        return "MOW"
    name = port[0].lower()
    return AIRPORTS.get(name, name.upper())


def accepts(requested, actual):
    return requested == actual or (requested in CATALOG and actual in CATALOG[requested]["airports"])


def normalize_moscow(text, changes):
    mentions = list(re.finditer(MOSCOW, text, re.I))
    if len(mentions) != 1:
        return
    candidates = CODES | {'MOV', 'MOW', 'MOS', 'MSK'}
    fields = [key for key in ('origin', 'destination')
              if (changes.get(key) or '').strip().upper() in candidates]
    if len(fields) == 1:
        changes[fields[0]] = moscow_code(mentions[0][0])
