"""Эксперт «Норматив».

База: тексты норм РК, нарезанные по пунктам, с метаданными (документ, номер
пункта, редакция, дата сверки). См. data/normativ/.

Правила эксперта:
- каждый вывод сопровождается ссылкой на конкретный пункт нормы;
- если пункт не найден, ответ «не найдено», а не выдуманная ссылка.
"""

from ..schemas import NORMATIV, CheckRequest, ExpertResult
from .base import stub_result


def check(request: CheckRequest) -> ExpertResult:
    # TODO (этап 2): извлечение параметров из текста + поиск по базе норм.
    return stub_result(NORMATIV, "база норм РК ещё не подключена.")
