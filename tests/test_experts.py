import pytest

from backend.app.experts import constructor, normativ, smetchik
from backend.app.params import Params, build_case
from backend.app.schemas import Status


def case(text="", **params):
    return build_case(text, Params(**params) if params else None)


# ---------------------------------------------------------------- Норматив


def test_normativ_revise_cites_clause_and_is_not_demo():
    r = normativ.check(case("5-этажный жилой дом. Лестничный марш шириной 0,9 м."))
    assert r.status == Status.REVISE
    assert "п. 4.4.3.6, табл. 6" in r.summary
    ev = r.evidence[0]
    assert ev.kind == "norm" and ev.demo is False and ev.verified is False and ev.source_id == "SPRK3.02-101-4.4.3.6-t6"


def test_normativ_threshold_is_inclusive_and_has_no_invented_reject_level():
    stair = lambda w: normativ.check(case(f"5-этажный жилой дом. Ширина лестничного марша {w} м.")).status  # noqa: E731
    assert stair("1,05") == Status.ACCEPT
    assert stair("1,0") == Status.REVISE
    assert stair("0,5") == Status.REVISE  # порога «отклонить» в нормах нет, выдумывать его нельзя


def test_normativ_exit_width_rule():
    r = normativ.check(case("Эвакуационный выход шириной 0,7 м."))
    assert r.status == Status.REVISE and "п. 4.2.19" in r.summary
    assert normativ.check(case("Эвакуационный выход шириной 0,8 м.")).status == Status.ACCEPT


def test_normativ_asks_for_conditions_it_needs():
    r = normativ.check(case("Лестничный марш шириной 1,2 м."))
    assert r.status == Status.NEED_DATA
    assert any("этажность" in m for m in r.missing_params)
    assert any("тип здания" in m for m in r.missing_params)


def test_normativ_not_applicable_is_skipped():
    r = normativ.check(case("Жилой дом, 1 этаж. Лестничный марш шириной 0,9 м."))
    assert r.status == Status.SKIPPED
    assert r.details["not_applicable"][0]["id"] == "SPRK3.02-101-4.4.3.6-t6"


def test_normativ_slab_has_no_numeric_rule_and_says_so():
    r = normativ.check(case("Плита перекрытия толщиной 200 мм, пролёт 4 м."))
    assert r.status == Status.SKIPPED and r.evidence == []


def test_normativ_unknown_topic_asks_what_to_check():
    r = normativ.check(case("Сет нищи 1 штук суши"))
    assert r.status == Status.NEED_DATA
    assert "supported_topics" in r.details


# ---------------------------------------------------------------- Конструктор


def hand_limit_n(span):
    """N в L/N по таблице 19 СНиП 2.01.07-85: (1; 120), (3; 150), (6; 200), между точками линейно."""
    if span <= 1:
        return 120
    if span <= 3:
        return 120 + 30 * (span - 1) / 2
    return 150 + 50 * (span - 3) / 3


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
        (6, 80, 3, Status.REJECT),
        (2, 100, 3, Status.ACCEPT),
    ],
)
def test_constructor_matches_hand_calculation(span, h, load, status):
    r = constructor.check(case(f"Плита перекрытия толщиной {h} мм, пролёт {span} м, бетон B25, нагрузка {load} кН/м2."))
    expected = hand_deflection(span, h, load)
    assert r.details["result"]["deflection_mm"] == pytest.approx(expected, rel=1e-3)
    assert r.details["result"]["limit_mm"] == pytest.approx(span * 1000 / hand_limit_n(span), rel=1e-3)
    assert r.status == status


def test_constructor_known_values():
    r = constructor.check(case(slab_span_m=6, slab_thickness_mm=120, concrete_class="B25", load_kn_m2=3))
    assert r.details["result"]["deflection_mm"] == pytest.approx(46.875, abs=0.01)
    assert r.details["result"]["ratio"] == pytest.approx(1.5625, abs=0.001)


def test_constructor_limit_depends_on_span_by_interpolation():
    r = constructor.check(case(slab_span_m=4, slab_thickness_mm=200, concrete_class="B25", load_kn_m2=3))
    assert r.details["result"]["limit_mm"] == pytest.approx(4000 / (150 + 50 / 3), rel=1e-3)
    assert r.details["result"]["deflection_mm"] == pytest.approx(2.667, abs=0.01)


def test_constructor_refuses_spans_beyond_the_table():
    r = constructor.check(case(slab_span_m=7, slab_thickness_mm=200, concrete_class="B25", load_kn_m2=3))
    assert r.status == Status.NEED_DATA and "result" not in r.details
    assert any("не более 6" in m for m in r.missing_params)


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
    assert data and all(e.verified is False and not e.demo for e in data)


# ---------------------------------------------------------------- Сметчик

SLAB = dict(slab_thickness_mm=200, concrete_class="B25", slab_area_m2=100)
# 100 м² × 0,2 м = 20 м³ бетона × 31 000 = 620 000; арматура 20 м³ × 100 кг = 2 000 кг × 318 = 636 000
TOTAL = 1_256_000


def test_smetchik_total_by_hand_and_prices_have_supplier_and_date():
    r = smetchik.check(case(**SLAB, budget_kzt=2_000_000))
    offer = r.details["offers"][0]
    assert offer["total"] == TOTAL
    assert [l["sum"] for l in offer["lines"]] == [620_000, 636_000]
    assert all(l["supplier"] and l["date"] for l in offer["lines"])
    assert r.status == Status.ACCEPT
    assert all(e.demo is False and e.verified is False for e in r.evidence)


def test_smetchik_over_budget_is_revise_with_excess():
    r = smetchik.check(case(**SLAB, budget_kzt=1_200_000))
    assert r.status == Status.REVISE and "56 000" in r.summary


def test_smetchik_says_what_is_not_included():
    r = smetchik.check(case(**SLAB))
    assert r.status == Status.ACCEPT and "Бюджет не указан" in r.summary
    assert any("Опалубка" in line for line in r.details["not_checked"])


def test_smetchik_class_without_price_is_need_data_not_a_guess():
    r = smetchik.check(case(slab_thickness_mm=200, concrete_class="C25/30", slab_area_m2=100))
    assert r.status == Status.NEED_DATA and "Бетон C25/30" in r.summary


def test_smetchik_needs_area_and_skips_without_slab():
    r = smetchik.check(case(slab_thickness_mm=200, concrete_class="B25"))
    assert r.status == Status.NEED_DATA and any("площадь" in m for m in r.missing_params)
    assert smetchik.check(case("Лестничный марш шириной 1 м.")).status == Status.SKIPPED
