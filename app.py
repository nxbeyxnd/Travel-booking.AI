"""Чат Travel Booking. Запуск из корня проекта командой python app.py."""
import argparse
import os

from travel_booking.agents.welcome import GREETING
from travel_booking.config import load_settings
from travel_booking.graph import Session, build_graph
from travel_booking.llm import ModelError, create_model
from travel_booking.memory import redact


EXAMPLES = [
    "Отель в Риме, любые даты, один взрослый, до 300 EUR",
    "Авиабилеты из Берлина в Рим без отеля, 15–18 мая 2027, 1 взрослый, до 250 EUR",
    "Путёвка из Москвы в Пекин, любые даты, два взрослых, до 1500 USD",
]
AGENTS = {"flights": "авиабилеты", "hotels": "отели", "ranker": "сравнение"}


def respond(graph, text, history, thread):
    """История экрана отделена от состояния LangGraph в текущей вкладке."""
    text = text.strip()
    if not text:
        return "", history, thread
    session = Session(graph, thread_id=thread)
    thread = session.config["configurable"]["thread_id"]
    try:
        state = session.send(text)
        agents = [AGENTS[m.receiver] for m in state["messages"] if m.performative == "request"]
        route = "Оркестратор"
        if agents:
            route += " → " + " + ".join(agents[:2])
            if len(agents) > 2:
                route += " → " + agents[2]
        answer = "\n".join([route, state["question"] or state["answer"], *state["warnings"]])
        if state["status"] == "welcome":
            answer = state["answer"]
        if state["status"] == "finish":
            graph.checkpointer.delete_thread(thread)
            thread = None
    except ModelError as exc:
        answer = str(exc)
    messages = [*history, {"role": "user", "content": redact(text)},
                {"role": "assistant", "content": answer}]
    return "", messages, thread


def create_ui(graph, use_llm=False):
    """Собрать простой локальный интерфейс Gradio."""
    os.environ.setdefault("GRADIO_ANALYTICS_ENABLED", "False")
    import gradio as gr

    def greeting():
        return [{"role": "assistant", "content": GREETING}]

    def release(thread):
        if thread:
            graph.checkpointer.delete_thread(thread)

    def reset(thread):
        release(thread)
        return "", greeting(), None

    def submit(text, history, thread):
        return respond(graph, text, history, thread)

    with gr.Blocks(title="Travel Booking", analytics_enabled=False) as demo:
        thread = gr.State(None, delete_callback=release)
        gr.Markdown("## Travel Booking")
        mode = "Оркестратор с LLM" if use_llm else "Локальный режим"
        gr.Markdown(f"{mode} · Цены из учебного каталога. Можно искать билеты, отель или поездку целиком.")
        chat = gr.Chatbot(value=greeting(), label="Диалог", height=400, render_markdown=False)
        text = gr.Textbox(label="Сообщение", placeholder="Что подобрать и куда?", lines=1)
        with gr.Row():
            send = gr.Button("Отправить", variant="primary")
            clear = gr.Button("Новый диалог")
        gr.Examples(examples=EXAMPLES, inputs=text, label="Примеры запросов")
        outputs = [text, chat, thread]
        gr.on([text.submit, send.click], submit, inputs=outputs, outputs=outputs, api_name="chat")
        gr.on([clear.click, chat.clear], reset, inputs=thread, outputs=outputs, api_name="reset")
    return demo


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Локальный чат Travel Booking")
    parser.add_argument("--llm", action="store_true", help="Использовать модель из .env")
    parser.add_argument("--port", type=int, default=7860)
    parser.add_argument("--langfuse", action="store_true", help="Отправлять трассы агентов в Langfuse")
    args = parser.parse_args()
    if args.langfuse:
        from travel_booking.tracing import enable_langfuse
        enable_langfuse()
    try:
        model = create_model(load_settings()) if args.llm else None
    except ModelError as exc:
        raise SystemExit(str(exc)) from None
    create_ui(build_graph(model=model), args.llm).launch(
        server_name="127.0.0.1", server_port=args.port, share=False)
