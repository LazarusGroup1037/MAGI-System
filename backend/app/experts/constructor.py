"""Эксперт «Конструктор».

База: таблицы материалов и константы расчёта (data/constructor/*.json).

Что делает эксперт: считает прогиб свободно опёртой плиты под равномерной
нагрузкой кодом (не нейросетью) и сравнивает с пределом L/n.
Расчёт упрощённый и подходит для предварительной оценки:

    f = 5·q·L⁴ / (384·EI),  EI = k·E·I,  I = b·h³/12,  b = 1 м

Прочность, армирование, продавливание и динамика НЕ рассчитываются.
Если данных не хватает, расчёт не запускается и эксперт просит параметры.
"""

from __future__ import annotations

from typing import Any

from ..fmt import num
from ..knowledge import KnowledgeBase, get_kb
from ..params import Case, ask_text
from ..schemas import CONSTRUCTOR, Evidence, ExpertResult, Status

REQUIRED = ("slab_span_m", "slab_thickness_mm", "concrete_class", "load_kn_m2")

NOT_CHECKED = [
    "Прочность (несущая способность) не рассчитывалась.",
    "Армирование, продавливание и динамика не проверялись.",
    "Нагрузки приняты как нормативные, без коэффициентов надёжности.",
]


def deflection_mm(span_m: float, thickness_mm: float, e_mpa: float, load_kn_m2: float, rho: float, k: float) -> dict[str, float]:
    """Прогиб полосы шириной 1 м. Возвращает промежуточные величины и прогиб в мм."""
    h = thickness_mm / 1000
    self_weight = rho * h
    q = self_weight + load_kn_m2
    inertia = h**3 / 12
    ei = k * (e_mpa * 1000) * inertia
    f_m = 5 * q * span_m**4 / (384 * ei)
    return {"self_weight": self_weight, "q": q, "inertia": inertia, "ei": ei, "f_mm": f_m * 1000}


def _recommend(span_m: float, current_mm: float, e_mpa: float, load: float, rho: float, k: float, limit_mm: float, warn: float) -> dict[str, int | None]:
    """Минимальная толщина (шаг 10 мм), при которой прогиб укладывается в предел и в запас."""
    minimum: int | None = None
    comfortable: int | None = None
    h = int(current_mm // 10 * 10) + 10
    while h <= 1500 and (minimum is None or comfortable is None):
        f = deflection_mm(span_m, h, e_mpa, load, rho, k)["f_mm"]
        if minimum is None and f <= limit_mm:
            minimum = h
        if comfortable is None and f <= limit_mm * warn:
            comfortable = h
        h += 10
    return {"minimum": minimum, "comfortable": comfortable}


def _curve(span_m: float, current_mm: float, e_mpa: float, load: float, rho: float, k: float, hi_hint: int | None) -> dict[str, list[float]]:
    lo = max(60, int(current_mm * 0.6 // 10 * 10))
    hi = max(int(current_mm * 1.8 // 10 * 10), (hi_hint or 0) + 30, lo + 60)
    hi = min(hi, 1500)
    step = 10 if (hi - lo) <= 400 else 20
    xs = list(range(lo, hi + 1, step))
    ys = [round(deflection_mm(span_m, h, e_mpa, load, rho, k)["f_mm"], 3) for h in xs]
    return {"thickness_mm": xs, "deflection_mm": ys}


def _const(kb: KnowledgeBase, name: str) -> dict[str, Any]:
    return kb.constant(name)


def limit_ratio(span_m: float, points: list[list[float]]) -> float:
    """N в пределе прогиба L/N по таблице норм: линейная интерполяция, ниже первой точки берётся первая."""
    if span_m <= points[0][0]:
        return float(points[0][1])
    for (x0, n0), (x1, n1) in zip(points, points[1:]):
        if span_m <= x1:
            return float(n0 + (n1 - n0) * (span_m - x0) / (x1 - x0))
    return float(points[-1][1])


def check(case: Case) -> ExpertResult:
    kb = get_kb()
    p = case.params

    if "slab" not in case.topics:
        return ExpertResult(
            expert=CONSTRUCTOR,
            status=Status.SKIPPED,
            summary="В описании нет плиты перекрытия, считать нечего.",
        )

    missing = [name for name in REQUIRED if getattr(p, name) is None]
    if missing:
        return ExpertResult(
            expert=CONSTRUCTOR,
            status=Status.NEED_DATA,
            summary="Расчёт не запущен: не хватает исходных данных.",
            missing_params=[ask_text(n) for n in missing],
            details={"not_checked": NOT_CHECKED},
        )

    concrete = kb.materials["concrete"].get(p.concrete_class or "")
    if concrete is None:
        return ExpertResult(
            expert=CONSTRUCTOR,
            status=Status.NEED_DATA,
            summary=f"Класса бетона {p.concrete_class} нет в базе, расчёт не запущен.",
            missing_params=[ask_text("concrete_class")],
            details={"available_classes": kb.concrete_classes(), "not_checked": NOT_CHECKED},
        )

    assert p.slab_span_m is not None and p.slab_thickness_mm is not None and p.load_kn_m2 is not None
    span, h_mm, load = p.slab_span_m, p.slab_thickness_mm, p.load_kn_m2
    rho = float(_const(kb, "density_kn_m3")["value"])
    k = float(_const(kb, "stiffness_factor")["value"])
    table = _const(kb, "deflection_limit_table")
    if span > float(table["max_span_m"]):
        return ExpertResult(
            expert=CONSTRUCTOR,
            status=Status.NEED_DATA,
            summary=(
                f"Пролёт {num(span)} м больше {num(float(table['max_span_m']))} м: для таких пролётов "
                "в базе нет надёжного значения предельного прогиба, расчёт не запущен."
            ),
            missing_params=[f"пролёт плиты не более {num(float(table['max_span_m']))} м (для больших пролётов в базе нет предельного прогиба)"],
            details={"not_checked": NOT_CHECKED, "ai_gap": True},
        )
    n_limit = limit_ratio(span, table["points"])
    warn = float(_const(kb, "warn_ratio")["value"])
    reject_at = float(_const(kb, "reject_ratio")["value"])
    e_mpa = float(concrete["E_mpa"])

    calc = deflection_mm(span, h_mm, e_mpa, load, rho, k)
    limit_mm = span * 1000 / n_limit
    ratio = calc["f_mm"] / limit_mm
    rec = _recommend(span, h_mm, e_mpa, load, rho, k, limit_mm, warn)
    curve = _curve(span, h_mm, e_mpa, load, rho, k, rec["comfortable"] or rec["minimum"])

    steps = [
        {"label": "Собственный вес плиты", "formula": "γ · h", "value": round(calc["self_weight"], 3), "unit": "кН/м²"},
        {"label": "Полная нагрузка на полосу 1 м", "formula": "q = γ·h + нагрузка", "value": round(calc["q"], 3), "unit": "кН/м"},
        {"label": "Момент инерции сечения 1 м × h", "formula": "I = b·h³ / 12", "value": float(f"{calc['inertia']:.6g}"), "unit": "м⁴"},
        {"label": "Эффективная жёсткость", "formula": "EI = k · E · I", "value": round(calc["ei"], 1), "unit": "кН·м²"},
        {"label": "Прогиб", "formula": "f = 5·q·L⁴ / (384·EI)", "value": round(calc["f_mm"], 2), "unit": "мм"},
        {"label": "Предельный прогиб", "formula": f"L / {num(n_limit, 1)}", "value": round(limit_mm, 2), "unit": "мм"},
        {"label": "Использование предела", "formula": "f / f_lim", "value": round(ratio * 100, 1), "unit": "%"},
    ]

    if ratio >= reject_at:
        status = Status.REJECT
        lead = "Прогиб многократно превышает предел"
    elif ratio > 1:
        status = Status.REVISE
        lead = "Прогиб превышает предел"
    elif ratio > warn:
        status = Status.REVISE
        lead = "Прогиб близок к пределу"
    else:
        status = Status.ACCEPT
        lead = "Прогиб в пределах допустимого"

    summary = f"{lead}: {num(calc['f_mm'], 1)} мм при пределе {num(limit_mm, 1)} мм ({num(ratio * 100, 0)}% предела)."
    if status != Status.ACCEPT:
        if rec["comfortable"]:
            summary += f" Для запаса по прогибу нужна толщина около {rec['comfortable']} мм."
        elif rec["minimum"]:
            summary += f" Минимальная толщина по прогибу около {rec['minimum']} мм."

    def data_evidence(title: str, value: str, row: dict[str, Any], source_id: str) -> Evidence:
        return Evidence(
            kind="data",
            ref=title,
            detail=f"{value}. Источник: {row.get('source', '—')}",
            verified=bool(row.get("verified")),
            demo=bool(row.get("demo")),
            source_id=source_id,
        )

    evidence = [
        Evidence(
            kind="calculation",
            ref="f = 5·q·L⁴ / (384·EI)",
            detail=(
                f"Нагрузка на полосу 1 м: q = {num(load)} (из описания) + {num(calc['self_weight'], 2)} "
                f"(собственный вес плиты: {num(rho)} кН/м³ × {num(h_mm / 1000, 3)} м, считается кодом) = {num(calc['q'], 2)} кН/м. "
                f"Жёсткость: EI = {num(k)} (допущение) × {num(e_mpa, 0)} МПа (по классу бетона) × I = {num(calc['ei'], 0)} кН·м². "
                f"L = {num(span)} м → f = {num(calc['f_mm'], 2)} мм; предел L/{num(n_limit, 1)} = {num(limit_mm, 2)} мм"
            ),
            verified=None,
            demo=False,
            source_id="calc:slab-deflection",
        ),
        data_evidence(f"Модуль упругости бетона {p.concrete_class}", f"E = {num(e_mpa, 0)} МПа", concrete, f"concrete:{p.concrete_class}"),
        data_evidence("Объёмный вес железобетона", f"γ = {num(rho)} кН/м³", _const(kb, "density_kn_m3"), "const:density_kn_m3"),
        data_evidence("Коэффициент эффективной жёсткости", f"k = {num(k)}", _const(kb, "stiffness_factor"), "const:stiffness_factor"),
        data_evidence("Предельный прогиб", f"L/{num(n_limit, 1)} при пролёте {num(span)} м", table, "const:deflection_limit_table"),
    ]

    details = {
        "inputs": {
            "span_m": span,
            "thickness_mm": h_mm,
            "concrete_class": p.concrete_class,
            "load_kn_m2": load,
            "e_mpa": e_mpa,
        },
        "steps": steps,
        "result": {
            "deflection_mm": round(calc["f_mm"], 3),
            "limit_mm": round(limit_mm, 3),
            "ratio": round(ratio, 4),
            "warn_ratio": warn,
            "recommended_min_mm": rec["minimum"],
            "recommended_comfort_mm": rec["comfortable"],
        },
        "curve": curve,
        "not_checked": NOT_CHECKED,
    }

    return ExpertResult(
        expert=CONSTRUCTOR,
        status=status,
        summary=summary,
        evidence=evidence,
        details=details,
    )
