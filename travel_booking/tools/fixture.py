"""Совместимость со старым путём импорта каталогов."""
from ..providers.fixture import load_flights, load_hotels

__all__ = ["load_flights", "load_hotels"]
