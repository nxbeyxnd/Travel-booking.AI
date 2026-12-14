"""Контекст диалога, фильтрация и явное сохранение предпочтений."""
import re
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

HISTORY_TURNS = 3
HISTORY_BYTES = 4096
PROFILE = Path(__file__).resolve().parents[1] / ".travel-preferences.json"
SENSITIVE = re.compile(
    r"[\w.+-]+@[\w.-]+\.\w+"
    r"|(?:sk-|duffel_(?:live|test)_)[\w-]+"
    r"|(?:пароль|password|api[_ -]?key|токен)\s*[:=]\s*\S+"
    r"|(?:паспорт\w*|passport)\s*[:№]?\s*\d{2}\s*\d{2}\s*\d{6}"
    r"|(?<!\d)(?:\d{13,19}|(?:\d{4}[ -]){3}\d{4})(?!\d)"
    r"|(?<!\d)(?:\+7|8)[ (.-]*\d{3}[ ).-]*\d{3}[ .-]*\d{2}[ .-]*\d{2}(?!\d)",
    re.IGNORECASE,
)


def redact(text: str) -> str:
    """Убрать типовые контакты, номера карт и секреты до вызова графа."""
    return SENSITIVE.sub("[скрыто]", text)


def recent(history: list[str]) -> list[str]:
    """Оставить целые пары вопрос–ответ в пределах бюджета UTF-8."""
    start = len(history)
    remaining = HISTORY_BYTES
    while start >= 2 and len(history) - start < 2 * HISTORY_TURNS:
        cost = sum(len(s.encode("utf-8")) for s in history[start-2:start])
        if cost > remaining:
            break
        remaining -= cost
        start -= 2
    return history[start:]


def context(history: list[str]) -> list[dict]:
    """Подготовить короткую историю без служебных сообщений агентов."""
    return [{"role": "assistant" if i % 2 else "user", "content": text}
            for i, text in enumerate(recent(history))]


def summarize(draft: dict) -> str:
    """Фактическая сводка без домыслов и старых цен."""
    labels = {"origin": "из", "destination": "в", "depart_on": "вылет",
              "return_on": "возвращение", "adults": "взрослых", "budget": "бюджет",
              "currency": "валюта", "direct_flight": "прямой рейс",
              "center": "центр", "center_limit_km": "радиус, км"}
    parts = [f"{label}: {draft[key]}" for key, label in labels.items() if draft.get(key) is not None]
    if draft.get("flexible_dates"):
        parts.append("даты: любые")
    return ", ".join(parts)


class Preferences(BaseModel):
    """Разрешённые долгосрочные поля для одного локального пользователя."""

    model_config = ConfigDict(extra="forbid")
    direct_flight: Literal["any", "preferred", "required"] = "any"
    center: Literal["any", "preferred", "required"] = "any"
    center_limit_km: float = Field(default=1, gt=0, allow_inf_nan=False)


def remember(request, path=PROFILE):
    """Сохранить только явные настройки, без маршрута, дат, гостей и сумм."""
    prefs = Preferences.model_validate(request, from_attributes=True)
    path.write_text(prefs.model_dump_json(indent=2), encoding="utf-8")


def recall(path=PROFILE):
    """Прочитать профиль или начать с пустого набора предпочтений."""
    if not path.exists():
        return {}
    return Preferences.model_validate_json(path.read_text(encoding="utf-8")).model_dump()


def forget(path=PROFILE):
    """Удалить локальный профиль по явной команде пользователя."""
    path.unlink(missing_ok=True)
