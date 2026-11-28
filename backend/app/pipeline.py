"""Запуск проверки: разбор описания, три эксперта, арбитр, пояснение ИИ.

Fallback-уровни, реализованные здесь:
1. Разбор описания: если ИИ недоступен, работает разбор по правилам.
2. Повтор вызова эксперта при исключении.
3. Таймаут: зависший эксперт считается недоступным.
4. Недоступный эксперт становится результатом UNAVAILABLE, арбитр не выдаёт
   «принять» без экспертов по безопасности.
5. Пояснение ИИ необязательно: при сбое или выдуманных числах оно не показывается.
Запасные модели ИИ описаны в llm.py.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from typing import Any

from . import llm
from .arbiter import decide
from .experts import ai_helper, constructor, normativ, smetchik
from .params import PARAM_META, Case, build_case, sanitize_ai
from .schemas import (
    CONSTRUCTOR,
    EXPERT_LABEL,
    NORMATIV,
    SMETCHIK,
    AIInfo,
    CheckRequest,
    CheckResponse,
    ExpertResult,
    ParamOut,
    Status,
)

logger = logging.getLogger(__name__)

EXPERT_TIMEOUT_SEC = 30.0
RETRIES = 1

DISCLAIMER = "Предварительная проверка. Не заменяет экспертизу и ответственность проектировщика."

ExpertFn = Callable[[Case], ExpertResult]

EXPERTS: dict[str, ExpertFn] = {
    NORMATIV: normativ.check,
    CONSTRUCTOR: constructor.check,
    SMETCHIK: smetchik.check,
}


def _unavailable(name: str, reason: str) -> ExpertResult:
    return ExpertResult(
        expert=name,
        status=Status.UNAVAILABLE,
        summary=f"Эксперт недоступен: {reason}.",
    )


def _call_with_retry(name: str, fn: ExpertFn, case: Case) -> ExpertResult:
    for attempt in range(RETRIES + 1):
        try:
            result = ExpertResult.model_validate(fn(case))
            if result.expert != name:
                raise ValueError(f"эксперт вернул чужое имя: {result.expert!r}")
            return result
        except Exception:
            logger.warning("Эксперт %s упал (попытка %d)", name, attempt + 1, exc_info=True)
    return _unavailable(name, "ошибка при выполнении")


def run_experts(
    case: Case,
    experts: dict[str, ExpertFn] | None = None,
    timeout: float = EXPERT_TIMEOUT_SEC,
) -> list[ExpertResult]:
    experts = EXPERTS if experts is None else experts
    pool = ThreadPoolExecutor(max_workers=max(1, len(experts)))
    futures = {name: pool.submit(_call_with_retry, name, fn, case) for name, fn in experts.items()}
    deadline = time.monotonic() + timeout
    results: list[ExpertResult] = []
    for name, future in futures.items():
        try:
            results.append(future.result(timeout=max(0.0, deadline - time.monotonic())))
        except FutureTimeout:
            logger.warning("Эксперт %s не ответил за %.1f с", name, timeout)
            results.append(_unavailable(name, "превышено время ожидания"))
    pool.shutdown(wait=False, cancel_futures=True)
    return results


def data_quality(results: list[ExpertResult]) -> str:
    evidence = [e for r in results for e in r.evidence]
    if not evidence:
        return "none"
    if any(e.demo for e in evidence):
        return "demo"
    if any(e.verified is False for e in evidence):
        return "unverified"
    return "verified"


def _facts(case: Case, results: list[ExpertResult], arbiter_dict: dict[str, Any]) -> dict[str, Any]:
    return {
        "verdict": arbiter_dict["verdict"],
        "reasons": arbiter_dict["reasons"],
        "questions": arbiter_dict["questions"],
        "experts": [
            {"name": EXPERT_LABEL.get(r.expert, r.expert), "status": r.status.value, "summary": r.summary}
            for r in results
        ],
        "params": case.params.given(),
    }


def _params_out(case: Case) -> list[ParamOut]:
    given = case.params.given()
    return [
        ParamOut(
            name=name,
            label=meta["label"],
            unit=meta["unit"],
            value=given[name],
            source=case.sources.get(name, "text"),
        )
        for name, meta in PARAM_META.items()
        if name in given
    ]


def run_check(request: CheckRequest, service: llm.LLMService | None = None) -> CheckResponse:
    svc = service or llm.get_service()
    ai = AIInfo()
    ai_values: dict[str, Any] = {}

    if request.use_ai and request.text.strip():
        if svc.available("extract"):
            ai.enabled = True
            try:
                raw, res = llm.extract_params(svc, request.text)
                ai_values, warnings = sanitize_ai(raw)
                ai.extraction_model = str(res.model)
                ai.notes.extend(warnings)
            except (llm.LLMUnavailable, ValueError):
                ai.notes.append("ИИ-извлечение недоступно, использован разбор по правилам.")
        else:
            ai.notes.append("ИИ выключен: не настроены ключи. Работает разбор по правилам.")

    case = build_case(request.text, request.params, ai_values)
    ai.filled = [name for name, source in case.sources.items() if source == "ai"]

    results = run_experts(case)
    if request.use_ai and case.text.strip() and svc.available("ask"):
        gaps = ai_helper.find_gaps(results, case)
        if gaps:
            ai.enabled = True
            try:
                results.append(ai_helper.check(svc, case, gaps))
            except (llm.LLMUnavailable, ValueError):
                ai.notes.append("ИИ-помощник не смог закрыть пробелы в базе: ответ недоступен.")
    arbiter = decide(results)

    if request.use_ai and svc.available("explain"):
        ai.enabled = True
        try:
            facts = _facts(case, results, arbiter.model_dump(mode="json"))
            ai.narrative, res = llm.explain(svc, facts)
            ai.narrative_model = str(res.model)
        except llm.LLMUnavailable:
            ai.notes.append("Пояснение ИИ недоступно.")
        except ValueError:
            ai.notes.append("Пояснение ИИ отклонено проверкой: в нём были числа, которых нет в данных.")

    quality = data_quality(results)
    notices = list(case.warnings)
    if quality == "demo":
        notices.append(
            "Часть данных в базах помечена как демонстрационная (условные нормы, значения и цены). "
            "Результат нельзя использовать как заключение."
        )
    elif quality == "unverified":
        notices.append("Часть данных в базах ещё не сверена вручную с официальными источниками.")
    if ai.filled:
        labels = ", ".join(PARAM_META[n]["label"].lower() for n in ai.filled)
        notices.append(f"Параметры извлечены ИИ, проверьте их: {labels}.")

    return CheckResponse(
        experts=results,
        arbiter=arbiter,
        params=_params_out(case),
        topics=sorted(case.topics),
        ai=ai,
        data_quality=quality,
        notices=notices,
        disclaimer=DISCLAIMER,
    )
