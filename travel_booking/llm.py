"""OpenAI Chat Completions для решений, инструментов и ранжирования."""
import json
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Literal

from openai import APIStatusError, OpenAI, OpenAIError
from pydantic import BaseModel, ConfigDict, ValidationError

from .agents.orchestrator import merge_fields, missing
from .models import SearchMode, TripRequest
from .memory import context
from .tools.flights import get_flight_offer_details, search_round_trip
from .tools.hotels import search_hotels
from .tracing import generate

Preference = Literal["any", "preferred", "required"]


class TripDecision(BaseModel):
    """Только новые значения из последней реплики. null сохраняет прежнее поле."""

    model_config = ConfigDict(extra="forbid")
    action: Literal["search", "clarify", "finish"]
    mode: SearchMode | None
    origin: str | None
    destination: str | None
    flexible_dates: bool | None
    depart_on: str | None
    return_on: str | None
    adults: int | None
    budget: str | None
    currency: str | None
    direct_flight: Preference | None
    center: Preference | None
    center_limit_km: float | None
    question: str | None


class Choice(BaseModel):
    """Ссылка на уже проверенную пару."""

    model_config = ConfigDict(extra="forbid")
    id: str
    reason: str


class RankingResult(BaseModel):
    """Порядок предложений и короткие объяснения."""

    model_config = ConfigDict(extra="forbid")
    choices: list[Choice]


class ModelError(RuntimeError):
    """Безопасное для вывода сообщение об ошибке модели."""


def create_model(settings, trace=False):
    """Создать клиент только при явном выборе режима --llm."""
    if not settings.llm_api_key or not settings.llm_model:
        raise ModelError("Для --llm задайте LLM_API_KEY и LLM_MODEL в .env.")
    base_url = (settings.llm_base_url or "https://api.openai.com/v1").rstrip("/")
    if base_url == "https://api.openai.com":
        base_url += "/v1"
    if base_url == "https://api.openai.com/v1" and settings.llm_model.startswith("gpt-3.5-turbo"):
        raise ModelError("Для json_schema нужна совместимая модель. Например, LLM_MODEL=gpt-4o-mini.")
    client = OpenAI(api_key=settings.llm_api_key.get_secret_value(),
                    base_url=base_url,
                    timeout=20, max_retries=1)
    return ModelAgents(client, settings.llm_model, trace)


def tool(name, description, properties=None):
    """Схема инструмента. Параметры самой поездки берутся из TripRequest."""
    properties = properties or {}
    return {"type": "function", "function": {
        "name": name, "description": description, "strict": True,
        "parameters": {"type": "object", "properties": properties,
                       "required": list(properties), "additionalProperties": False}}}


FLIGHTS = [
    tool("search_round_trip", "Найти билеты по проверенному запросу текущей поездки."),
    tool("get_flight_offer_details", "Уточнить детали найденного билета по его ID.",
         {"offer_id": {"type": "string"}}),
]
HOTELS = [tool("search_hotels", "Найти отели по проверенному запросу текущей поездки.")]


def messages(system, data):
    """Передать инструкции отдельно от пользовательских данных."""
    return [{"role": "system", "content": system},
            {"role": "user", "content": json.dumps(data, ensure_ascii=False, default=str)}]


class ModelAgents:
    """Один клиент и независимые истории запросов для параллельных веток."""

    def __init__(self, client, model, trace=False):
        self.client = client
        self.model = model
        self.trace = trace

    def complete(self, history, **kwargs):
        """Получить ответ SDK, скрыв тело ошибки и параметры авторизации."""
        try:
            api = self.client.chat.completions
            if "response_format" in kwargs:
                response = generate(api.parse, model=self.model, messages=history, **kwargs)
            else:
                response = generate(api.create, model=self.model, messages=history, **kwargs)
            if not response.choices or response.choices[0].message.refusal:
                raise ModelError("Модель не вернула ответ. Переформулируйте запрос.")
            return response.choices[0].message
        except APIStatusError as exc:
            hint = {
                401: "Сервис отклонил ключ. Проверьте, что LLM_API_KEY выдан для LLM_BASE_URL.",
                403: "Доступ запрещён. Проверьте адрес API, доступность сервиса и права проекта.",
                404: "Проверьте LLM_BASE_URL и доступ к модели из LLM_MODEL.",
                429: "Проверьте лимит запросов и доступную квоту.",
            }.get(exc.status_code, "Проверьте модель и поддержку Structured Outputs и tools.")
            if exc.code == "unsupported_country_region_territory":
                hint = "Сервис недоступен в текущем регионе."
            raise ModelError(f"Ошибка LLM ({exc.status_code}). {hint}") from None
        except (OpenAIError, ValueError) as exc:
            code = getattr(exc, "status_code", None) or type(exc).__name__
            raise ModelError(f"Ошибка LLM ({code}). Проверьте ключ, адрес, модель и поддержку Structured Outputs и tools.") from None

    def parse(self, schema, system, data, history=()):
        """Прочитать проверенный Pydantic-объект из message.parsed."""
        prompt = messages(system, data)
        prompt[1:1] = context(history)
        message = self.complete(prompt, response_format=schema)
        if not isinstance(message.parsed, schema):
            raise ModelError("Модель не вернула ожидаемую структуру.")
        return message.parsed

    def decide(self, text, previous, question, history=()):
        """Извлечь изменения, объединить их с черновиком и проверить до поиска."""
        decision = self.parse(TripDecision, """
Ты оркестратор путешествий. Извлеки только изменения из последней реплики, остальные
поля оставь null. Не выдумывай данные. Коды аэропортов IATA (Берлин BER, Рим FCO,
Париж CDG, Москва MOW, если аэропорт не указан), даты YYYY-MM-DD, валюта ISO, бюджет строкой без валюты. Желательно =
preferred, только = required, снять ограничение = any. Для решения учти прежние поля.
Ты первый агент. Выбери mode по задаче пользователя: hotels — только проживание,
flights — только авиабилеты туда и обратно, package — путёвка с перелётом и отелем.
Для отеля нужен только город назначения (destination — код аэропорта этого города),
origin не спрашивай. Для билетов и путёвки нужны оба аэропорта.
Для нового запроса без уточнения услуги используй package. При уточнении бюджета,
дат и гостей оставь mode=null. Если просят добавить вторую услугу, выбери package.
Для поиска нужны 1 или 2 взрослых, бюджет, валюта и либо обе даты, либо
разрешение подобрать даты. Определи смысл последней реплики с учётом предыдущего вопроса.
Если человек согласен на любой период, в том числе ответил «Любые» на вопрос о датах,
верни flexible_dates=true, depart_on=null, return_on=null. Не назначай даты сам.
Если даты просто не упомянуты, оставь flexible_dates=null. Для заданного периода
верни flexible_dates=false. Если для поиска данных
не хватает, выбери clarify и задай один вопрос по-русски. Если всё есть, search.
Только для явного завершения диалога выбери finish. История служит для понимания
ссылок. При расхождении с ней доверяй полям previous и последней реплике text.
""", {"previous": previous, "question": question, "text": text, "today": date.today()}, history)
        if decision.action == "finish":
            return previous, "finish", None, None
        changes = decision.model_dump(exclude_none=True, exclude={"action", "question"})
        from .airports import normalize_moscow
        normalize_moscow(text, changes)
        draft = merge_fields(previous, changes)
        for key in ("origin", "destination", "currency"):
            if draft.get(key):
                draft[key] = draft[key].strip().upper()
        for key in ("depart_on", "return_on"):
            if key in changes and not draft.get("flexible_dates"):
                try:
                    draft[key] = date.fromisoformat(changes[key])
                except ValueError:
                    draft.pop(key)
        if "budget" in changes:
            try:
                amount = Decimal(changes["budget"].replace(",", "."))
                if not amount.is_finite():
                    raise InvalidOperation
                draft["budget"] = amount
            except InvalidOperation:
                draft.pop("budget")
        field = missing(draft)
        if field:
            return draft, field, None, None
        if decision.action == "clarify" and not changes.get("flexible_dates"):
            return draft, "change", None, decision.question
        try:
            return draft, None, TripRequest.model_validate(draft), None
        except ValidationError:
            return previous, "change", None, "Проверьте коды аэропортов, валюту и ограничения поездки."

    def call_tool(self, history, tools, name):
        """Разрешить один вызов на шаг, не передавать модели доступ к клиенту API."""
        if self.trace:
            print(json.dumps({"model": self.model, "tools": [t["function"]["name"] for t in tools],
                              "tool_choice": name}))
        response = self.complete(history, tools=tools, parallel_tool_calls=False,
                                 tool_choice={"type": "function", "function": {"name": name}})
        calls = response.tool_calls or []
        if len(calls) != 1 or calls[0].type != "function" or calls[0].function.name != name:
            raise ModelError("Неожиданный вызов инструмента.")
        call = calls[0]
        try:
            args = json.loads(call.function.arguments)
        except (TypeError, ValueError):
            raise ModelError("Не удалось разобрать аргументы инструмента.") from None
        if not isinstance(args, dict) or (name != "get_flight_offer_details" and args):
            raise ModelError("Недопустимые аргументы инструмента.")
        history.append({"role": "assistant", "tool_calls": [call.model_dump(exclude_none=True)]})
        return call.id, args

    def flights(self, request, provider):
        """Поиск и уточнение выбранного моделью ID из выданного списка."""
        history = messages("Найди перелёты. Затем выбери лучший по предпочтениям ID для уточнения.",
                           request.model_dump(mode="json"))
        call_id, _ = self.call_tool(history, FLIGHTS, "search_round_trip")
        offers = search_round_trip(request, provider.flights(request))
        if not offers:
            return []
        candidates = offers[:30]
        history.append({"role": "tool", "tool_call_id": call_id, "content": json.dumps(
            [f.model_dump(mode="json") for f in candidates])})
        _, args = self.call_tool(history, FLIGHTS, "get_flight_offer_details")
        selected = get_flight_offer_details(args.get("offer_id"), candidates)
        if set(args) != {"offer_id"} or selected is None:
            raise ModelError("Модель запросила неизвестный ID рейса.")
        updated = provider.details(selected, request)
        index = offers.index(selected)
        if updated and updated.id == selected.id:
            offers[index] = updated
        else:
            offers.pop(index)
        return search_round_trip(request, offers)

    def hotels(self, request, provider):
        """Проверить вызов поиска и вернуть фактические отели."""
        history = messages("Вызови поиск отелей для поездки.", request.model_dump(mode="json"))
        self.call_tool(history, HOTELS, "search_hotels")
        return search_hotels(request, provider.hotels(request))

    def rank(self, request, options, feedback=""):
        """Разрешить только ID проверенных пар. Цены выводит приложение."""
        candidates = {p.id: p for p in options[:30]}
        data = [{"id": p.id, "total": str(p.total_price), "km": p.hotel.distance_to_center_km,
                 "depart_on": p.flight.depart_on, "return_on": p.flight.return_on,
                 "stops": [p.flight.outbound_stops, p.flight.inbound_stops]} for p in candidates.values()]
        result = self.parse(RankingResult, """
Выбери до трёх лучших пар из списка, если пар меньше трёх, верни все. Не повторяй ID.
Сначала учитывай предпочтение прямых рейсов в обе стороны, затем близость к центру,
если запрошена, затем меньшую итоговую цену. Объясняй кратко по-русски без чисел и цен.
Исправь ошибки из feedback, если они есть.
""", {"request": request.model_dump(mode="json"), "options": data, "feedback": feedback})
        ids = [item.id for item in result.choices]
        if len(ids) != min(3, len(candidates)) or len(set(ids)) != len(ids) or not set(ids) <= candidates.keys():
            raise InvalidRanking("Верни ровно до трёх разных ID из options, без выдуманных вариантов.")
        return [candidates[key] for key in ids], [item.reason for item in result.choices]


class InvalidRanking(ModelError):
    """Ошибку содержимого можно исправить повторной генерацией."""
