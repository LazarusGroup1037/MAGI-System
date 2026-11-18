"""Эксперт «Конструктор».

База: таблицы характеристик материалов и нагрузок, функции расчёта.
См. data/constructor/.

Правила эксперта:
- числа берутся только из расчёта кодом, а не «прикидываются» моделью;
- при неполных данных расчёт не запускается, эксперт возвращает NEED_DATA
  со списком недостающих параметров (missing_params).
"""

from ..schemas import CONSTRUCTOR, CheckRequest, ExpertResult
from .base import stub_result


def check(request: CheckRequest) -> ExpertResult:
    # TODO (этап 3): список обязательных параметров + расчёт прогиба плиты.
    return stub_result(CONSTRUCTOR, "расчётный модуль ещё не подключён.")
