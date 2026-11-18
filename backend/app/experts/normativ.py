"""Эксперт «Норматив».

База: пункты норм (data/normativ/*.json). У пункта может быть машинное
правило: параметр, сравнение, значение и порог «отклонить».

Что делает эксперт:
- выбирает пункты по темам, которые есть в описании (лестницы, эвакуация, плиты);
- сравнивает параметры решения с правилами и ссылается на конкретный пункт;
- если параметра нет, не додумывает, а просит его;
- если пункт не применим (этажность, тип здания), так и пишет.
Нейросеть вердикт не выносит: сравнение делает код.
"""

from __future__ import annotations

from typing import Any

from ..fmt import OP_TEXT, compare, num
from ..knowledge import get_kb
from ..params import PARAM_META, Case, Params, ask_text
from ..schemas import NORMATIV, Evidence, ExpertResult, Status

SUPPORTED_TOPICS = ("stairs", "exit", "slab")


def _applicability(entry: dict[str, Any], p: Params) -> tuple[bool, list[str]]:
    """(применимо, параметры условий, которых не хватает)."""
    cond = entry.get("applies") or {}
    ok, missing = True, []
    if "building_type" in cond:
        if p.building_type is None:
            missing.append("building_type")
        elif p.building_type not in cond["building_type"]:
            ok = False
    if "floors_min" in cond or "floors_max" in cond:
        if p.floors is None:
            missing.append("floors")
        else:
            if "floors_min" in cond and p.floors < cond["floors_min"]:
                ok = False
            if "floors_max" in cond and p.floors > cond["floors_max"]:
                ok = False
    return ok, missing


def _level(rule: dict[str, Any], actual: float) -> str | None:
    if compare(actual, rule["op"], rule["value"]):
        return None
    beyond = rule.get("reject_beyond")
    if beyond is not None:
        if rule["op"] in (">=", ">") and actual < beyond:
            return "reject"
        if rule["op"] in ("<=", "<") and actual > beyond:
            return "reject"
    return "revise"


def check(case: Case) -> ExpertResult:
    kb = get_kb()
    p = case.params
    topics = [t for t in SUPPORTED_TOPICS if t in case.topics]

    related = []
    if case.text.strip():
        related = [
            {"id": e["id"], "doc": e["doc"], "clause": e["clause"], "title": e["title"], "score": e["score"]}
            for e in kb.search(case.text, k=3)
        ]

    if not topics:
        if case.topics:
            return ExpertResult(
                expert=NORMATIV,
                status=Status.SKIPPED,
                summary="В описании нет элементов, для которых в базе есть нормы.",
                details={"related": related},
            )
        return ExpertResult(
            expert=NORMATIV,
            status=Status.NEED_DATA,
            summary="Не удалось понять, что проверять: в описании нет лестницы, эвакуационного выхода или плиты.",
            details={"related": related, "supported_topics": list(SUPPORTED_TOPICS)},
        )

    checks: list[dict[str, Any]] = []
    unchecked: list[dict[str, str]] = []
    not_applicable: list[dict[str, str]] = []
    missing: list[str] = []

    def need(name: str, required: bool, entry: dict[str, Any]) -> None:
        if required:
            if name not in missing:
                missing.append(name)
        else:
            unchecked.append({"id": entry["id"], "title": entry["title"], "reason": f"не указано: {PARAM_META[name]['ask']}"})

    for entry in kb.norms:
        rule = entry.get("rule")
        if not rule or entry.get("topic") not in topics:
            continue
        applicable, cond_missing = _applicability(entry, p)
        required = bool(entry.get("required", True))
        if cond_missing:
            for name in cond_missing:
                need(name, required, entry)
            continue
        if not applicable:
            not_applicable.append({"id": entry["id"], "title": entry["title"]})
            continue
        actual = getattr(p, rule["param"])
        if actual is None:
            need(rule["param"], required, entry)
            continue
        level = _level(rule, actual)
        checks.append(
            {
                "id": entry["id"],
                "doc": entry["doc"],
                "clause": entry["clause"],
                "edition": entry.get("edition", ""),
                "title": entry["title"],
                "text": entry["text"],
                "param": rule["param"],
                "label": PARAM_META[rule["param"]]["label"],
                "unit": rule.get("unit", ""),
                "actual": actual,
                "op": rule["op"],
                "op_text": OP_TEXT[rule["op"]],
                "value": rule["value"],
                "result": level or "pass",
                "verified": bool(entry.get("verified")),
                "demo": bool(entry.get("demo")),
            }
        )

    evidence = []
    for c in checks:
        verdict_text = "соответствует" if c["result"] == "pass" else "не соответствует"
        evidence.append(
            Evidence(
                kind="norm",
                ref=f"{c['doc']}, п. {c['clause']}",
                detail=(
                    f"{c['title']}: в решении {num(c['actual'])} {c['unit']}, "
                    f"требуется {c['op_text']} {num(c['value'])} {c['unit']}. {verdict_text.capitalize()}."
                ),
                verified=c["verified"],
                demo=c["demo"],
                source_id=c["id"],
            )
        )

    details = {
        "checks": checks,
        "unchecked": unchecked,
        "not_applicable": not_applicable,
        "related": related,
    }
    missing_asks = [ask_text(n) for n in missing]

    rejected = [c for c in checks if c["result"] == "reject"]
    revised = [c for c in checks if c["result"] == "revise"]
    violations = rejected + revised

    if violations:
        parts = [
            f"{c['label']}: {num(c['actual'])} {c['unit']}, требуется {c['op_text']} {num(c['value'])} {c['unit']} "
            f"({c['doc']}, п. {c['clause']})"
            for c in violations
        ]
        status = Status.REJECT if rejected else Status.REVISE
        summary = f"Нарушений: {len(violations)}. " + "; ".join(parts) + "."
    elif missing:
        status = Status.NEED_DATA
        summary = "Для проверки по нормам не хватает данных."
    elif checks:
        status = Status.ACCEPT
        summary = f"Проверено пунктов: {len(checks)}, нарушений нет."
    else:
        status = Status.SKIPPED
        summary = "В базе нет норм, применимых к условиям этого описания."

    if status in (Status.ACCEPT, Status.REVISE, Status.REJECT) and unchecked:
        summary += f" Не проверено пунктов: {len(unchecked)} (не хватило параметров)."

    return ExpertResult(
        expert=NORMATIV,
        status=status,
        summary=summary,
        evidence=evidence,
        missing_params=missing_asks,
        details=details,
    )
