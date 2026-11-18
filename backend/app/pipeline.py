"""Запуск трёх экспертов и арбитра с уровнями fallback.

Fallback-уровни, реализованные здесь:
1. Повтор вызова эксперта при исключении.
2. Таймаут: зависший эксперт считается недоступным.
3. Недоступный эксперт превращается в результат UNAVAILABLE, а арбитр
   по правилам не выдаёт «принять» без экспертов по безопасности.

Остальные уровни (запасная модель, «пункт не найден», «не хватает данных»)
реализуются внутри самих экспертов.
"""

import logging
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout

from .arbiter import decide
from .experts import constructor, normativ, smetchik
from .schemas import (
    CONSTRUCTOR,
    NORMATIV,
    SMETCHIK,
    CheckRequest,
    CheckResponse,
    ExpertResult,
    Status,
)

logger = logging.getLogger(__name__)

EXPERT_TIMEOUT_SEC = 30.0
RETRIES = 1

DISCLAIMER = (
    "Предварительная проверка. Не заменяет экспертизу и ответственность проектировщика."
)

ExpertFn = Callable[[CheckRequest], ExpertResult]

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


def _call_with_retry(name: str, fn: ExpertFn, request: CheckRequest) -> ExpertResult:
    for attempt in range(RETRIES + 1):
        try:
            result = ExpertResult.model_validate(fn(request))
            if result.expert != name:
                raise ValueError(f"эксперт вернул чужое имя: {result.expert!r}")
            return result
        except Exception:
            logger.warning("Эксперт %s упал (попытка %d)", name, attempt + 1, exc_info=True)
    return _unavailable(name, "ошибка при выполнении")


def run_experts(
    request: CheckRequest,
    experts: dict[str, ExpertFn] | None = None,
    timeout: float = EXPERT_TIMEOUT_SEC,
) -> list[ExpertResult]:
    experts = EXPERTS if experts is None else experts
    pool = ThreadPoolExecutor(max_workers=max(1, len(experts)))
    futures = {
        name: pool.submit(_call_with_retry, name, fn, request)
        for name, fn in experts.items()
    }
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


def run_check(request: CheckRequest) -> CheckResponse:
    results = run_experts(request)
    arbiter = decide(results)
    return CheckResponse(
        experts=results,
        arbiter=arbiter,
        stub_mode=any(r.stub for r in results),
        disclaimer=DISCLAIMER,
    )
