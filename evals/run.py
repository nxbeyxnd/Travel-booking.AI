"""Проверка на локальных данных с опциональными запросами к модели."""
import argparse
import json
from datetime import datetime, timezone
from decimal import Decimal
from math import ceil
from pathlib import Path
from time import perf_counter

from travel_booking.graph import Session, build_graph
from travel_booking.llm import ModelError, create_model
from travel_booking.config import load_settings
from travel_booking.providers.fixture import FixtureProvider

ROOT = Path(__file__).parent


class ScenarioProvider(FixtureProvider):
    """Подмены действуют только внутри одного сценария."""

    def __init__(self, simulate):
        self.simulate = simulate

    def hotels(self, request):
        """Воспроизвести сбой, отсутствие данных или непроверенную цену."""
        mode = self.simulate.get("search_hotels")
        if mode == "timeout":
            raise TimeoutError
        if mode == "empty":
            return []
        updates = {"usd": {"currency": "USD"}, "fees": {"mandatory_fees_included": False}}
        return [h.model_copy(update=updates.get(mode, {})) for h in super().hotels(request)]


def run_case(case, model=None):
    """Сравнить ожидаемые поля с ответом, учитывая промежуточное уточнение."""
    simulation = case.get("simulate", {})
    graph = build_graph(ScenarioProvider(simulation), model)
    session = Session(graph)
    elapsed = 0
    states = []
    errors = {}
    actual = {}
    try:
        for i, text in enumerate(case["turns"]):
            if i and simulation.get("new_session"):
                session = Session(graph)
            start = perf_counter()
            try:
                states.append(session.send(text))
            finally:
                elapsed += perf_counter() - start
        last = states[-1]
        if any(s.get("warnings") for s in states):
            errors["warnings"] = [s["warnings"] for s in states if s.get("warnings")]
        actual = dict(last["result"], count=len(last["options"]), status=last["status"],
                      first_status=states[0]["status"], hotel_status=last["hotel_status"],
                      missing_field=last.get("missing_field") or states[0].get("missing_field"))
        for name, expected in case["expected"].items():
            value = actual.get(name)
            same = value == expected
            if value is not None and (name.endswith("price") or name == "budget"):
                same = Decimal(value) == Decimal(expected)
            if name not in actual or not same:
                errors[name] = {"expected": expected, "actual": value}
    except Exception as exc:
        errors["exception"] = str(exc)
    return dict(id=case["id"], passed=not errors, errors=errors, actual=actual, active_seconds=elapsed)


def summarize(rows):
    """Ближайший ранг p95 по суммарному времени реплик каждого сценария."""
    if not rows:
        raise ValueError("Нет результатов")
    times = sorted(row["active_seconds"] for row in rows)
    return sum(row["passed"] for row in rows) / len(rows), times[ceil(len(rows)*0.95)-1]


def main():
    """Запустить все локальные проверки и записать подробный отчёт."""
    cases = json.loads((ROOT / "cases.json").read_text(encoding="utf-8"))
    if not all(c["expected"] for c in cases) or len({c["id"] for c in cases}) != len(cases):
        raise ValueError("Проверьте уникальность ID и наличие ожиданий")
    parser = argparse.ArgumentParser()
    parser.add_argument("--llm", action="store_true", help="Выполнить реальные вызовы LLM")
    args = parser.parse_args()
    try:
        model = create_model(load_settings()) if args.llm else None
    except ModelError as exc:
        raise SystemExit(str(exc)) from None
    rows = [run_case(c, model) for c in cases]
    rate, p95 = summarize(rows)
    report = dict(created_at=datetime.now(timezone.utc).isoformat(), provider="fixture", model=model.model if model else None,
                  success_rate=rate, p95_seconds=p95, results=rows)
    path = ROOT / ("report-llm.json" if model else "report.json")
    path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    for row in rows:
        print("PASS" if row["passed"] else "FAIL", row["id"], row["errors"] or "")
    print(f"{report['model'] or 'Local'}: {sum(r['passed'] for r in rows)}/{len(rows)}, p95={p95:.3f}s, evals/{path.name}")
    return int(rate < 1)


if __name__ == "__main__":
    raise SystemExit(main())
