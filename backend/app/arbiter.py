"""Арбитр MAGI System.

Вердикт выводится правилами кода, а не нейросетью и не большинством голосов.
Безопасность не решается голосованием: эксперты по безопасности (Норматив и
Конструктор) могут наложить вето, которое Сметчик не перебивает.

Порядок правил (первое сработавшее побеждает):
1. Любой эксперт по безопасности ответил «отклонить» -> ОТКЛОНИТЬ.
2. Эксперта по безопасности нет или он недоступен -> ВЕРДИКТ НЕ ВЫДАН.
   Система не выдаёт «принять», пока оба эксперта по безопасности не ответили
   (ответ «не применимо» считается ответом).
3. Любой эксперт по безопасности ответил «доработать» -> ДОРАБОТАТЬ.
4. Любой эксперт по безопасности просит данные -> НУЖНЫ ДАННЫЕ.
5. Ни один эксперт по безопасности ничего не проверил (все «не применимо»)
   -> НУЖНЫ ДАННЫЕ: принимать нечего.
6. Сметчик не принял, не применим или недоступен, а безопасность в порядке
   -> ПРИНЯТЬ С ЗАМЕЧАНИЕМ только если у сметчика есть проблема (не «не применимо»).
7. Иначе -> ПРИНЯТЬ.

ИИ-помощник (необязательный эксперт) закрывает пробелы в базах. Его ответ влияет на
вердикт, но он не из базы и не проверен: «отклонить» от него не бывает, а «принять»
по его данным выдаётся только как «принять с замечаниями». Если ИИ дал ответ по
пробелу, «нужны данные» от эксперта с этим пробелом (флаг details.ai_gap) не блокирует вердикт.

«Согласие экспертов» («2 из 3») считается отдельно и только показывает,
насколько мнения совпали. На вердикт оно не влияет.
"""

from collections import Counter

from .schemas import (
    AI_EXPERT,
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

GENERIC_QUESTION = (
    "Опишите проверяемый элемент и его размеры: лестница, эвакуационный выход или плита перекрытия."
)


def _label(expert: str) -> str:
    return EXPERT_LABEL.get(expert, expert)


def _agreement(results: list[ExpertResult]) -> tuple[str, list[str]]:
    """Возвращает текст согласия и список экспертов с особым мнением."""
    available = [r for r in results if r.status not in (Status.UNAVAILABLE, Status.SKIPPED)]
    if not available:
        return "нет ответов по существу", []

    counts = Counter(r.status for r in available)
    top_status, top_count = counts.most_common(1)[0]

    if top_count == 1 and len(available) > 1:
        return "согласия нет, мнения расходятся", []

    dissent = [_label(r.expert) for r in available if r.status != top_status]
    text = f"{top_count} из {len(available)}: {STATUS_LABEL[top_status].lower()}"
    return text, dissent


def _questions(results: list[ExpertResult]) -> list[str]:
    """Недостающие параметры от всех экспертов, без повторов, с указанием, кому нужны."""
    order: list[str] = []
    who: dict[str, list[str]] = {}
    ai = next((r for r in results if r.expert == AI_EXPERT), None)
    ai_covers = ai is not None and ai.status in (Status.ACCEPT, Status.REVISE)
    for r in results:
        if r.status in (Status.UNAVAILABLE, Status.SKIPPED):
            continue
        if ai_covers and r.details.get("ai_gap"):
            continue
        for param in r.missing_params:
            if param not in who:
                who[param] = []
                order.append(param)
            label = _label(r.expert)
            if label not in who[param]:
                who[param].append(label)
    return [f"Укажите {param} (нужно: {', '.join(who[param])})" for param in order]


def _lines(results: list[ExpertResult]) -> list[str]:
    return [f"{_label(r.expert)}: {r.summary}" for r in results]


def decide(results: list[ExpertResult]) -> ArbiterResult:
    by_name = {r.expert: r for r in results}
    safety = [by_name[name] for name in SAFETY_EXPERTS if name in by_name]
    missing_safety = [name for name in SAFETY_EXPERTS if name not in by_name]
    cost = [by_name[name] for name in COST_EXPERTS if name in by_name]
    ai = by_name.get(AI_EXPERT)
    ai_covers = ai is not None and ai.status in (Status.ACCEPT, Status.REVISE)

    agreement, dissent = _agreement(results)
    questions = _questions(results)

    def result(verdict: Verdict, reasons: list[str]) -> ArbiterResult:
        qs = list(questions)
        if verdict == Verdict.NEED_DATA and not qs:
            qs = [GENERIC_QUESTION]
        return ArbiterResult(
            verdict=verdict,
            reasons=reasons,
            agreement=agreement,
            dissent=dissent,
            questions=qs,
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
        reasons.append("Пока оба эксперта по безопасности не ответили, вердикт не выдаётся.")
        return result(Verdict.INCONCLUSIVE, reasons)

    revise = [r for r in safety if r.status == Status.REVISE]
    if ai is not None and ai.status == Status.REVISE:
        revise.append(ai)
    if revise:
        reasons = _lines(revise)
        if ai is not None and ai in revise:
            reasons.append("Часть замечаний получена от ИИ, а не из базы норм: проверьте её вручную.")
        return result(Verdict.REVISE, reasons)

    need_data = [r for r in safety if r.status == Status.NEED_DATA and not (ai_covers and r.details.get("ai_gap"))]
    if need_data:
        reasons = _lines(need_data)
        reasons.append("Для проверки не хватает данных.")
        return result(Verdict.NEED_DATA, reasons)

    accepted = [r for r in safety if r.status == Status.ACCEPT]
    if not accepted and ai is not None and ai.status == Status.ACCEPT:
        return result(
            Verdict.ACCEPT_WITH_NOTES,
            [f"{_label(ai.expert)}: {ai.summary}", "Норм из базы для этого описания нет: вывод только по данным ИИ, проверьте его вручную."],
        )
    if not accepted:
        return result(
            Verdict.NEED_DATA,
            ["Нечего проверять: к описанию не применимы нормы и расчёты, которые есть в базе."],
        )

    skipped = [_label(r.expert) for r in safety if r.status == Status.SKIPPED]
    cost_problems = [r for r in cost if r.status not in (Status.ACCEPT, Status.SKIPPED)]
    if cost_problems:
        reasons = _lines(cost_problems)
        reasons.append("Нормы и расчёт в порядке, замечание касается только сметы.")
        return result(Verdict.ACCEPT_WITH_NOTES, reasons)

    if ai is not None and ai.status == Status.ACCEPT:
        reasons = _lines(accepted)
        reasons.append(f"{_label(ai.expert)}: {ai.summary}")
        reasons.append("Часть вывода получена от ИИ, а не из базы норм: проверьте её вручную.")
        return result(Verdict.ACCEPT_WITH_NOTES, reasons)

    reasons = _lines(accepted)
    if skipped:
        reasons.append(f"Не применимо к описанию: {', '.join(skipped)}.")
    return result(Verdict.ACCEPT, reasons)
