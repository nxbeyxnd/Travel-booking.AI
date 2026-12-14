"""Проверка реального SDK с выгрузкой только в память."""
from types import SimpleNamespace

import pytest

from travel_booking import tracing
from travel_booking.graph import Session, build_graph


def test_traces(monkeypatch):
    sdk = pytest.importorskip("langfuse")
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

    exporter = InMemorySpanExporter()
    client = sdk.Langfuse(public_key="pk-lf-local-test", secret_key="sk-lf-local-test",
                          base_url="http://127.0.0.1:1", tracer_provider=TracerProvider(),
                          span_exporter=exporter)
    monkeypatch.setattr(tracing, "_client", client)
    session = Session(build_graph())
    session.send("BER FCO 1 взрослый 800 EUR private-marker")
    session.send("15–18 мая 2027")
    with tracing.observe("test"):
        tracing.generate(lambda **kw: SimpleNamespace(usage=SimpleNamespace(prompt_tokens=12, completion_tokens=4)),
                         model="demo", messages=["private-marker"])
        with pytest.raises(ValueError), tracing.observe("failed"):
            raise ValueError("private-marker")
    client.flush()
    spans = exporter.get_finished_spans()
    roots = [s for s in spans if s.name == "travel.turn"]
    assert len(roots) == 2
    assert {s.attributes.get("session.id") for s in roots} == {session.config["configurable"]["thread_id"]}
    assert {s.name for s in spans if s.parent and s.parent.span_id == roots[1].context.span_id} == {
        "orchestrator", "flights", "hotels", "ranker"}
    assert "private-marker" not in "".join(s.to_json() for s in spans)
    assert any(s.name == "llm.chat" and "12" in str(s.attributes.get("langfuse.observation.usage_details"))
               for s in spans)
