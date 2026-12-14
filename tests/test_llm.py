"""Контрактные тесты настоящего OpenAI SDK через локальный HTTP-транспорт."""
import json

import httpx
import pytest
from openai import OpenAI

from travel_booking.config import Settings
from travel_booking.graph import Session, build_graph
from travel_booking.llm import ModelAgents, ModelError, TripDecision, create_model


def make_session(calls, bad_id=False, bad_rank=False, refusal=False):
    """Подменить только HTTP, сохранив сериализацию и parse из SDK."""
    def respond(req):
        body = json.loads(req.content)
        calls.append(body)
        msg = {"role": "assistant", "content": None}
        history = body["messages"]
        if refusal:
            msg["refusal"] = "no"
        elif "tools" in body:
            name = body["tool_choice"]["function"]["name"]
            args = {}
            if name == "get_flight_offer_details":
                assert history[-1]["role"] == "tool"
                assert history[-1]["tool_call_id"] == "call_search_round_trip"
                args["offer_id"] = "unknown" if bad_id else json.loads(history[-1]["content"])[0]["id"]
            msg["tool_calls"] = [{"type": "function", "id": "call_" + name,
                                  "function": {"name": name, "arguments": json.dumps(args)}}]
        else:
            fmt = body["response_format"]["json_schema"]
            assert fmt["strict"] is True
            data = json.loads(history[-1]["content"])
            if fmt["name"] == "TripDecision":
                decision = dict.fromkeys(TripDecision.model_fields)
                decision["action"] = "search"
                if data["text"] in ("hotels", "flights"):
                    decision.update(mode=data["text"], destination="FCO", adults=1, flexible_dates=True,
                                    budget="800", currency="EUR",
                                    origin="BER" if data["text"] == "flights" else None)
                elif data["text"] in ("Любые", "Когда выгоднее, тогда и полетим"):
                    assert data["question"] and data["previous"]["origin"] == "BER"
                    decision.update(flexible_dates=True)
                elif data["text"] == "dates":
                    assert data["previous"]["destination"] == "FCO"
                    decision.update(depart_on="2027-05-15", return_on="2027-05-18")
                elif data["text"] == "less":
                    decision.update(budget="200")
                else:
                    decision.update(origin="BER", destination="FCO", adults=1,
                                    budget="800.00", currency="EUR", direct_flight="preferred")
                msg["content"] = json.dumps(decision)
            else:
                assert fmt["name"] == "RankingResult"
                choices = [{"id": "bad" if bad_rank else p["id"], "reason": "Удобный вариант"}
                           for p in data["options"][:3]]
                msg["content"] = json.dumps({"choices": choices})
        return httpx.Response(200, json={
            "model": "test", "id": "test", "created": 1, "object": "chat.completion",
            "choices": [{"index": 0, "finish_reason": "tool_calls" if "tools" in body else "stop",
                         "message": msg}]})

    client = OpenAI(api_key="fake", base_url="https://test.invalid/v1",
                    http_client=httpx.Client(transport=httpx.MockTransport(respond)))
    return Session(build_graph(model=ModelAgents(client, "test")))


def test_sdk_with_graph():
    calls = []
    session = make_session(calls)
    assert session.send("start")["missing_field"] == "dates"
    assert len(calls) == 1
    state = session.send("dates")
    history = calls[1]["messages"]
    assert [m["role"] for m in history] == ["system", "user", "assistant", "user"]
    assert state["status"] == "recommendations"
    assert state["result"]["first_total_price"] == "480.00"
    assert "Удобный вариант" in state["answer"]
    assert not state["warnings"]
    assert len(calls) == 6
    assert any([t["function"]["name"] for t in body.get("tools", [])]
               == ["search_round_trip", "get_flight_offer_details"] for body in calls)
    assert session.send("less")["status"] == "over_budget"


@pytest.mark.parametrize("mode, expected", [
    ("hotels", ["search_hotels"]),
    ("flights", ["search_round_trip", "get_flight_offer_details"]),
])
def test_llm_dispatch(mode, expected):
    calls = []
    state = make_session(calls).send(mode)
    assert state["status"] == "recommendations"
    assert [c["tool_choice"]["function"]["name"] for c in calls if "tools" in c] == expected
    assert len(calls) == 1 + len(expected)


def test_invalid_offer_id():
    session = make_session([], bad_id=True)
    session.send("start")
    state = session.send("dates")
    assert state["status"] == "partial" and state["warnings"]


@pytest.mark.parametrize("text", ["Любые", "Когда выгоднее, тогда и полетим"])
def test_llm_accepts_any_dates_on_resume(text):
    calls = []
    session = make_session(calls)
    assert session.send("start")["missing_field"] == "dates"
    state = session.send(text)
    assert json.loads(calls[1]["messages"][-1]["content"])["text"] == text
    assert state["request"].flexible_dates and state["request"].depart_on is None
    assert state["status"] == "recommendations" and state["flexible"]
    assert not state["warnings"]


def test_invalid_ranking():
    calls = []
    session = make_session(calls, bad_rank=True)
    session.send("start")
    state = session.send("dates")
    assert state["warnings"] and state["options"][0].total_price == 480
    assert state["attempts"] == 2
    assert json.loads(calls[-1]["messages"][-1]["content"])["feedback"]


def test_refusal_and_missing_config():
    with pytest.raises(ModelError):
        make_session([], refusal=True).send("start")
    with pytest.raises(ModelError):
        create_model(Settings())
