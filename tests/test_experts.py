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


# ---------------------------------------------------------------- Норматив: новые темы (СП РК 3.02-101, СН РК 2.04-07)


def n(text, **params):
    return normativ.check(case(text, **params))


def test_ceiling_height_rule_is_inclusive_and_cites_clause():
    r = n("Жилой дом, 5 этажей. Высота потолков жилых комнат 2,5 м.")
    assert r.status == Status.REVISE and "п. 4.4.4.6" in r.summary and "СП РК 3.02-101-2012" in r.summary
    assert n("Жилой дом, 5 этажей. Высота потолков жилых комнат 2,7 м.").status == Status.ACCEPT


def test_optional_rules_do_not_demand_data():
    # вопрос про потолки не должен требовать ширину выхода или марша
    r = n("Жилой дом. Высота потолков 2,8 м.")
    assert r.status == Status.ACCEPT and r.missing_params == []


@pytest.mark.parametrize(
    "text,status",
    [
        ("Жилой дом. Высота эвакуационного пути 1,9 м.", Status.REVISE),
        ("Жилой дом. Высота эвакуационного пути 2 м.", Status.ACCEPT),
        ("Жилой дом. Ширина общего коридора 1,1 м.", Status.REVISE),
        ("Жилой дом. Ширина общего коридора 1,2 м.", Status.ACCEPT),
        ("Жилой дом. Высота прохода по маршу 1,9 м.", Status.REVISE),
        ("Жилой дом. Высота внутриквартирного коридора 2,0 м.", Status.REVISE),
        ("Жилой дом. Решётчатое ограждение балкона, расстояние между балясинами 150 мм.", Status.REVISE),
        ("Жилой дом. Решётчатое ограждение балкона, расстояние между балясинами 120 мм.", Status.ACCEPT),
    ],
)
def test_new_geometry_rules(text, status):
    assert n(text).status == status


def test_apartment_corridor_width_is_not_taken_for_common_corridor():
    c = case("Жилой дом. Ширина внутриквартирного коридора 0,9 м.")
    assert c.params.corridor_width_m is None
    assert "evac_path" not in c.topics


# ширина стены по формуле Rтр = a × ГСОП + b (СН РК 2.04-07-2022, табл. 4, жилые здания)
@pytest.mark.parametrize(
    "gsop,wall,roof,floor",
    [(2000, 2.1, 3.2, 2.8), (3000, 2.45, 3.7, 3.25), (4000, 2.8, 4.2, 3.7), (5000, 3.15, 4.7, 4.15), (6000, 3.5, 5.2, 4.6), (7000, 3.85, 5.7, 5.05)],
)
def test_thermal_formulas_reproduce_every_table_value(gsop, wall, roof, floor):
    base = f"Жилой дом. ГСОП {gsop}. "
    for word, value in (("наружной стены", wall), ("покрытия", roof), ("перекрытия над неотапливаемым подвалом", floor)):
        assert n(base + f"Сопротивление теплопередаче {word} {str(value).replace('.', ',')}.").status == Status.ACCEPT
        assert n(base + f"Сопротивление теплопередаче {word} {str(round(value - 0.05, 2)).replace('.', ',')}.").status == Status.REVISE


def test_thermal_between_table_points_uses_formula():
    # ГСОП 4500: стена 0,00035 × 4500 + 1,4 = 2,975
    r = n("Жилой дом. ГСОП 4500. Сопротивление теплопередаче наружной стены 2,9.")
    assert r.status == Status.REVISE and "2,975" in r.summary
    assert "по формуле" in r.evidence[0].detail


def test_thermal_without_gsop_asks_for_it_instead_of_guessing():
    r = n("Жилой дом. Сопротивление теплопередаче наружной стены 3,0.")
    assert r.status == Status.NEED_DATA and any("ГСОП" in m for m in r.missing_params)


def test_thermal_not_checked_for_non_residential():
    r = n("Общественное здание. ГСОП 4000. Сопротивление теплопередаче наружной стены 2,0.")
    assert r.status == Status.SKIPPED and r.details["not_applicable"]


def test_thermal_text_does_not_trigger_the_constructor():
    c = constructor.check(case("Жилой дом. ГСОП 4000. Сопротивление теплопередаче перекрытия над неотапливаемым подвалом 3,0."))
    assert c.status == Status.SKIPPED


# ---------------------------------------------------------------- Норматив: сейсмика (таблица 9.2, правила «по таблице»)


def test_seismic_masonry_floors_limit_by_seismicity():
    # по таблице: кирпичное здание — 4 эт. при 7 баллах, 3 при 8, 2 при 9
    assert n("Кирпичный жилой дом, 4 этажа, сейсмичность 7 баллов.").status == Status.ACCEPT
    r = n("Кирпичный жилой дом, 5 этажей, сейсмичность 7 баллов.")
    assert r.status == Status.REVISE and "СП РК 2.03-30" in r.summary
    assert n("Кирпичный жилой дом, 3 этажа, сейсмичность 9 баллов.").status == Status.REVISE


def test_seismic_zero_in_table_says_not_allowed():
    r = n("Кирпичный жилой дом, 1 этаж, сейсмичность 10 баллов.")
    assert r.status == Status.REVISE
    assert "не допускается при такой сейсмичности" in r.summary
    assert "требуется не допускается" not in r.summary


def test_seismic_height_is_optional_but_checked_when_given():
    r = n("Железобетонный каркасный жилой дом, 6 этажей, высота здания 30 м, сейсмичность 8 баллов.")
    assert r.status == Status.REVISE and "Высота здания" in r.summary  # по таблице при 8 баллах не более 25 м


def test_seismic_asks_for_seismicity_and_structure_instead_of_guessing():
    r = n("Жилой дом, 5 этажей. Сейсмостойкость.")
    assert r.status == Status.NEED_DATA
    assert any("сейсмичность" in m for m in r.missing_params)


def test_seismic_not_applicable_below_7_points():
    r = n("Кирпичный жилой дом, 9 этажей, сейсмичность 6 баллов.")
    assert r.status == Status.SKIPPED and r.details["not_applicable"]
