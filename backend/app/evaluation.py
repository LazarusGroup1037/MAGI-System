"""Оценка качества: прогон набора проверочных случаев через систему без ИИ.

Файл data/eval/cases.json. У случая есть описание (text) или параметры (params)
и ожидаемый вердикт. Главная метрика безопасности: «опасные пропуски»,
когда ожидалось «доработать» или «отклонить», а система приняла решение.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .config import DATA_DIR
from .llm import LLMService
from .params import Params
from .pipeline import run_check
from .schemas import CheckRequest

CASES_FILE = DATA_DIR / "eval" / "cases.json"
_OFFLINE = LLMService(env={})

UNSAFE_EXPECTED = {"revise", "reject"}
ACCEPTING = {"accept", "accept_with_notes"}
BLOCKING = {"revise", "reject"}


def load_cases(path: Path = CASES_FILE) -> list[dict[str, Any]]:
    with Path(path).open(encoding="utf-8") as fh:
        return json.load(fh)["cases"]


def run_eval(path: Path = CASES_FILE) -> dict[str, Any]:
    cases = load_cases(path)
    rows: list[dict[str, Any]] = []
    for case in cases:
        params = Params.model_validate(case["params"]) if case.get("params") else None
        request = CheckRequest(text=case.get("text", ""), params=params, use_ai=False)
        response = run_check(request, service=_OFFLINE)
        actual = response.arbiter.verdict.value
        statuses = {r.expert: r.status.value for r in response.experts}
        expected_statuses = case.get("expect_experts", {})
        statuses_ok = all(statuses.get(name) == status for name, status in expected_statuses.items())
        rows.append(
            {
                "id": case["id"],
                "title": case["title"],
                "text": case.get("text", ""),
                "expected": case["expect"],
                "actual": actual,
                "statuses": statuses,
                "expected_statuses": expected_statuses,
                "ok": actual == case["expect"] and statuses_ok,
            }
        )
    total = len(rows)
    passed = sum(1 for r in rows if r["ok"])
    dangerous = [r["id"] for r in rows if r["expected"] in UNSAFE_EXPECTED and r["actual"] in ACCEPTING]
    false_alarms = [r["id"] for r in rows if r["expected"] in ACCEPTING and r["actual"] in BLOCKING]
    return {
        "total": total,
        "passed": passed,
        "accuracy": round(passed / total, 4) if total else 0.0,
        "dangerous_misses": dangerous,
        "false_alarms": false_alarms,
        "cases": rows,
        "note": (
            "Это регрессионный набор на демо-данных: он проверяет, что система ведёт себя так, как задумано. "
            "Для оценки реального качества добавьте случаи из интервью и реальных проектов."
        ),
    }
