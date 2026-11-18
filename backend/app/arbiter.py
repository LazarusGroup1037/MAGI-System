"""Арбитр MAGI-System.

Вердикт выводится правилами кода, а не нейросетью и не большинством голосов.
Безопасность не решается голосованием: эксперты по безопасности (Норматив и
Конструктор) могут наложить вето, которое Сметчик не перебивает.

Порядок правил (первое сработавшее побеждает):
1. Любой эксперт по безопасности ответил «отклонить» -> ОТКЛОНИТЬ.
2. Эксперта по безопасности нет или он недоступен -> НЕТ ВЫВОДА
   (система никогда не выдаёт «принять» без обоих экспертов по безопасности).
3. Любой эксперт по безопасности ответил «доработать» -> ДОРАБОТАТЬ.
4. Любой эксперт по безопасности просит данные -> НУЖНЫ ДАННЫЕ.
5. Сметчик не принял или недоступен -> ПРИНЯТЬ С ЗАМЕЧАНИЕМ (смета не
   влияет на безопасность).
6. Иначе -> ПРИНЯТЬ.

«Согласие экспертов» («2 из 3») считается отдельно и только показывает,
насколько мнения совпали. На вердикт оно не влияет.
"""

from collections import Counter

from .schemas import (
    CONSTRUCTOR,
    EXPERT_LABEL,
    NORMATIV,
    SMETCHIK,
    STATUS_LABEL,
    ArbiterResult,
    ExpertResult,
    Status,
    Verdict,
)

SAFETY_EXPERTS = (NORMATIV, CONSTRUCTOR)
COST_EXPERTS = (SMETCHIK,)


def _label(expert: str) -> str:
    return EXPERT_LABEL.get(expert, expert)


def _agreement(results: list[ExpertResult]) -> tuple[str, list[str]]:
    """Возвращает текст согласия и список экспертов с особым мнением."""
    available = [r for r in results if r.status != Status.UNAVAILABLE]
    if not available:
        return "нет ответов экспертов", []

    counts = Counter(r.status for r in available)
    top_status, top_count = counts.most_common(1)[0]

    if top_count == 1 and len(available) > 1:
        return "согласия нет, мнения расходятся", []

    dissent = [_label(r.expert) for r in available if r.status != top_status]
    text = f"{top_count} из {len(results)}: {STATUS_LABEL[top_status].lower()}"
    return text, dissent


def _questions(results: list[ExpertResult]) -> list[str]:
    questions: list[str] = []
    for r in results:
        if r.status == Status.NEED_DATA:
            for param in r.missing_params:
                questions.append(f"{_label(r.expert)}: укажите {param}")
    return list(dict.fromkeys(questions))


def _lines(results: list[ExpertResult]) -> list[str]:
    return [f"{_label(r.expert)}: {r.summary}" for r in results]


def decide(results: list[ExpertResult]) -> ArbiterResult:
    by_name = {r.expert: r for r in results}
    safety = [by_name[name] for name in SAFETY_EXPERTS if name in by_name]
    missing_safety = [name for name in SAFETY_EXPERTS if name not in by_name]
    cost = [by_name[name] for name in COST_EXPERTS if name in by_name]

    agreement, dissent = _agreement(results)
    questions = _questions(results)

    def result(verdict: Verdict, reasons: list[str]) -> ArbiterResult:
        return ArbiterResult(
            verdict=verdict,
            reasons=reasons,
            agreement=agreement,
            dissent=dissent,
            questions=questions,
        )

    rejected = [r for r in safety if r.status == Status.REJECT]
    if rejected:
        reasons = _lines(rejected)
        reasons.append("Вето по безопасности: остальные эксперты его не перебивают.")
        return result(Verdict.REJECT, reasons)

    unavailable = [r for r in safety if r.status == Status.UNAVAILABLE]
    if missing_safety or unavailable:
        names = [_label(n) for n in missing_safety] + [_label(r.expert) for r in unavailable]
        reasons = [f"Нет ответа эксперта по безопасности: {', '.join(names)}."]
        reasons.append("Без обоих экспертов по безопасности вердикт не выдаётся.")
        return result(Verdict.INCONCLUSIVE, reasons)

    revise = [r for r in safety if r.status == Status.REVISE]
    if revise:
        return result(Verdict.REVISE, _lines(revise))

    need_data = [r for r in safety if r.status == Status.NEED_DATA]
    if need_data:
        reasons = _lines(need_data)
        reasons.append("Для проверки не хватает данных.")
        return result(Verdict.NEED_DATA, reasons)

    cost_problems = [r for r in cost if r.status != Status.ACCEPT]
    if cost_problems:
        reasons = _lines(cost_problems)
        reasons.append("Нормы и расчёт в порядке, замечание касается только сметы.")
        return result(Verdict.ACCEPT_WITH_NOTES, reasons)

    return result(Verdict.ACCEPT, ["Эксперты по безопасности и сметчик приняли решение."])
