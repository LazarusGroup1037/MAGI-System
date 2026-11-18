"""Эксперт «Сметчик».

База: прайсы поставщиков и нормы расхода (data/smetchik/*.json).

Что делает эксперт: по плите перекрытия считает объёмы (бетон, арматура,
опалубка), складывает цену у каждого поставщика, у которого есть все позиции,
и сравнивает самое дешёвое предложение с бюджетом.
Смета не влияет на безопасность: превышение бюджета даёт замечание.
"""

from __future__ import annotations

from typing import Any

from ..fmt import num
from ..knowledge import get_kb
from ..params import Case, ask_text
from ..schemas import SMETCHIK, Evidence, ExpertResult, Status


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
        )

    assert p.slab_area_m2 is not None and p.slab_thickness_mm is not None and p.concrete_class
    rebar_rate = kb.consumption.get("rebar_kg_per_m3")
    form_rate = kb.consumption.get("formwork_m2_per_m2")
    if not rebar_rate or not form_rate:
        return ExpertResult(
            expert=SMETCHIK,
            status=Status.NEED_DATA,
            summary="В базе нет норм расхода арматуры и опалубки.",
        )

    volume = p.slab_area_m2 * p.slab_thickness_mm / 1000
    rebar_kg = volume * float(rebar_rate["value"])
    formwork_m2 = p.slab_area_m2 * float(form_rate["value"])
    quantities = [
        {"key": f"concrete:{p.concrete_class}", "title": f"Бетон {p.concrete_class}", "qty": round(volume, 3), "unit": "м³"},
        {"key": "rebar", "title": "Арматура", "qty": round(rebar_kg, 1), "unit": "кг"},
        {"key": "formwork", "title": "Опалубка", "qty": round(formwork_m2, 2), "unit": "м²"},
    ]

    by_supplier: dict[str, dict[str, dict[str, Any]]] = {}
    for item in kb.prices:
        by_supplier.setdefault(item["supplier"], {})[item["material"]] = item

    offers: list[dict[str, Any]] = []
    incomplete: list[dict[str, Any]] = []
    for supplier, items in by_supplier.items():
        lines, absent = [], []
        for q in quantities:
            item = items.get(q["key"])
            if item is None:
                absent.append(q["title"])
                continue
            lines.append(
                {
                    "title": q["title"],
                    "qty": q["qty"],
                    "unit": q["unit"],
                    "price": item["price_kzt"],
                    "sum": round(q["qty"] * item["price_kzt"]),
                    "date": item["date"],
                    "demo": bool(item.get("demo")),
                    "verified": bool(item.get("verified")),
                }
            )
        if absent:
            incomplete.append({"supplier": supplier, "missing": absent})
            continue
        offers.append(
            {
                "supplier": supplier,
                "date": max(line["date"] for line in lines),
                "lines": lines,
                "total": sum(line["sum"] for line in lines),
                "demo": any(line["demo"] for line in lines),
                "verified": all(line["verified"] for line in lines),
            }
        )

    details: dict[str, Any] = {"quantities": quantities, "incomplete": incomplete, "budget": p.budget_kzt}

    if not offers:
        details["offers"] = []
        return ExpertResult(
            expert=SMETCHIK,
            status=Status.NEED_DATA,
            summary="Ни у одного поставщика в базе нет всех нужных позиций.",
            details=details,
        )

    offers.sort(key=lambda o: o["total"])
    cheapest = offers[0]
    details["offers"] = offers
    details["cheapest"] = cheapest["supplier"]

    evidence = [
        Evidence(
            kind="price",
            ref=f"{o['supplier']}, прайс от {o['date']}",
            detail=f"итого {num(o['total'], 0)} ₸",
            verified=o["verified"],
            demo=o["demo"],
            source_id=f"price:{o['supplier']}",
        )
        for o in offers
    ]
    for key, row in (("rebar_kg_per_m3", rebar_rate), ("formwork_m2_per_m2", form_rate)):
        evidence.append(
            Evidence(
                kind="data",
                ref=row.get("title", key),
                detail=f"{num(float(row['value']))} {row.get('unit', '')}. Источник: {row.get('source', '—')}",
                verified=bool(row.get("verified")),
                demo=bool(row.get("demo")),
                source_id=f"consumption:{key}",
            )
        )

    total_text = f"{num(cheapest['total'], 0)} ₸ ({cheapest['supplier']})"
    if p.budget_kzt is None:
        status = Status.ACCEPT
        summary = f"Минимальная стоимость плиты: {total_text}. Бюджет не указан, сравнить не с чем."
    elif cheapest["total"] <= p.budget_kzt:
        status = Status.ACCEPT
        summary = f"Укладывается в бюджет: {total_text} при бюджете {num(p.budget_kzt, 0)} ₸."
    else:
        over = cheapest["total"] - p.budget_kzt
        status = Status.REVISE
        summary = (
            f"Не укладывается в бюджет: минимум {total_text} при бюджете {num(p.budget_kzt, 0)} ₸, "
            f"превышение {num(over, 0)} ₸ ({num(over / p.budget_kzt * 100, 0)}%)."
        )

    return ExpertResult(expert=SMETCHIK, status=status, summary=summary, evidence=evidence, details=details)
