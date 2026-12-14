"""Сборка графа диалога, параллельного поиска и сравнения."""
from datetime import date, datetime, timedelta, timezone
from uuid import uuid4

import httpx
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, Overwrite, interrupt

from .agents import flights, hotels, orchestrator, ranker
from . import tracing
from .currency import RATES, convert, display_price
from .destinations import CITIES
from .llm import InvalidRanking, ModelError
from .memory import recent, redact, summarize
from .options import build_options
from .models import TripRequest, FlightOffer, HotelOffer, TripOption
from .protocol import Message, reply, task
from .providers.fixture import FixtureProvider
from .agents import welcome
from .state import TravelState
from .tools.flights import direct


def welcome_agent(state):
    """Отфильтровать текст и начать новый шаг с чистой служебной трассой."""
    text = redact(state.get("user_text", ""))
    updates = {"user_text": text, "turn": state.get("turn", 0) + 1,
            "messages": Overwrite([]), "warnings": Overwrite([])}


    if welcome.introduction(text) or (not text and not state.get("request")):
        updates.update(status="welcome", answer=welcome.GREETING, question="", attempts=0,
                       result={}, jobs={}, options=[], user_text="",
                       history=recent(state.get("history", []) + [text, welcome.GREETING]))
    else:
        updates["status"] = "routing"
    return updates


def route(state, config, model=None, provider=None):
    """Сохранить черновик, очистить старую выдачу и подготовить задания."""
    text = state.get("user_text", "")
    question = None
    history = state.get("history", [])
    reset = dict(options=[], proposed=[], attempts=0, review="", reasons=[], flights=[], hotels=[], result={}, answer="", question="",
                 flights_links=[], hotels_links=[],
                 flight_status="pending", hotel_status="pending", jobs={}, missing_field=None)
    if text.strip().lower() in {"выход", "стоп", "спасибо", "завершить", "спасибо, закончим"}:
        return {**reset, "status": "finish", "answer": "До встречи!"}
    if not text and state.get("request"):
        request = state["request"]
        draft, field = request.model_dump(), None
    elif model:
        draft, field, request, question = model.decide(text, state.get("draft", {}), state.get("question"), history)
        if field == "finish":
            return {**reset, "status": "finish", "answer": "До встречи!"}
    else:
        draft, field, request = orchestrator.decide(text, state.get("draft", {}), state.get("missing_field"))
    flexible = draft.get("flexible_dates", False)
    if request and flexible and provider is not None and provider.name != "fixture":
        # Внешние API принимают только конкретные даты.
        start = date.today() + timedelta(days=30)
        request = request.model_copy(update={"flexible_dates": False, "depart_on": start,
                                             "return_on": start + timedelta(days=3)})
    reset.update(request=request, draft=draft, flexible=flexible, history=history+[text], summary=summarize(draft),
                 user_text="", missing_field=field)
    if field:
        question = redact(question or orchestrator.QUESTIONS[field])
        if field == "route" and draft.get("destination") and not draft.get("origin"):
            question = "Из какого города вылетаете?"
        if field == "dates" and draft.get("mode") == "hotels":
            question = "Когда планируете заезд и выезд? Можно ответить «любые»."
        return {**reset, "question": question, "status": "clarification",
                "history": recent(history + [text, question])}
    thread = config["configurable"]["thread_id"]
    jobs = {name: task(thread, name, {"action": action, **request.model_dump(mode="json")})
            for name, action in (("flights", "search_round_trip"), ("hotels", "search_hotels"))
            if request.mode in ("package", name)}
    if "flights" not in jobs:
        reset["flight_status"] = "skipped"
    if "hotels" not in jobs:
        reset["hotel_status"] = "skipped"
    return {**reset, "status": "search", "jobs": jobs, "messages": list(jobs.values())}


def clarify(state):
    """Возобновить тот же диалог после ответа пользователя."""
    return {"user_text": interrupt(state["question"])}


def branch(agent, find, provider):
    """Изолировать ошибку одного провайдера внутри его ветки."""
    @tracing.agent(agent)
    def search(state):
        job = state["jobs"][agent]
        warnings = []
        links = []
        try:
            if provider.name == "web":
                offers, links = provider.search(agent, state["request"])
            else:
                offers = find(state["request"], provider)
            status, kind = "ok", "inform"
        except ModelError as exc:
            offers, status, kind = [], "error", "failure"
            warnings.append(f"{'Перелёты' if agent == 'flights' else 'Отели'}: {exc}")
        except NotImplementedError:
            offers, status, kind = [], "unsupported", "refuse"
        except (TimeoutError, httpx.TimeoutException):
            offers, status, kind = [], "timeout", "failure"
        except (httpx.HTTPError, OSError, ValueError):
            offers, status, kind = [], "error", "failure"
        response = reply(job, {"status": status, "offers": [o.id for o in offers]}, kind)
        return {agent: offers, agent + "_links": links, agent[:-1] + "_status": status,
                "messages": [response], "warnings": warnings}
    return search


def select_single(state, req, result):
    """Проверить цены одной услуги, применить бюджет и предпочтения."""
    agent = req.mode
    if state[agent[:-1] + "_status"] != "ok":
        return {"status": "error", "result": result}
    now = datetime.now(timezone.utc)
    choices = []
    for offer in state[agent]:
        price = convert(offer.total_price, offer.currency, req.currency)
        if price is None or not offer.mandatory_fees_included or (offer.expires_at and offer.expires_at <= now):
            continue
        if agent == "flights":
            priority = int(req.direct_flight == "preferred" and not direct(offer))
        else:
            priority = offer.distance_to_center_km if req.center == "preferred" else 0
        choices.append((priority, price, offer.id))
    if not choices:
        return {"status": "no_matches", "result": result}
    result["minimum_total_price"] = str(min(price for _, price, _ in choices))
    result["selected_ids"] = [key for _, price, key in sorted(choices) if price <= req.budget][:3]
    return {"status": "recommendations" if result["selected_ids"] else "over_budget", "result": result}


def join(state, config):
    """Собрать результаты всех запрошенных веток."""
    req = state["request"]
    result = req.model_dump(mode="json")
    if req.mode != "package":
        return select_single(state, req, result)
    failed = [key for key in ("flights", "hotels") if state[key[:-1] + "_status"] != "ok"]
    if failed:
        if len(failed) == 2:
            return {"status": "error", "result": result}
        other = "hotels" if failed[0] == "flights" else "flights"
        result.update(available_branch=other, failed_branch=failed[0])
        prices = [price for o in state[other] if o.mandatory_fees_included
                  and (price := convert(o.total_price, o.currency, req.currency)) is not None]
        if prices:
            result["minimum_" + other[:-1] + "_price"] = str(min(prices))
        return {"status": "partial", "result": result}
    options, minimum = build_options(req, state["flights"], state["hotels"])
    if minimum is not None:
        result["minimum_total_price"] = str(minimum)
    if not options:
        return {"status": "over_budget" if minimum is not None else "no_matches", "result": result}
    job = task(config["configurable"]["thread_id"], "ranker", {"options": [p.id for p in options]})
    return {"options": options, "jobs": {"ranker": job}, "messages": [job], "result": result}


def compare(state, model=None):
    """Генератор сохраняет предложение отдельно от проверенного набора."""
    ordered = ranker.order(state["request"], state["options"])
    attempt = state["attempts"] + 1
    try:
        options, reasons = (model.rank(state["request"], ordered, state["review"])
                            if model else (ordered[:3], []))
        return {"proposed": options, "reasons": reasons, "attempts": attempt, "review": ""}
    except InvalidRanking as exc:
        return {"proposed": [], "reasons": [], "attempts": attempt, "review": str(exc)}
    except ModelError as exc:
        return {"proposed": [], "reasons": [], "attempts": attempt, "review": str(exc),
                "warnings": [str(exc)]}


def review(state):
    """Проверить ранжирование и дать генератору одну попытку исправления."""
    expected = ranker.rank(state["request"], state["options"])
    options, reasons = state["proposed"], state["reasons"]
    feedback = state["review"]
    if not feedback and options != expected:
        feedback = "Соблюдай приоритеты предпочтений и цены. Ожидаемый порядок: " + ", ".join(p.id for p in expected)
    if not feedback and any(not s.strip() or redact(s) != s or any(c.isdigit() or c in '€$₽' for c in s)
                            for s in reasons):
        feedback = "Дай непустые объяснения без чисел, цен, контактов и платёжных данных."
    if feedback and state["attempts"] < 2 and not state["warnings"]:
        return {"review": feedback, "status": "revise"}
    if feedback:
        options, reasons = expected, []
    message = reply(state["jobs"]["ranker"], {"ids": [p.id for p in options], "reasons": reasons},
                    "failure" if feedback else "inform")
    return {"options": options, "proposed": [], "reasons": reasons, "review": feedback,
            "messages": [message], "status": "recommendations",
            "warnings": ["Использована локальная сортировка."] if feedback else []}


def render(state, provider):
    """Сформировать текст и структурированный результат для проверок."""
    req, status = state["request"], state["status"]
    result = {**state["result"], "status": status}
    currency = req.currency
    period = "любые даты из CSV" if req.flexible_dates else f"{req.depart_on} — {req.return_on}"
    route_label = f"{req.origin} → {req.destination} → {req.origin}"
    if req.mode == "hotels":
        route_label = f"Отели · {CITIES.get(req.destination, req.destination)}"
    elif req.mode == "flights":
        route_label = "Авиабилеты · " + route_label
    lines = [f"{route_label}, {period}, "
             f"взрослых: {req.adults}. Бюджет {req.budget} {currency}."]
    web = provider.name == "web"
    if state.get("flexible") and not req.flexible_dates:
        lines.append("Даты выбраны автоматически на 3 ночи. Для изменения укажите конкретные даты.")
    if web:
        if status != "error":
            lines.append("OpenAI Web Search. Перед покупкой проверьте цену и наличие на сайте.")
        result["sources"] = {key: state[key + "_links"] for key in ("flights", "hotels")}
    else:
        lines.append("Демонстрационные цены." if provider.name == "fixture" else "Источник: Duffel.")
        if provider.name == "fixture" and any("@" in o.id for o in state["flights"] + state["hotels"]):
            lines.append(f"Расчёт по шаблонам CSV. Ночей: {(req.return_on - req.depart_on).days}.")
    sources = {o.currency for o in state["flights"] + state["hotels"]} - {currency}
    missing = (sources | {currency}) - RATES.keys() if sources else set()
    if missing:
        lines.append("Нет курса для " + ", ".join(sorted(missing)) + ". Такие цены исключены из расчёта.")
    if currency in RATES and sources.intersection(RATES):
        used = sorted((sources | {currency}).intersection(RATES) - {"RUB"})
        result["demo_rates_rub"] = {c: str(RATES[c]) for c in used}
        lines.append("Учебные курсы: " + ", ".join(f"1 {c} = {RATES[c]} RUB" for c in used) + ".")
    if req.mode != "package":
        label = "авиабилетов" if req.mode == "flights" else "отелей"
        offers = {o.id: o for o in state[req.mode]}
        if status == "error":
            lines.append(f"Поиск {label} недоступен. Попробуйте повторить запрос.")
        elif status == "over_budget":
            lines.append(f"Бюджета недостаточно. Минимальная цена {result['minimum_total_price']} {currency}.")
        elif status == "no_matches":
            lines.append(f"Подходящих {label} с подтверждённой ценой нет.")
        for i, key in enumerate(result.get("selected_ids", []), 1):
            offer = offers[key]
            if req.mode == "flights":
                stops = ("без пересадок" if direct(offer) else
                         f"пересадки туда/обратно: {offer.outbound_stops}/{offer.inbound_stops}")
                info = (f"{offer.depart_on} — {offer.return_on}, {stops}, "
                        f"прилёт {offer.arrival_at_destination:%H:%M}, "
                        f"вылет обратно {offer.departure_from_destination:%H:%M}")
            else:
                info = (f"{offer.name}, {offer.check_in} — {offer.check_out}, "
                        f"{offer.distance_to_center_km:.1f} км от центра, за весь срок")
            lines.append(f"{i}. {info} — {display_price(offer, currency)}")
            if offer.source_url:
                lines.append(offer.source_url)
    elif state["options"]:
        first = state["options"][0]
        result.update(first_flight_id=first.flight.id, first_hotel_id=first.hotel.id,
                      first_total_price=str(first.total_price))
        for i, pair in enumerate(state["options"], 1):
            f, h = pair.flight, pair.hotel
            label = "прямой рейс" if direct(f) else "с пересадками"
            dates = f"{f.depart_on} — {f.return_on}, " if req.flexible_dates else ""
            lines.append(f"{i}. {dates}{label}, {display_price(f, currency)} + {h.name}, "
                         f"{h.distance_to_center_km:.1f} км от центра, "
                         f"{display_price(h, currency)} = {pair.total_price} {currency}.")
            if state["reasons"]:
                lines.append("   " + state["reasons"][i-1])
            if web:
                lines.extend([f"   Перелёт: {f.source_url}", f"   Отель: {h.source_url}"])
            elif provider.name != "fixture":
                lines.append(f"Получено: {f.fetched_at}, {h.fetched_at}. Билет до {f.expires_at or 'не указано'}.")
        reason = ("прямые рейсы" if req.direct_flight == "preferred" else
                  "близость к центру" if req.center == "preferred" else "минимальная цена")
        lines.append("Приоритет: " + reason + ".")
    elif status == "over_budget":
        lines.append(f"Бюджета недостаточно. Минимальная полная цена {result['minimum_total_price']} {currency}.")
    elif status == "partial":
        other = result["available_branch"]
        available, failed = ("Перелёты", "отелей") if other == "flights" else ("Отели", "перелётов")
        failure = state[result["failed_branch"][:-1] + "_status"]
        reason = {"timeout": "истекло время ожидания", "unsupported": "направление не поддерживается",
                  "error": "ошибка сервиса"}[failure]
        lines.append(f"Нет данных по поиску {failed} ({reason}). Полная цена неизвестна.")
        def price_key(o):
            price = convert(o.total_price, o.currency, currency)
            return (price is None, price)

        for offer in sorted(state[other], key=price_key)[:3]:
            note = "" if offer.mandatory_fees_included else " (сборы не подтверждены)"
            dates = ""
            if req.flexible_dates:
                start, end = ((offer.depart_on, offer.return_on) if other == "flights"
                              else (offer.check_in, offer.check_out))
                dates = f"{start} — {end}, "
            lines.append(f"{available}: {dates}{getattr(offer, 'name', offer.id)} — {display_price(offer, currency)}{note}")
            if web:
                lines.append(offer.source_url)
        if not state[other]:
            lines.append("Вторая ветка не нашла предложений.")
    elif status == "error" and web:
        lines.append("Не удалось выполнить веб-поиск перелётов и отелей.")
        if not state["warnings"]:
            lines.append(f"Статусы поиска: {state['flight_status']}, {state['hotel_status']}.")
    elif status == "error":
        lines.append("Оба поиска недоступны. Проверьте настройки провайдера и повторите запрос.")
    else:
        lines.append("Подходящих пар нет. Проверьте маршрут, даты, число гостей и условия.")
        if state["flights"] and state["hotels"]:
            lines.append("Проверьте валюту, сборы, местные даты и срок действия предложений.")
    if web and not state["options"] and not result.get("selected_ids"):
        if status == "no_matches":
            lines.append("Не удалось подтвердить полную цену поездки по открытым источникам.")
        for key, label in (("flights", "Перелёты"), ("hotels", "Проживание")):
            for url in result["sources"][key]:
                if url not in lines:
                    lines.append(f"{label}: {url}")
    if web:
        lines.extend(state["warnings"])
    answer = "\n".join(lines)
    return {"answer": answer, "history": recent(state["history"] + [redact(answer)]), "result": result}


def build_graph(provider=None, model=None):
    """Скомпилировать граф с независимыми диалогами в памяти."""
    provider = provider or FixtureProvider()
    graph = StateGraph(TravelState)
    @tracing.agent("orchestrator")
    def decide_route(state, config):
        return route(state, config, model, provider)

    graph.add_node("welcome_agent", welcome_agent)
    graph.add_node("route", decide_route)
    graph.add_node("clarify", clarify)
    graph.add_node("flights", branch("flights", model.flights if model else flights.find, provider))
    graph.add_node("hotels", branch("hotels", model.hotels if model else hotels.find, provider))
    graph.add_node("join", join)
    graph.add_node("rank", tracing.agent("ranker")(lambda state: compare(state, model)))
    graph.add_node("review", review)
    graph.add_node("answer", lambda state: render(state, provider))
    graph.add_edge(START, "welcome_agent")
    graph.add_conditional_edges("welcome_agent", lambda s: END if s["status"] == "welcome" else "route",
                                [END, "route"])
    graph.add_conditional_edges("route", lambda s: {"finish": END, "clarification": "clarify",
                                "search": list(s["jobs"])}[s["status"]], [END, "clarify", "flights", "hotels"])
    graph.add_edge("clarify", "welcome_agent")
    # Узлы одного супершага синхронизируются до запуска join.
    graph.add_edge("flights", "join")
    graph.add_edge("hotels", "join")
    graph.add_conditional_edges("join", lambda s: "rank" if s["options"] else "answer", ["rank", "answer"])
    graph.add_edge("rank", "review")
    graph.add_conditional_edges("review", lambda s: "rank" if s["status"] == "revise" else "answer", ["rank", "answer"])
    graph.add_edge("answer", END)
    types = (TripRequest, FlightOffer, HotelOffer, TripOption, Message)
    serde = JsonPlusSerializer(allowed_msgpack_modules=[(t.__module__, t.__name__) for t in types])
    return graph.compile(checkpointer=InMemorySaver(serde=serde))


class Session:
    """Обычная реплика или продолжение прерванного графа."""

    def __init__(self, graph, thread_id=None, preferences=None):
        self.graph = graph
        self.preferences = preferences or {}
        self.config = {"configurable": {"thread_id": thread_id or uuid4().hex}}

    def send(self, text):
        """Вернуть снимок состояния после шага пользователя."""
        snapshot = self.graph.get_state(self.config)
        text = redact(text)
        payload = Command(resume=text) if snapshot.interrupts else {"user_text": text}
        if not snapshot.values and self.preferences:
            payload["draft"] = self.preferences
        with tracing.observe("travel.turn", session=self.config["configurable"]["thread_id"]) as fields:
            state = self.graph.invoke(payload, self.config)
            fields["output"] = {"status": state["status"], "turn": state["turn"]}
            return state
