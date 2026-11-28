"""Эксперт «Норматив».

База: пункты норм (data/normativ/*.json). У пункта может быть машинное
правило: параметр, сравнение, значение и порог «отклонить».

Что делает эксперт:
- выбирает пункты по темам, которые есть в описании; темы берутся из базы: тема
  поддерживается, если в ней есть хотя бы один пункт с машинным правилом;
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

TOPIC_LABEL = {
    "stairs": "лестницы",
    "exit": "эвакуационные выходы",
    "evac_path": "пути эвакуации и коридоры",
    "slab": "плиты перекрытия",
    "room": "высота помещений",
    "railing": "ограждения",
    "thermal": "теплозащита",
    "seismic": "сейсмостойкость",
}


def supported_topics() -> list[str]:
    """Темы, по которым в базе есть хотя бы одно машинное правило."""
    found = {e["topic"] for e in get_kb().norms if e.get("rule") and e.get("topic")}
    return sorted(found)


def _target(rule: dict[str, Any], p: Params) -> tuple[float | None, str | None, str]:
    """Требуемое значение: число из пункта или линейная формула a·x + b.

    Возвращает (значение, нехватающий параметр, текст формулы)."""
    by = rule.get("by")
    if by:
        x = getattr(p, by["var"])
        if x is None:
            return None, by["var"], ""
        value = by["values"].get(str(x))
        label = PARAM_META[by["var"]]["label"].lower()
        return value, None, f"значение по таблице для «{label}» {x} {PARAM_META[by['var']]['unit']}".strip()
    lin = rule.get("linear")
    if not lin:
        return rule["value"], None, ""
    x = getattr(p, lin["var"])
    formula = f"{num(lin['a'], 6)} × {PARAM_META[lin['var']]['label'].split(' (')[0]} + {num(lin['b'], 6)}"
    if x is None:
        return None, lin["var"], formula
    return round(lin["a"] * x + lin["b"], 4), None, formula


def _required_text(rule: dict[str, Any], target: float) -> str:
    """Что требуется, готовая фраза: «требуется не менее 1,05 м».

    Если в таблице значение 0 и задан zero_text, вместо числа даётся он («не допускается при такой сейсмичности»)."""
    if target == 0 and rule.get("zero_text"):
        return rule["zero_text"]
    unit = f" {rule['unit']}" if rule.get("unit") else ""
    return f"требуется {OP_TEXT[rule['op']]} {num(target, 3)}{unit}"


def _applicability(entry: dict[str, Any], p: Params) -> tuple[bool, list[str]]:
    """(применимо, параметры условий, которых не хватает)."""
    cond = entry.get("applies") or {}
    ok, missing = True, []
    if "building_type" in cond:
        if p.building_type is None:
            missing.append("building_type")
        elif p.building_type not in cond["building_type"]:
            ok = False
    if "structure" in cond:
        if p.structure_system is None:
            missing.append("structure_system")
        elif p.structure_system not in cond["structure"]:
            ok = False
    if "seismicity_min" in cond or "seismicity_max" in cond:
        if p.seismicity is None:
            missing.append("seismicity")
        else:
            if "seismicity_min" in cond and p.seismicity < cond["seismicity_min"]:
                ok = False
            if "seismicity_max" in cond and p.seismicity > cond["seismicity_max"]:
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


def _level(rule: dict[str, Any], actual: float, target: float) -> str | None:
    if compare(actual, rule["op"], target):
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
    supported = supported_topics()
    topics = [t for t in supported if t in case.topics]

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
                details={"related": related, "ai_gap": True},
            )
        return ExpertResult(
            expert=NORMATIV,
            status=Status.NEED_DATA,
            summary=(
                "Не удалось понять, что проверять: в описании нет элементов, для которых есть нормы ("
                + ", ".join(TOPIC_LABEL.get(t, t) for t in supported)
                + ")."
            ),
            details={"related": related, "supported_topics": supported, "ai_gap": True},
        )

    checks: list[dict[str, Any]] = []
    unchecked: list[dict[str, str]] = []
    not_applicable: list[dict[str, str]] = []
    missing: list[str] = []
    # недостающие параметры тех пунктов, где само проверяемое значение пользователь уже указал
    partial_params: list[str] = []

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
                if getattr(p, rule["param"]) is not None and name not in partial_params:
                    partial_params.append(name)
            continue
        if not applicable:
            not_applicable.append({"id": entry["id"], "title": entry["title"]})
            continue
        actual = getattr(p, rule["param"])
        if actual is None:
            need(rule["param"], required, entry)
            continue
        target, lacking, formula = _target(rule, p)
        if lacking:
            need(lacking, required, entry)
            if lacking not in partial_params:
                partial_params.append(lacking)
            continue
        if target is None:
            not_applicable.append({"id": entry["id"], "title": entry["title"]})
            continue
        level = _level(rule, actual, target)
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
                "value": target,
                "required_text": _required_text(rule, target),
                "formula": formula,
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
                    f"{c['title']}: в решении {num(c['actual'], 3)} {c['unit']}, "
                    f"{c['required_text']}"
                    f"{' (по формуле: ' + c['formula'] + ')' if c['formula'] else ''}. {verdict_text.capitalize()}."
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
            f"{c['label']}: {num(c['actual'], 3)} {c['unit']}, {c['required_text']} "
            f"({c['doc']}, п. {c['clause']})"
            for c in violations
        ]
        status = Status.REJECT if rejected else Status.REVISE
        summary = f"Нарушений: {len(violations)}. " + "; ".join(parts) + "."
    elif missing:
        status = Status.NEED_DATA
        summary = "Для проверки по нормам не хватает данных."
    elif not checks and partial_params and not not_applicable:
        status = Status.NEED_DATA
        summary = "Для проверки по нормам не хватает данных."
        missing_asks = [ask_text(n) for n in partial_params]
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
