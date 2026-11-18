import pytest

from backend.app.experts import constructor, normativ, smetchik
from backend.app.params import Params, build_case
from backend.app.schemas import Status


def case(text="", **params):
    return build_case(text, Params(**params) if params else None)


# ---------------------------------------------------------------- Норматив


def test_normativ_revise_cites_clause_and_flags_demo():
    r = normativ.check(case("5-этажный жилой дом. Лестничный марш шириной 0,9 м."))
    assert r.status == Status.REVISE
    assert "п. 1.1" in r.summary
    ev = r.evidence[0]
    assert ev.kind == "norm" and ev.demo is True and ev.verified is False and ev.source_id == "DEMO-N-001"


def test_normativ_reject_threshold():
    assert normativ.check(case("5-этажный жилой дом. Лестничный марш шириной 0,7 м.")).status == Status.REJECT
    assert normativ.check(case("5-этажный жилой дом. Лестничный марш шириной 0,8 м.")).status == Status.REVISE


def test_normativ_asks_for_conditions_it_needs():
    r = normativ.check(case("Лестничный марш шириной 1,2 м."))
    assert r.status == Status.NEED_DATA
    assert any("этажность" in m for m in r.missing_params)
    assert any("тип здания" in m for m in r.missing_params)


def test_normativ_optional_rules_are_listed_as_unchecked_not_blocking():
    r = normativ.check(case("5-этажный жилой дом. Ширина лестничного марша 1,2 м."))
    assert r.status == Status.ACCEPT
    assert {u["id"] for u in r.details["unchecked"]} == {"DEMO-N-002", "DEMO-N-003"}


def test_normativ_not_applicable_is_skipped():
    r = normativ.check(case("Жилой дом, 2 этажа. Лестничный марш шириной 0,9 м."))
    assert r.status == Status.SKIPPED
    assert r.details["not_applicable"][0]["id"] == "DEMO-N-001"


def test_normativ_unknown_topic_asks_what_to_check():
    r = normativ.check(case("Сет нищи 1 штук суши"))
    assert r.status == Status.NEED_DATA
    assert "supported_topics" in r.details


# ---------------------------------------------------------------- Конструктор


def hand_deflection(span, h_mm, load, e_mpa=30000, rho=25, k=0.5):
    h = h_mm / 1000
    q = rho * h + load
    ei = k * e_mpa * 1000 * h**3 / 12
    return 5 * q * span**4 / (384 * ei) * 1000


@pytest.mark.parametrize(
    "span,h,load,status",
    [
        (4, 200, 3, Status.ACCEPT),
        (6, 160, 4, Status.REVISE),
        (6, 120, 3, Status.REVISE),
        (8, 120, 5, Status.REJECT),
    ],
)
def test_constructor_matches_hand_calculation(span, h, load, status):
    r = constructor.check(case(f"Плита перекрытия толщиной {h} мм, пролёт {span} м, бетон B25, нагрузка {load} кН/м2."))
    expected = hand_deflection(span, h, load)
    assert r.details["result"]["deflection_mm"] == pytest.approx(expected, rel=1e-3)
    assert r.details["result"]["limit_mm"] == pytest.approx(span * 1000 / 200)
    assert r.status == status


def test_constructor_known_values():
    r = constructor.check(case(slab_span_m=6, slab_thickness_mm=120, concrete_class="B25", load_kn_m2=3))
    assert r.details["result"]["deflection_mm"] == pytest.approx(46.875, abs=0.01)
    assert r.details["result"]["ratio"] == pytest.approx(1.5625, abs=0.001)


def test_constructor_recommendation_actually_fixes_the_deflection():
    r = constructor.check(case(slab_span_m=6, slab_thickness_mm=120, concrete_class="B25", load_kn_m2=3))
    h = r.details["result"]["recommended_min_mm"]
    assert h and h > 120
    assert hand_deflection(6, h, 3) <= 30
    assert hand_deflection(6, h - 10, 3) > 30
    comfort = r.details["result"]["recommended_comfort_mm"]
    assert comfort >= h and hand_deflection(6, comfort, 3) <= 30 * 0.8


def test_constructor_curve_is_monotonic_and_contains_current_thickness():
    r = constructor.check(case(slab_span_m=6, slab_thickness_mm=160, concrete_class="B25", load_kn_m2=4))
    curve = r.details["curve"]
    ys = curve["deflection_mm"]
    assert all(a > b for a, b in zip(ys, ys[1:]))
    assert 160 in curve["thickness_mm"]


def test_constructor_never_guesses_missing_data():
    r = constructor.check(case("Плита перекрытия, пролёт 6 м."))
    assert r.status == Status.NEED_DATA
    assert "result" not in r.details
    assert len(r.missing_params) == 3


def test_constructor_unknown_concrete_class():
    r = constructor.check(case("Плита перекрытия толщиной 200 мм, пролёт 4 м, бетон B99, нагрузка 3 кН/м2."))
    assert r.status == Status.NEED_DATA
    assert "B25" in r.details["available_classes"]


def test_constructor_skips_without_slab_and_lists_what_it_did_not_check():
    assert constructor.check(case("Лестничный марш шириной 1 м.")).status == Status.SKIPPED
    r = constructor.check(case(slab_span_m=4, slab_thickness_mm=200, concrete_class="B25", load_kn_m2=3))
    assert any("Прочность" in line for line in r.details["not_checked"])


def test_constructor_evidence_marks_assumptions_as_unverified():
    r = constructor.check(case(slab_span_m=4, slab_thickness_mm=200, concrete_class="B25", load_kn_m2=3))
    data = [e for e in r.evidence if e.kind == "data"]
    assert data and all(e.verified is False and e.demo for e in data)


# ---------------------------------------------------------------- Сметчик

SLAB = dict(slab_thickness_mm=200, concrete_class="B25", slab_area_m2=100)


def test_smetchik_totals_by_hand():
    r = smetchik.check(case(**SLAB, budget_kzt=2_000_000))
    totals = {o["supplier"]: o["total"] for o in r.details["offers"]}
    assert totals == {"ДЕМО-Поставщик А": 2_000_000, "ДЕМО-Поставщик Б": 2_130_000, "ДЕМО-Поставщик В": 1_928_000}
    assert r.details["cheapest"] == "ДЕМО-Поставщик В"
    assert r.status == Status.ACCEPT


def test_smetchik_over_budget_is_revise_with_excess():
    r = smetchik.check(case(**SLAB, budget_kzt=1_900_000))
    assert r.status == Status.REVISE
    assert "28 000" in r.summary


def test_smetchik_without_budget_still_reports_cost():
    r = smetchik.check(case(**SLAB))
    assert r.status == Status.ACCEPT and "Бюджет не указан" in r.summary


def test_smetchik_supplier_without_all_items_is_excluded():
    r = smetchik.check(case(slab_thickness_mm=200, concrete_class="C25/30", slab_area_m2=100))
    assert [o["supplier"] for o in r.details["offers"]] == ["ДЕМО-Поставщик А", "ДЕМО-Поставщик Б"]
    assert r.details["incomplete"][0]["supplier"] == "ДЕМО-Поставщик В"


def test_smetchik_needs_area_and_skips_without_slab():
    r = smetchik.check(case(slab_thickness_mm=200, concrete_class="B25"))
    assert r.status == Status.NEED_DATA and any("площадь" in m for m in r.missing_params)
    assert smetchik.check(case("Лестничный марш шириной 1 м.")).status == Status.SKIPPED
