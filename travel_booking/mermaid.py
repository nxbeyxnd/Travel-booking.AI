"""Экспорт структуры графа и истории шагов в Markdown."""
from pathlib import Path

LABELS = {
    "welcome_agent": "Агент приветствия", "route": "Оркестратор",
    "clarify": "Уточнение у пользователя", "flights": "Поиск перелётов",
    "hotels": "Поиск отелей", "join": "Проверка пар и бюджета",
    "rank": "Ранжирование", "review": "Проверка рекомендаций", "answer": "Ответ",
    "recommendations": "Подборка готова", "over_budget": "Бюджета недостаточно",
    "no_matches": "Нет совпадений", "partial": "Частичный результат",
    "error": "Ошибка поиска", "finish": "Диалог завершён",
}


def trace(session):
    """Каждая контрольная точка задаёт группу узлов следующего шага."""
    snapshots = list(session.graph.get_state_history(session.config))
    lines = ["flowchart TD"]
    previous = []
    turn = 0
    for i, point in enumerate(reversed(snapshots)):
        current = []
        for j, name in enumerate(point.next or ("end",)):
            key = f"n{i}_{j}"
            if name == "__start__":
                turn += 1
                label = f"Запрос {turn}"
            elif name == "end":
                label = LABELS.get(point.values.get("status"), "Завершено")
            else:
                label = LABELS[name]
            current.append(key)
            lines.append(f'    {key}["{label}"]')
            for source in previous:
                arrow = "-.->" if name == "__start__" else "-->"
                lines.append(f"    {source} {arrow} {key}")
            color = {"flights": "#bae6fd", "hotels": "#bae6fd", "clarify": "#fde68a",
                     "end": "#bbf7d0"}.get(name)
            if color:
                lines.append(f"    style {key} fill:{color},color:#111827")
        previous = current
    if snapshots and snapshots[0].interrupts:
        lines.append(f'    {previous[0]} --> waiting(["Ожидание ответа"])')
    return "\n".join(lines)


def export(session, path=Path("travel-graph.md")):
    """Записать обе схемы без реплик пользователя и ключей API."""
    graph = session.graph.get_graph().draw_mermaid()
    content = "# Travel Booking\n\n## Все переходы LangGraph\n\n```mermaid\n" + graph.rstrip() + "\n```\n"
    if session.graph.get_state(session.config).values:
        content += "\n## Ход диалога\n\n```mermaid\n" + trace(session) + "\n```\n"
    path.write_text(content, encoding="utf-8")
