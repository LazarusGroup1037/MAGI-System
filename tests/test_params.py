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
