"""Диалоги интерфейса на локальном каталоге."""
from app import EXAMPLES, respond
from travel_booking.agents.welcome import GREETING
from travel_booking.graph import build_graph


def test_examples_and_independent_threads():
    graph = build_graph()
    threads = set()
    for example, label in zip(EXAMPLES, ("отели", "авиабилеты", "сравнение")):
        text, history, thread = respond(graph, example, [], None)
        assert not text and len(history) == 2
        assert label in history[1]["content"].splitlines()[0]
        assert "1. " in history[1]["content"]
        threads.add(thread)
    assert len(threads) == 3


def test_chat_continuation():
    graph = build_graph()
    _, history, thread = respond(graph, "Отель в Риме, 1 взрослый до 300 EUR", [], None)
    assert "заезд" in history[1]["content"]
    _, history, same = respond(graph, "15–18 мая 2027", history, thread)
    assert same == thread and len(history) == 4
    assert "Demo Centro" in history[-1]["content"]
    _, _, ended = respond(graph, "стоп", history, same)
    assert ended is None
    assert not graph.get_state({"configurable": {"thread_id": thread}}).values


def test_gradio_reset(monkeypatch):
    import asyncio
    import pytest

    monkeypatch.setenv("GRADIO_ANALYTICS_ENABLED", "False")
    pytest.importorskip("gradio")
    from gradio.state_holder import SessionState
    from app import create_ui

    graph = build_graph()
    ui = create_ui(graph)
    state = SessionState(ui)
    endpoints = {fn.api_name: fn for fn in ui.fns.values()}

    async def dialog():
        chat = endpoints["chat"]
        first = await ui.process_api(chat, ["Отель в Риме, 1 взрослый до 300 EUR", [], None], state)
        thread = state[chat.outputs[-1]._id]
        config = {"configurable": {"thread_id": thread}}
        assert graph.get_state(config).interrupts
        second = await ui.process_api(chat, ["15–18 мая 2027", first["data"][1], None], state)
        assert "Demo Centro" in str(second["data"][1])
        reset = endpoints["reset"]
        assert {event for _, event in reset.targets} == {"click", "clear"}
        result = await ui.process_api(reset, [None], state)
        text, messages, thread = result["data"]
        assert text == "" and thread is None
        assert len(messages) == 1 and messages[0]["role"] == "assistant"
        assert messages[0]["content"][0]["text"] == GREETING
        assert state[chat.outputs[-1]._id] is None
        assert not graph.get_state(config).values

    asyncio.run(dialog())


def test_welcome_and_search_modes():
    from travel_booking.graph import Session

    graph = build_graph()
    for choice, mode in [("отель", "hotels"), ("билеты", "flights"),
                         ("и то и то", "package"), ("и то, и другое", "package")]:
        session = Session(graph)
        for text in ("Привет!", "Что ты умеешь?"):
            state = session.send(text)
            assert state["answer"] == GREETING and not state["jobs"]
        assert session.send(choice)["draft"]["mode"] == mode
