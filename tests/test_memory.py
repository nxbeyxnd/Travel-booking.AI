"""Примеры из занятий 2 и 3 на данных поездки."""
import pytest

from travel_booking.graph import Session, build_graph
from travel_booking.memory import forget, recent, recall, redact, remember

FULL = "BER FCO 15–18 мая 2027 1 взрослый 800 EUR только прямой рейс"


@pytest.mark.parametrize("secret", [
    "example@test.invalid", "sk-abcdef", "пароль: abcdef", "+7 (999) 123-45-67",
    "1111 2222 3333 4444", "паспорт 1234 567890",
])
def test_redaction(secret):
    dates = "2027-05-15 2027-05-18"
    assert redact(f"{dates}, {secret}") == f"{dates}, [скрыто]"


def test_filter_before_checkpoint_and_resume():
    session = Session(build_graph())
    session.send("BER FCO example@test.invalid")
    state = session.send("15–18 мая 2027 1 взрослый 800 EUR +79991234567")
    assert state["status"] == "recommendations"
    for snapshot in session.graph.get_state_history(session.config):
        assert "example@test.invalid" not in str(snapshot.values)
        assert "+79991234567" not in str(snapshot.values)


def test_trim_and_summary():
    session = Session(build_graph())
    session.send(FULL)
    for value in range(500, 506):
        state = session.send(f"Бюджет {value} евро")
    assert state["turn"] == 7
    assert len(state["history"]) == 6
    assert state["history"][0] == "Бюджет 503 евро"
    assert "BER" in state["summary"] and "505" in state["summary"]
    assert len(state["messages"]) == 6
    assert recent(["ранняя", "пара", "я"*3000, "ответ"]) == []
    assert recent(["я"*3000, "ответ", "новая", "пара"]) == ["новая", "пара"]


def test_explicit_profile(tmp_path):
    path = tmp_path / "prefs.json"
    graph = build_graph()
    state = Session(graph).send(FULL)
    assert recall(path) == {}
    remember(state["request"], path)
    assert set(recall(path)) == {"direct_flight", "center", "center_limit_km"}
    other = Session(graph, preferences=recall(path))
    partial = other.send("800 EUR")
    assert partial["missing_field"] == "route"
    assert "origin" not in partial["draft"]
    assert len(other.send("BER FCO 15–18 мая 2027 1 взрослый")["options"]) == 1
    assert len(other.send("Можно с пересадкой")["options"]) == 2
    forget(path)
    assert not path.exists()


class RetryRanker:
    """Первая попытка содержит сомнительную цену, вторая учитывает замечание."""
    def rank(self, request, options, feedback):
        if feedback:
            assert "чисел" in feedback
            return options, ["Без пересадок"]
        return options, ["Предлагаю цену 5 евро"]


def test_reflector():
    from travel_booking.graph import compare, review
    from travel_booking.protocol import task
    state = Session(build_graph()).send(FULL)
    state.update(attempts=0, review="", jobs={"ranker": task("test", "ranker", {})})
    model = RetryRanker()
    state.update(compare(state, model))
    state.update(review(state))
    assert state["status"] == "revise"
    state.update(compare(state, model))
    state.update(review(state))
    assert state["attempts"] == 2 and state["reasons"] == ["Без пересадок"]
    assert not state["warnings"]
