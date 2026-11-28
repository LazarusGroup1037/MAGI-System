import pytest

from backend.app.params import (
    Params,
    build_case,
    detect_topics,
    extract_from_text,
    normalize_concrete,
    sanitize_ai,
)


def values(text):
    return extract_from_text(text).values


def test_mockup_text():
    v = values("Жилой дом, 5 этажей. Лестничный марш шириной 0,9 м. Плита перекрытия, пролёт 6 м.")
    assert v == {"floors": 5, "stair_width_m": 0.9, "slab_span_m": 6.0, "building_type": "residential"}


def test_garbage_gives_nothing():
    e = extract_from_text("Сет нищи 1 штук суши")
    assert e.values == {} and e.warnings == []
    assert detect_topics("Сет нищи 1 штук суши", e.values) == set()


def test_stairs_and_exit_with_units():
    v = values(
        "5-этажный жилой дом. Ширина лестничного марша — 1200 мм. Высота ступени 150 мм, "
        "ширина проступи 300 мм. Эвакуационный выход шириной 0.9 м. Длина эвакуационного пути 35 м."
    )
    assert v["stair_width_m"] == 1.2
    assert v["step_height_mm"] == 150
    assert v["step_depth_mm"] == 300
    assert v["exit_width_m"] == 0.9
    assert v["evac_distance_m"] == 35
    assert v["floors"] == 5


def test_slab_block_and_budget_multipliers():
    v = values(
        "Монолитная плита перекрытия, толщиной 200 мм, пролёт 4,5 м, бетон В25, "
        "нагрузка 3 кН/м2, площадь плиты 120 м2. Бюджет 5 млн тенге"
    )
    assert v["slab_thickness_mm"] == 200
    assert v["slab_span_m"] == 4.5
    assert v["concrete_class"] == "B25"
    assert v["load_kn_m2"] == 3
    assert v["slab_area_m2"] == 120
    assert v["budget_kzt"] == 5_000_000


def test_eurocode_class_kg_load_and_spaced_budget():
    v = values("плита перекрытия 180 мм, бетон C25/30, нагрузка 250 кг/м2, бюджет 5 000 000 ₸")
    assert v["concrete_class"] == "C25/30"
    assert v["load_kn_m2"] == pytest.approx(2.453, abs=0.001)
    assert v["budget_kzt"] == 5_000_000
    assert v["slab_thickness_mm"] == 180


def test_stair_flight_span_is_not_taken_for_slab_span():
    v = values("Лестница, 2 пролёта по 3 м. Марш 0,9 м")
    assert "slab_span_m" not in v
    assert v["stair_width_m"] == 0.9
    assert "slab" not in detect_topics("Лестница, 2 пролёта по 3 м. Марш 0,9 м", v)


def test_step_height_is_not_taken_for_stair_width():
    v = values("Лестница, ступень высотой 150 мм")
    assert v == {"step_height_mm": 150}


def test_out_of_range_values_are_dropped_with_warning():
    e = extract_from_text("Лестничный марш шириной 25 м")
    assert "stair_width_m" not in e.values
    assert e.warnings


def test_normalize_concrete():
    assert normalize_concrete("в25") == "B25"
    assert normalize_concrete("c25/30") == "C25/30"
    assert normalize_concrete("гравий") is None


def test_params_rejects_unknown_fields_and_bad_values():
    with pytest.raises(Exception):
        Params.model_validate({"color": "red"})
    with pytest.raises(Exception):
        Params.model_validate({"floors": 0})
    with pytest.raises(Exception):
        Params.model_validate({"concrete_class": "кирпич"})


def test_priority_form_over_text_over_ai():
    case = build_case(
        "Лестничный марш шириной 0,9 м. Плита перекрытия, пролёт 6 м.",
        Params(stair_width_m=1.3),
        {"stair_width_m": 0.5, "slab_span_m": 9.0, "floors": 7},
    )
    assert case.params.stair_width_m == 1.3 and case.sources["stair_width_m"] == "form"
    assert case.params.slab_span_m == 6.0 and case.sources["slab_span_m"] == "text"
    assert case.params.floors == 7 and case.sources["floors"] == "ai"


def test_sanitize_ai_drops_unknown_and_invalid():
    clean, warnings = sanitize_ai(
        {"floors": 5, "stair_width_m": 99, "hack": "rm -rf", "concrete_class": "в25", "budget_kzt": None}
    )
    assert clean == {"floors": 5, "concrete_class": "B25"}
    assert len(warnings) == 1


def test_new_geometry_params():
    v = values(
        "Жилой дом. Высота потолков жилых комнат 2,5 м. Высота внутриквартирного коридора 2,0 м. "
        "Ширина общего коридора 1,1 м. Высота эвакуационного пути 1,9 м. Высота прохода по маршу 1,95 м. "
        "Расстояние между балясинами 150 мм"
    )
    assert v["ceiling_height_m"] == 2.5 and v["apt_corridor_height_m"] == 2.0
    assert v["corridor_width_m"] == 1.1 and v["evac_height_m"] == 1.9
    assert v["stair_headroom_m"] == 1.95 and v["railing_gap_m"] == 0.15
    # высота пути и высота прохода не должны превращаться в длину пути и ширину марша
    assert "evac_distance_m" not in v and "stair_width_m" not in v


def test_thermal_params_with_spaced_gsop():
    v = values("ГСОП 4 500. Сопротивление теплопередаче наружной стены 2,8 м2·°C/Вт. Сопротивление теплопередаче покрытия 4,2")
    assert v["gsop"] == 4500 and v["wall_r"] == 2.8 and v["roof_r"] == 4.2


def test_new_topics_are_detected_without_triggering_old_ones():
    t = "Жилой дом. ГСОП 4000. Сопротивление теплопередаче перекрытия над неотапливаемым подвалом 3,0"
    assert detect_topics(t, values(t)) == {"thermal"}
    t = "Высота потолков 2,6 м"
    assert detect_topics(t, values(t)) == {"room"}


def test_seismic_params_from_text():
    v = extract_from_text("Кирпичный жилой дом, 9 этажей, сейсмичность 8 баллов, высота здания 30 м.").values
    assert v["seismicity"] == 8 and v["structure_system"] == "masonry" and v["building_height_m"] == 30
    assert extract_from_text("Монолитный железобетонный жилой дом.").values["structure_system"] == "rc_wall_mono"
    assert extract_from_text("Железобетонный каркас, рамно-связевый.").values["structure_system"] == "rc_braced"
