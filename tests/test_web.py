"""Проверка Responses API на HTTP-транспорте без платных запросов."""
import json

import httpx
import pytest
from openai import OpenAI

from travel_booking.graph import Session, build_graph
from travel_booking.llm import ModelAgents
from travel_booking.providers.fixture import load_flights, load_hotels
from travel_booking.providers.web import WebProvider


def search(mode="ok"):
    calls = []

    def handler(req):
        body = json.loads(req.content)
        calls.append(req.url.path)
        if req.url.path == "/v1/responses":
            assert body["tools"] == [{"type": "web_search"}] and body["store"] is False
            air = "перелёты" in body["input"]
            if mode == "unsupported":
                return httpx.Response(400, json={"error": {"message": "model does not support parameter secret"}})
            if not air and mode == "denied":
                return httpx.Response(403, json={"error": {"message": "secret"}})
            url = "https://demo.invalid/" + ("flights" if air else "hotels")
            annotation = dict(type="url_citation", url=url, title="Demo", start_index=10, end_index=15)
            output = [{"type": "web_search_call", "id": "ws", "status": "completed",
                       "action": {"type": "search", "query": "BER FCO"}},
                      {"type": "message", "id": "msg", "role": "assistant", "status": "completed",
                       "content": [{"type": "output_text", "text": "Demo price [link]",
                                    "annotations": [] if mode == "no_links" else [annotation]}]}]
            return httpx.Response(200, json={"id": "resp", "object": "response", "output": output})
        assert req.url.path == "/v1/chat/completions"
        air = body["response_format"]["json_schema"]["name"] == "AirResults"
        item = (load_flights() if air else load_hotels())[0]
        row = item.model_dump(mode="json", exclude={"id", "provider", "source_url", "fetched_at", "expires_at"})
        if not air:
            row["destination_code"] = "FCO"
        row["citation"] = 123 if mode == "invented" else 0
        row["mandatory_fees_included"] = mode != "fees"
        msg = {"role": "assistant", "content": json.dumps({"offers": [row]})}
        return httpx.Response(200, json={"model": "test", "id": "id", "created": 1,
            "object": "chat.completion", "choices": [{"index": 0, "finish_reason": "stop", "message": msg}]})

    client = OpenAI(api_key="fake", base_url="https://test.invalid/v1",
                    http_client=httpx.Client(transport=httpx.MockTransport(handler)))
    provider = WebProvider(ModelAgents(client, "test"))
    session = Session(build_graph(provider))
    state = session.send("BER FCO 15–18 мая 2027 1 взрослый 800 EUR")
    assert calls.count("/v1/responses") == 2
    return state


def test_sources_on_each_offer():
    state = search()
    assert state["result"]["first_total_price"] == "480.00"
    for name in ("flights", "hotels"):
        assert "https://demo.invalid/" + name in state["answer"]
    assert "Duffel" not in state["answer"]


@pytest.mark.parametrize("mode", ["fees", "invented", "no_links"])
def test_unverified(mode):
    state = search(mode)
    assert state["status"] == "no_matches"
    assert "minimum_total_price" not in state["result"]
    assert ("https://" in state["answer"]) == (mode != "no_links")


def test_gateway_denied():
    state = search("denied")
    assert state["status"] == "partial"
    assert "403" in str(state["warnings"]) and "secret" not in str(state)
    assert "https://demo.invalid/flights" in state["answer"]


def test_unsupported_web_search():
    state = search("unsupported")
    assert state["status"] == "error"
    assert "Web Search (400)" in state["answer"] and "WEB_MODEL" in state["answer"]
    assert "secret" not in state["answer"] and "Перед покупкой" not in state["answer"]


def test_separate_search_key():
    from travel_booking.__main__ import make_provider
    from travel_booking.config import Settings
    settings = Settings(travel_provider="web", llm_api_key="chat", llm_model="chat-model",
                        llm_base_url="https://chat.invalid/v1", web_base_url="https://search.invalid/v1",
                        web_model="search-model")
    with pytest.raises(SystemExit, match="WEB_API_KEY"):
        make_provider(settings)
    provider = make_provider(Settings(**{**settings.model_dump(), "web_api_key": "search"}))
    assert provider.model.client.api_key == "chat"
    assert provider.search_model.client.api_key == "search"
    assert provider.search_model.client.base_url.host == "search.invalid"
    assert provider.search_model.model == "search-model"
