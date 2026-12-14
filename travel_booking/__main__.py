"""Консольный подбор поездки."""
import argparse
import sys

from .agents.welcome import GREETING
from .config import load_settings
from .graph import Session, build_graph
from .llm import ModelError, create_model
from .memory import forget, recall, remember
from .mermaid import export
from .providers.fixture import FixtureProvider


def make_provider(settings):
    """По умолчанию не открывать сетевых соединений."""
    if settings.travel_provider == "fixture":
        return FixtureProvider()
    if settings.travel_provider == "web":
        from .providers.web import WebProvider
        try:
            agent = create_model(settings)
            if settings.web_base_url and not settings.web_api_key:
                raise ModelError("Для отдельного WEB_BASE_URL задайте WEB_API_KEY. Ключ диалога не отправлен.")
            if settings.web_api_key or settings.web_model:
                web_settings = settings.model_copy(update={
                    "llm_api_key": settings.web_api_key or settings.llm_api_key,
                    "llm_base_url": settings.web_base_url if settings.web_api_key else settings.llm_base_url,
                    "llm_model": settings.web_model or settings.llm_model,
                })
                return WebProvider(agent, create_model(web_settings))
            return WebProvider(agent)
        except ModelError as exc:
            raise SystemExit(str(exc)) from None
    if not settings.duffel_access_token or settings.duffel_access_token.get_secret_value() == "your_duffel_access_token":
        raise SystemExit("Для Duffel укажите DUFFEL_ACCESS_TOKEN или запустите с --provider fixture")
    from .providers.duffel import DuffelProvider
    return DuffelProvider(settings.duffel_access_token.get_secret_value())


def new_session(graph):
    """Загрузить только явно сохранённые предпочтения."""
    try:
        return Session(graph, preferences=recall())
    except (OSError, ValueError):
        print("Не удалось прочитать настройки. Начинаем без сохранённых предпочтений.")
        return Session(graph)


def main():
    """Обработать одну команду или вести диалог до выхода."""
    # В Git Bash на Windows Python может выбрать cp1251 для каналов UTF-8.
    if sys.platform == "win32":
        for stream in (sys.stdin, sys.stdout, sys.stderr):
            if hasattr(stream, "reconfigure"):
                stream.reconfigure(encoding="utf-8", errors=stream.errors)
    parser = argparse.ArgumentParser(description="Travel Booking")
    parser.add_argument("query", nargs="?")
    parser.add_argument("--provider", choices=["fixture", "duffel", "web"],
                        help="web вызывает платный API даже без --llm")
    parser.add_argument("--llm", action="store_true", help="Включить OpenAI Chat Completions")
    parser.add_argument("--trace", action="store_true", help="Показать обмен FIPA-ACL")
    parser.add_argument("--mermaid", action="store_true", help="Обновлять схему в travel-graph.md")
    parser.add_argument("--langfuse", action="store_true", help="Отправлять трассы агентов в Langfuse")
    args = parser.parse_args()
    if args.langfuse:
        from .tracing import enable_langfuse
        enable_langfuse()
    settings = load_settings()
    if args.provider:
        settings.travel_provider = args.provider
    provider = make_provider(settings)
    try:
        model = create_model(settings, args.trace) if args.llm else None
    except ModelError as exc:
        raise SystemExit(str(exc)) from None
    graph = build_graph(provider, model)
    session = new_session(graph)
    if args.mermaid:
        export(session)
        print("Схема графа: travel-graph.md")
    if not args.query:
        print(f"Travel Booking ({provider.name}) · /new — новый диалог · /exit — выход")
        print("/memory — контекст · /remember — сохранить предпочтения · /forget — удалить профиль")
        print("Пример: Из Берлина в Рим 15–18 мая 2027, один взрослый, до 800 €, желательно прямой рейс.")
        print(GREETING)
    state = {}
    while True:
        try:
            text = args.query or input("> ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if not text:
            continue
        if text.lower() in {"/exit", "выход", "стоп"}:
            break
        if text == "/new":
            session, state = new_session(graph), {}
            if args.mermaid:
                export(session)
            print(GREETING)
            if args.query:
                break
            continue
        if text in {"/memory", "/remember", "/forget"}:
            try:
                if text == "/memory":
                    print(state.get("summary") or "Параметры поездки ещё не заданы.")
                    print("Реплик пользователя:", state.get("turn", 0),
                          "Сообщений в контексте:", len(state.get("history", [])))
                    print("Предпочтения для новых диалогов:", recall())
                elif text == "/forget":
                    forget()
                    session.preferences = {}
                    print("Профиль удалён. Для сброса текущего запроса введите /new.")
                elif state.get("request"):
                    remember(state["request"])
                    print("Сохранены предпочтения по прямому рейсу и расстоянию до центра.")
                else:
                    print("Сначала заполните параметры поездки.")
            except (OSError, ValueError):
                print("Не удалось прочитать или изменить локальный профиль.")
            if args.query:
                break
            continue
        try:
            state = session.send(text)
        except ModelError as exc:
            if args.query:
                raise SystemExit(str(exc)) from None
            print(exc)
            print("После изменения .env перезапустите программу. Локальный режим: python -m travel_booking --provider fixture")
            continue
        if args.mermaid:
            export(session)
        if provider.name != "web":
            for warning in state.get("warnings", []):
                print(warning)
        if args.trace:
            print(f"Шаг {state['turn']}, статус {state['status']}, попыток ранжирования {state['attempts']}")
            for message in state["messages"]:
                print(message.model_dump_json(by_alias=True, exclude_none=True))
        print(state["question"] or state["answer"])
        if args.query or state["status"] == "finish":
            break


if __name__ == "__main__":
    main()
