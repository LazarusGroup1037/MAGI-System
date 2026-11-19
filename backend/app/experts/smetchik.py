"""Эксперт «Сметчик».

База: прайсы поставщиков и норма расхода арматуры (data/smetchik/*.json).

Что делает эксперт: по плите перекрытия считает объёмы бетона и арматуры, для
каждой позиции берёт самую низкую цену среди поставщиков в базе и сравнивает
сумму с бюджетом. Опалубка, работы, доставка и НДС не считаются: открытых
прайсов на них в базе нет. Об этом эксперт говорит прямо.
Смета не влияет на безопасность: превышение бюджета даёт замечание.
"""

from __future__ import annotations

from typing import Any

from ..fmt import num
from ..knowledge import get_kb
from ..params import Case, ask_text
from ..schemas import SMETCHIK, Evidence, ExpertResult, Status

NOT_INCLUDED = [
    "Опалубка, монтаж, работы и накладные расходы не входят: прайсов на них в базе нет.",
    "Доставка бетона и НДС не учтены: цены даны с завода, как в прайсах поставщиков.",
    "Арматура считается по цене Ø12 мм и допущению о расходе кг на 1 м³, это не проектное армирование.",
]


def check(case: Case) -> ExpertResult:
    kb = get_kb()
    p = case.params

    if not ({"slab", "cost"} & case.topics):
        return ExpertResult(
            expert=SMETCHIK,
            status=Status.SKIPPED,
            summary="Нечего оценивать: в описании нет плиты перекрытия или запроса сметы.",
        )

    missing = [
        name
        for name in ("slab_area_m2", "slab_thickness_mm", "concrete_class")
        if getattr(p, name) is None
    ]
    if missing:
        return ExpertResult(
            expert=SMETCHIK,
            status=Status.NEED_DATA,
            summary="Смета не посчитана: не хватает данных.",
            missing_params=[ask_text(n) for n in missing],
            details={"not_checked": NOT_INCLUDED},
        )

    assert p.slab_area_m2 is not None and p.slab_thickness_mm is not None and p.concrete_class
    rebar_rate = kb.consumption.get("rebar_kg_per_m3")
    if not rebar_rate:
        return ExpertResult(
            expert=SMETCHIK,
            status=Status.NEED_DATA,
            summary="В базе нет нормы расхода арматуры.",
            details={"not_checked": NOT_INCLUDED},
        )

    volume = p.slab_area_m2 * p.slab_thickness_mm / 1000
    rebar_kg = volume * float(rebar_rate["value"])
    quantities = [
        {"key": f"concrete:{p.concrete_class}", "title": f"Бетон {p.concrete_class}", "qty": round(volume, 3), "unit": "м³"},
        {"key": "rebar", "title": "Арматура А500С Ø12", "qty": round(rebar_kg, 1), "unit": "кг"},
    ]

    lines: list[dict[str, Any]] = []
    absent: list[str] = []
    for q in quantities:
        options = [item for item in kb.prices if item["material"] == q["key"]]
        if not options:
            absent.append(q["title"])
            continue
        best = min(options, key=lambda item: item["price_kzt"])
        lines.append(
            {
                "title": f"{q['title']} ({best['supplier']})",
                "qty": q["qty"],
                "unit": q["unit"],
                "price": best["price_kzt"],
                "sum": round(q["qty"] * best["price_kzt"]),
                "supplier": best["supplier"],
                "date": best["date"],
                "url": best.get("url", ""),
                "note": best.get("note", ""),
                "demo": bool(best.get("demo")),
                "verified": bool(best.get("verified")),
            }
        )

    details: dict[str, Any] = {"quantities": quantities, "budget": p.budget_kzt, "not_checked": NOT_INCLUDED}

    if absent:
        details["offers"] = []
        return ExpertResult(
            expert=SMETCHIK,
            status=Status.NEED_DATA,
            summary="В прайсах базы нет цены на: " + ", ".join(absent) + ". Смета не посчитана.",
            missing_params=[f"класс бетона из прайсов: {', '.join(sorted(m['material'].split(':')[1] for m in kb.prices if m['material'].startswith('concrete:')))}"]
            if any(a.startswith("Бетон") for a in absent)
            else [],
            details=details,
        )

    total = sum(line["sum"] for line in lines)
    suppliers = sorted({line["supplier"] for line in lines})
    offer = {
        "supplier": " + ".join(suppliers),
        "date": max(line["date"] for line in lines),
        "lines": lines,
        "total": total,
        "demo": any(line["demo"] for line in lines),
        "verified": all(line["verified"] for line in lines),
    }
    details["offers"] = [offer]
    details["cheapest"] = offer["supplier"]

    evidence = [
        Evidence(
            kind="price",
            ref=f"{line['supplier']}, цена от {line['date']}",
            detail=(
                f"{line['title'].split(' (')[0]}: {num(line['price'], 0)} ₸ за {line['unit']}, "
                f"{num(line['qty'])} {line['unit']} = {num(line['sum'], 0)} ₸. {line['note']} {line['url']}".strip()
            ),
            verified=line["verified"],
            demo=line["demo"],
            source_id=f"price:{line['supplier']}",
        )
        for line in lines
    ]
    evidence.append(
        Evidence(
            kind="data",
            ref=rebar_rate.get("title", "Расход арматуры"),
            detail=f"{num(float(rebar_rate['value']))} {rebar_rate.get('unit', '')}. Источник: {rebar_rate.get('source', '—')}",
            verified=bool(rebar_rate.get("verified")),
            demo=bool(rebar_rate.get("demo")),
            source_id="consumption:rebar_kg_per_m3",
        )
    )

    total_text = f"{num(total, 0)} ₸ (бетон и арматура, без опалубки, работ и доставки)"
    if p.budget_kzt is None:
        status = Status.ACCEPT
        summary = f"Материалы плиты: {total_text}. Бюджет не указан, сравнить не с чем."
    elif total <= p.budget_kzt:
        status = Status.ACCEPT
        summary = f"Материалы укладываются в бюджет: {total_text} при бюджете {num(p.budget_kzt, 0)} ₸."
    else:
        over = total - p.budget_kzt
        status = Status.REVISE
        summary = (
            f"Материалы не укладываются в бюджет: {total_text} при бюджете {num(p.budget_kzt, 0)} ₸, "
            f"превышение {num(over, 0)} ₸ ({num(over / p.budget_kzt * 100, 0)}%)."
        )

    return ExpertResult(expert=SMETCHIK, status=status, summary=summary, evidence=evidence, details=details)
