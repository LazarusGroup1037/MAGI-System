"""Параметры проектного решения и их извлечение из текста.

Источники параметров, от сильного к слабому:
1. форма на сайте (человек ввёл явно);
2. правила разбора текста (регулярные выражения, точные и проверяемые);
3. ИИ-извлечение (заполняет только то, что не нашли первые два).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

# Название, форма для вопроса (кого/что), единица.
PARAM_META: dict[str, dict[str, str]] = {
    "building_type": {"label": "Тип здания", "ask": "тип здания", "unit": ""},
    "floors": {"label": "Этажность", "ask": "этажность", "unit": "эт."},
    "stair_width_m": {"label": "Ширина лестничного марша", "ask": "ширину лестничного марша", "unit": "м"},
    "step_height_mm": {"label": "Высота ступени", "ask": "высоту ступени", "unit": "мм"},
    "step_depth_mm": {"label": "Ширина проступи", "ask": "ширину проступи", "unit": "мм"},
    "exit_width_m": {"label": "Ширина эвакуационного выхода", "ask": "ширину эвакуационного выхода", "unit": "м"},
    "evac_distance_m": {"label": "Длина эвакуационного пути", "ask": "длину эвакуационного пути", "unit": "м"},
    "slab_span_m": {"label": "Пролёт плиты", "ask": "пролёт плиты", "unit": "м"},
    "slab_thickness_mm": {"label": "Толщина плиты", "ask": "толщину плиты", "unit": "мм"},
    "concrete_class": {"label": "Класс бетона", "ask": "класс бетона", "unit": ""},
    "load_kn_m2": {"label": "Нагрузка без собственного веса", "ask": "нагрузку на плиту без собственного веса", "unit": "кН/м²"},
    "slab_area_m2": {"label": "Площадь плиты", "ask": "площадь плиты", "unit": "м²"},
    "budget_kzt": {"label": "Бюджет", "ask": "бюджет", "unit": "₸"},
    "stair_headroom_m": {"label": "Высота прохода по маршу", "ask": "высоту прохода по лестничному маршу", "unit": "м"},
    "corridor_width_m": {"label": "Ширина общего коридора", "ask": "ширину общего коридора", "unit": "м"},
    "evac_height_m": {"label": "Высота эвакуационного пути", "ask": "высоту эвакуационного пути", "unit": "м"},
    "ceiling_height_m": {"label": "Высота потолков жилых комнат", "ask": "высоту потолков жилых комнат", "unit": "м"},
    "apt_corridor_height_m": {"label": "Высота внутриквартирного коридора", "ask": "высоту внутриквартирного коридора", "unit": "м"},
    "railing_gap_m": {"label": "Зазор между элементами ограждения", "ask": "расстояние между элементами решётчатого ограждения", "unit": "м"},
    "gsop": {"label": "Градусо-сутки отопительного периода (ГСОП)", "ask": "градусо-сутки отопительного периода (ГСОП) района", "unit": "°C·сут/год"},
    "wall_r": {"label": "Сопротивление теплопередаче наружной стены", "ask": "приведённое сопротивление теплопередаче наружной стены", "unit": "м²·°C/Вт"},
    "roof_r": {"label": "Сопротивление теплопередаче покрытия", "ask": "приведённое сопротивление теплопередаче покрытия", "unit": "м²·°C/Вт"},
    "floor_r": {"label": "Сопротивление теплопередаче перекрытия над неотапливаемым подвалом", "ask": "приведённое сопротивление теплопередаче перекрытия над неотапливаемым подвалом или подпольем", "unit": "м²·°C/Вт"},
    "seismicity": {"label": "Сейсмичность площадки", "ask": "сейсмичность площадки строительства", "unit": "баллов"},
    "structure_system": {"label": "Тип несущей системы", "ask": "тип несущей системы (каркас, стены, кладка и т.д.)", "unit": ""},
    "building_height_m": {"label": "Высота здания", "ask": "высоту здания", "unit": "м"},
}

# Типы несущих систем по таблице 9.2 СП РК 2.03-30-2017 (ключ -> подпись).
STRUCTURE_LABEL = {
    "steel_braced": "металлический каркас, рамно-связевый или связевый",
    "steel_frame": "металлический каркас, рамный",
    "rc_braced": "железобетонный каркас, рамно-связевый или связевый",
    "rc_frame": "железобетонный каркас, рамный",
    "rc_flat": "железобетонный безригельный каркас",
    "rc_wall_mono": "монолитные железобетонные стены",
    "rc_wall_panel": "крупнопанельные или объёмно-блочные стены",
    "complex_wall": "стены комплексной конструкции или монолитно-каменные",
    "masonry": "стены из кирпичной (каменной) кладки",
    "wood": "деревянные стены или деревянный рамный каркас",
}

BUILDING_LABEL = {"residential": "жилое", "public": "общественное", "industrial": "производственное"}


def ask_text(name: str) -> str:
    """Подпись для вопроса пользователю: 'толщину плиты, мм'."""
    meta = PARAM_META[name]
    return f"{meta['ask']}, {meta['unit']}" if meta["unit"] else meta["ask"]


_CONCRETE_RE = re.compile(r"^(?:B(\d{2}(?:\.5)?)|C(\d{2})/(\d{2}))$")


def normalize_concrete(raw: str) -> str | None:
    """'в25', 'B 25', 'c25/30' -> 'B25' / 'C25/30'. Неизвестный формат -> None."""
    s = raw.strip().upper().replace(" ", "").replace(",", ".")
    s = s.translate(str.maketrans({"В": "B", "С": "C"}))
    match = _CONCRETE_RE.match(s)
    return s if match else None


class Params(BaseModel):
    model_config = ConfigDict(extra="forbid")

    building_type: Literal["residential", "public", "industrial"] | None = None
    floors: int | None = Field(default=None, ge=1, le=200)
    stair_width_m: float | None = Field(default=None, ge=0.2, le=6)
    step_height_mm: float | None = Field(default=None, ge=50, le=400)
    step_depth_mm: float | None = Field(default=None, ge=100, le=600)
    exit_width_m: float | None = Field(default=None, ge=0.2, le=10)
    evac_distance_m: float | None = Field(default=None, gt=0, le=500)
    slab_span_m: float | None = Field(default=None, ge=0.5, le=30)
    slab_thickness_mm: float | None = Field(default=None, ge=40, le=1500)
    concrete_class: str | None = None
    load_kn_m2: float | None = Field(default=None, ge=0, le=100)
    slab_area_m2: float | None = Field(default=None, gt=0, le=100_000)
    budget_kzt: float | None = Field(default=None, gt=0, le=1e13)
    stair_headroom_m: float | None = Field(default=None, ge=0.5, le=6)
    corridor_width_m: float | None = Field(default=None, ge=0.3, le=6)
    evac_height_m: float | None = Field(default=None, ge=0.5, le=10)
    ceiling_height_m: float | None = Field(default=None, ge=1.5, le=10)
    apt_corridor_height_m: float | None = Field(default=None, ge=1.5, le=6)
    railing_gap_m: float | None = Field(default=None, gt=0, le=1)
    gsop: float | None = Field(default=None, ge=0, le=20000)
    wall_r: float | None = Field(default=None, ge=0.05, le=20)
    roof_r: float | None = Field(default=None, ge=0.05, le=30)
    floor_r: float | None = Field(default=None, ge=0.05, le=30)
    seismicity: int | None = Field(default=None, ge=1, le=10)
    structure_system: Literal[
        "steel_braced", "steel_frame", "rc_braced", "rc_frame", "rc_flat",
        "rc_wall_mono", "rc_wall_panel", "complex_wall", "masonry", "wood",
    ] | None = None
    building_height_m: float | None = Field(default=None, ge=2, le=500)

    @field_validator("concrete_class")
    @classmethod
    def _concrete(cls, value: str | None) -> str | None:
        if value is None or value == "":
            return None
        normalized = normalize_concrete(value)
        if normalized is None:
            raise ValueError("класс бетона должен быть вида B25 или C25/30")
        return normalized

    def given(self) -> dict[str, Any]:
        return {k: v for k, v in self.model_dump().items() if v is not None}


FIELD_NAMES = tuple(Params.model_fields)


def _valid(name: str, value: Any) -> tuple[bool, Any]:
    """Проверяет одно значение по границам модели. Возвращает (ок, нормализованное)."""
    try:
        parsed = Params.model_validate({name: value})
    except ValidationError:
        return False, None
    return True, getattr(parsed, name)


# ---------------------------------------------------------------- разбор текста

_NUM = r"(?P<n>\d+(?:[.,]\d+)?)"
_END = r"(?![а-яa-z0-9²])"
_LEN = rf"(?P<u>мм|см|м|метр\w*){_END}"
_MM = rf"(?P<u>мм|см){_END}"
_SPLIT = re.compile(r"(?<!\d)[.;!?]+|[.;!?]+(?!\d)|\n+")

_STAIR = r"(?:лестничн\w*\s+)?(?:марш\w*|лестниц\w*)"
_EXIT = r"(?:эвакуационн\w*\s+)?(?:выход\w*|двер\w*)"
_SLAB = r"(?:плит\w*|перекрыт\w*)"
_SEP = r"[:=\-–—]?"

_STAIR_WORDS = re.compile(r"марш|лестниц")

# (параметр, шаблоны, тип конвертации, запрещающий контекст)
_RULES: list[tuple[str, list[str], str, re.Pattern[str] | None]] = [
    (
        "stair_width_m",
        [
            rf"ширин\w*\s+{_STAIR}[^\d]{{0,15}}?{_NUM}\s*{_LEN}",
            rf"{_STAIR}\s+(?:\w+\s+){{0,2}}?ширин\w*[^\d]{{0,15}}?{_NUM}\s*{_LEN}",
            rf"{_STAIR}\s*{_SEP}\s*{_NUM}\s*{_LEN}",
        ],
        "m",
        re.compile(r"высот\w*\s+проход"),
    ),
    (
        "step_height_mm",
        [
            rf"высот\w*\s+(?:ступен\w*|подступен\w*)[^\d]{{0,15}}?{_NUM}\s*{_MM}",
            rf"(?:ступен\w*|подступен\w*)\s+(?:\w+\s+){{0,2}}?высот\w*[^\d]{{0,15}}?{_NUM}\s*{_MM}",
            rf"подступен\w*\s*{_SEP}\s*{_NUM}\s*{_MM}",
        ],
        "mm",
        None,
    ),
    (
        "step_depth_mm",
        [
            rf"ширин\w*\s+(?:ступен\w*|проступ\w*)[^\d]{{0,15}}?{_NUM}\s*{_MM}",
            rf"(?:ступен\w*|проступ\w*)\s+(?:\w+\s+){{0,2}}?(?:ширин\w*|глубин\w*)[^\d]{{0,15}}?{_NUM}\s*{_MM}",
            rf"проступ\w*\s*{_SEP}\s*{_NUM}\s*{_MM}",
        ],
        "mm",
        None,
    ),
    (
        "exit_width_m",
        [
            rf"ширин\w*\s+{_EXIT}[^\d]{{0,15}}?{_NUM}\s*{_LEN}",
            rf"{_EXIT}\s+(?:\w+\s+){{0,2}}?ширин\w*[^\d]{{0,15}}?{_NUM}\s*{_LEN}",
            rf"{_EXIT}\s*{_SEP}\s*{_NUM}\s*{_LEN}",
        ],
        "m",
        None,
    ),
    (
        "evac_distance_m",
        [
            rf"(?:расстояни\w*|длин\w*)\s+(?:\w+\s+){{0,2}}?(?:эвакуац\w*\s+)?пут\w*[^\d]{{0,15}}?{_NUM}\s*{_LEN}",
            rf"эвакуац\w*\s+пут\w*[^\d]{{0,20}}?{_NUM}\s*{_LEN}",
        ],
        "m",
        re.compile(r"высот"),
    ),
    (
        "slab_span_m",
        [rf"пролет\w*[^\d]{{0,20}}?{_NUM}\s*{_LEN}"],
        "m",
        _STAIR_WORDS,
    ),
    (
        "slab_thickness_mm",
        [
            rf"толщин\w*\s+(?:монолитн\w*\s+)?{_SLAB}[^\d]{{0,15}}?{_NUM}\s*{_LEN}",
            rf"{_SLAB}[^\d]{{0,40}}?толщин\w*[^\d]{{0,15}}?{_NUM}\s*{_LEN}",
            rf"{_SLAB}\s*{_SEP}\s*{_NUM}\s*{_MM}",
        ],
        "mm",
        None,
    ),
    (
        "stair_headroom_m",
        [rf"высот\w*\s+проход\w*[^\d]{{0,25}}?{_NUM}\s*{_LEN}"],
        "m",
        None,
    ),
    (
        "corridor_width_m",
        [
            rf"ширин\w*\s+(?:общ\w+\s+)?коридор\w*[^\d]{{0,15}}?{_NUM}\s*{_LEN}",
            rf"коридор\w*\s+(?:\w+\s+){{0,2}}?ширин\w*[^\d]{{0,15}}?{_NUM}\s*{_LEN}",
        ],
        "m",
        re.compile(r"квартир"),
    ),
    (
        "evac_height_m",
        [rf"высот\w*\s+эвакуац\w*\s+пут\w*[^\d]{{0,15}}?{_NUM}\s*{_LEN}"],
        "m",
        None,
    ),
    (
        "ceiling_height_m",
        [
            rf"высот\w*\s+потолк\w*(?:\s+\w+){{0,3}}?[^\d]{{0,15}}?{_NUM}\s*{_LEN}",
            rf"потолк\w*\s*{_SEP}\s*{_NUM}\s*{_LEN}",
        ],
        "m",
        None,
    ),
    (
        "building_height_m",
        [
            rf"высот\w*\s+(?:здани\w*|дом\w*)[^\d]{{0,15}}?{_NUM}\s*{_LEN}",
            rf"(?:здани\w*|дом\w*)\s+высотой\s*{_NUM}\s*{_LEN}",
        ],
        "m",
        None,
    ),
    (
        "apt_corridor_height_m",
        [rf"высот\w*\s+внутриквартирн\w*\s+(?:коридор\w*|холл\w*)[^\d]{{0,15}}?{_NUM}\s*{_LEN}"],
        "m",
        None,
    ),
    (
        "railing_gap_m",
        [
            rf"(?:расстояни\w*|зазор\w*|шаг\w*)\s+между\s+(?:\w+\s+){{0,2}}?(?:балясин\w*|стойк\w*|прутьям\w*|элемент\w*)(?:\s+\w+){{0,2}}?[^\d]{{0,15}}?{_NUM}\s*{_LEN}",
        ],
        "m",
        None,
    ),
    (
        "gsop",
        [r"(?:гсоп|градусо[\s-]*сут\w*)(?:\s+\w+){0,3}?[^\d]{0,15}?(?P<n>\d{1,2}\s\d{3}|\d{3,5})(?!\d)"],
        "plain",
        None,
    ),
    (
        "seismicity",
        [
            r"сейсмичност\w*(?:\s+\w+){0,3}?[^\d]{0,15}?(?P<n>\d{1,2})(?!\d)",
            r"(?P<n>\d{1,2})\s*-?\s*балл\w*",
        ],
        "plain",
        None,
    ),
    (
        "building_height_m",
        [rf"высот\w*\s+(?:здани\w*|дома|корпус\w*)[^\d]{{0,15}}?{_NUM}\s*{_LEN}"],
        "m",
        None,
    ),
    (
        "wall_r",
        [rf"сопротивлени\w*\s+теплопередач\w*\s+(?:наружн\w+\s+)?стен\w*[^\d]{{0,15}}?{_NUM}(?![\d])"],
        "plain",
        None,
    ),
    (
        "roof_r",
        [rf"сопротивлени\w*\s+теплопередач\w*\s+(?:покрыти\w*|кровл\w*|чердачн\w+\s+перекрыти\w*)[^\d]{{0,15}}?{_NUM}(?![\d])"],
        "plain",
        None,
    ),
    (
        "floor_r",
        [rf"сопротивлени\w*\s+теплопередач\w*\s+перекрыти\w*\s+над\s+(?:\w+\s+){{0,2}}?(?:подвал\w*|подполь\w*)[^\d]{{0,15}}?{_NUM}(?![\d])"],
        "plain",
        None,
    ),
]

_COMPILED = [(name, [re.compile(p) for p in pats], conv, ban) for name, pats, conv, ban in _RULES]

_LOAD_RE = re.compile(
    rf"нагрузк\w*[^\d]{{0,25}}?{_NUM}\s*(?P<u>кн\s*/\s*м\s*(?:2|²)|кпа|кгс?\s*/\s*м\s*(?:2|²))"
)
_AREA_RE = re.compile(rf"площад\w*[^\d]{{0,25}}?{_NUM}\s*(?:м\s*(?:2|²)|кв\.?\s*м\w*)")
_BUDGET_RE = re.compile(
    r"бюджет\w*[^\d]{0,15}?(?P<n>\d[\d\s]*(?:[.,]\d+)?)\s*(?P<u>млн|миллион\w*|тыс\w*|тг|тенге|₸)?"
)
_FLOORS_RES = [
    re.compile(r"(?P<n>\d{1,3})\s*-?\s*(?:этаж\w*|эт\b)"),
    re.compile(r"этажност\w*[^\d]{0,10}?(?P<n>\d{1,3})"),
]
_CONCRETE_B = re.compile(r"(?<![a-zа-я0-9])[bв](?P<n>\d{2}(?:[.,]5)?)(?![\d])")
_CONCRETE_C = re.compile(r"(?<![a-zа-я0-9])[cс]\s?(?P<a>\d{2})\s?/\s?(?P<b>\d{2})(?!\d)")

_BUILDING = [
    ("residential", re.compile(r"жил\w*\s+(?:дом|здани|корпус|комплекс)|многоквартир|жилой|жилая")),
    ("public", re.compile(r"общественн|офис|школ\w*|больниц|торгов\w*|детск\w*\s+сад|гостиниц")),
    ("industrial", re.compile(r"производств|цех|склад|промышлен")),
]

# Только однозначные формулировки: «каркас» без уточнения не разбираем, тип выбирает человек.
_STRUCTURE = [
    ("rc_flat", re.compile(r"безригельн|безбалочн")),
    ("rc_wall_panel", re.compile(r"крупнопанельн|объемно[\s-]*блочн|панельн\w*(?:\s+\w+){0,2}?\s+(?:дом|здани)")),
    ("rc_wall_mono", re.compile(r"монолитн\w*(?:\s+железобетонн\w*)?(?:\s+\w+){0,2}?\s+(?:стен|здани|дом)")),
    ("complex_wall", re.compile(r"комплексн\w*\s+конструкц|монолитно[\s-]*каменн")),
    ("steel_braced", re.compile(r"металлическ\w*\s+каркас\w*\s+(?:рамно[\s-]*)?связев|связев\w*\s+металлическ\w*\s+каркас")),
    ("rc_braced", re.compile(r"(?:железобетонн\w*|монолитн\w*)\s+каркас\w*,?\s+(?:рамно[\s-]*)?связев|рамно[\s-]*связев\w*\s+(?:железобетонн\w*\s+)?каркас")),
    ("steel_frame", re.compile(r"металлическ\w*\s+каркас|стальн\w*\s+каркас")),
    ("rc_frame", re.compile(r"(?:железобетонн\w*|монолитн\w*|сборн\w*)\s+каркас|каркасн\w*\s+(?:жилой\s+)?(?:дом|здани)")),
    ("masonry", re.compile(r"кирпичн\w*(?:\s+\w+){0,2}?\s+(?:дом|здани|стен)|кладк|каменн\w*(?:\s+\w+){0,2}?\s+(?:дом|здани|стен)")),
    ("wood", re.compile(r"деревянн\w*(?:\s+\w+){0,2}?\s+(?:дом|здани|стен|каркас)|бревенч|брусов\w*(?:\s+\w+){0,2}?\s+дом")),
]

_TOPIC_WORDS = {
    "stairs": re.compile(r"лестниц|марш|ступен|проступ"),
    "exit": re.compile(r"эвакуац(?!ионн\w*\s+пут)|выход|двер"),
    "slab": re.compile(r"плит|бетон|перекрыт\w*\b(?!\s+над)"),
    "cost": re.compile(r"смет|стоимост|бюджет|цен[аыу]"),
    "evac_path": re.compile(r"эвакуационн\w*\s+пут|(?<!квартирный )(?<!квартирного )коридор"),
    "room": re.compile(r"потолк|внутриквартирн"),
    "railing": re.compile(r"ограждени|балясин|балкон|лоджи|решетчат"),
    "thermal": re.compile(r"теплопередач|теплозащит|утеплен|теплоизоляц|гсоп|градусо"),
    "seismic": re.compile(r"сейсм"),
}
_TOPIC_PARAMS = {
    "stairs": ("stair_width_m", "step_height_mm", "step_depth_mm", "stair_headroom_m"),
    "exit": ("exit_width_m", "evac_distance_m"),
    "evac_path": ("corridor_width_m", "evac_height_m"),
    "slab": ("slab_span_m", "slab_thickness_mm", "concrete_class", "load_kn_m2", "slab_area_m2"),
    "cost": ("budget_kzt", "slab_area_m2"),
    "room": ("ceiling_height_m", "apt_corridor_height_m"),
    "railing": ("railing_gap_m",),
    "thermal": ("gsop", "wall_r", "roof_r", "floor_r"),
    "seismic": ("seismicity", "structure_system", "building_height_m"),
}


def _f(raw: str) -> float:
    return float(raw.replace(",", "."))


def _meters(value: float, unit: str) -> float:
    if unit == "мм":
        return value / 1000
    if unit == "см":
        return value / 100
    return value


def _millimeters(value: float, unit: str) -> float:
    if unit == "мм":
        return value
    if unit == "см":
        return value * 10
    return value * 1000


@dataclass
class TextExtraction:
    values: dict[str, Any] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)


def extract_from_text(text: str) -> TextExtraction:
    t = text.lower().replace("ё", "е")
    out = TextExtraction()
    clauses = [c.strip() for c in _SPLIT.split(t) if c and c.strip()]

    def put(name: str, value: Any) -> None:
        if name in out.values:
            return
        ok, normalized = _valid(name, value)
        if ok:
            out.values[name] = normalized
        else:
            label = PARAM_META[name]["label"]
            out.warnings.append(f"{label}: значение {value} вне допустимых границ, пропущено")

    for clause in clauses:
        for name, patterns, conv, ban in _COMPILED:
            if name in out.values or (ban and ban.search(clause)):
                continue
            for pattern in patterns:
                m = pattern.search(clause)
                if m:
                    value = _f(re.sub(r"\s+", "", m.group("n")))
                    unit = m.groupdict().get("u")
                    if conv == "plain":
                        put(name, value)
                    else:
                        put(name, _meters(value, unit) if conv == "m" else _millimeters(value, unit))
                    break

        m = _LOAD_RE.search(clause)
        if m:
            value = _f(m.group("n"))
            unit = m.group("u")
            put("load_kn_m2", round(value * 0.00981, 3) if unit.startswith("кг") else value)

        m = _AREA_RE.search(clause)
        if m:
            put("slab_area_m2", _f(m.group("n")))

        m = _BUDGET_RE.search(clause)
        if m:
            digits = re.sub(r"\s+", "", m.group("n"))
            if digits:
                value = _f(digits)
                unit = (m.group("u") or "").strip()
                if unit.startswith(("млн", "миллион")):
                    value *= 1_000_000
                elif unit.startswith("тыс"):
                    value *= 1_000
                put("budget_kzt", value)

        for floors_re in _FLOORS_RES:
            m = floors_re.search(clause)
            if m:
                put("floors", int(m.group("n")))
                break

    m = _CONCRETE_C.search(t)
    if m:
        put("concrete_class", f"C{m.group('a')}/{m.group('b')}")
    else:
        m = _CONCRETE_B.search(t)
        if m:
            put("concrete_class", f"B{m.group('n').replace(',', '.')}")

    for kind, pattern in _BUILDING:
        if pattern.search(t):
            put("building_type", kind)
            break

    for kind, pattern in _STRUCTURE:
        if pattern.search(t):
            put("structure_system", kind)
            break

    return out


def detect_topics(text: str, values: dict[str, Any]) -> set[str]:
    t = text.lower().replace("ё", "е")
    topics = set()
    for topic, pattern in _TOPIC_WORDS.items():
        if pattern.search(t) or any(values.get(p) is not None for p in _TOPIC_PARAMS[topic]):
            topics.add(topic)
    return topics


def sanitize_ai(raw: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    """Оставляет только допустимые поля и значения из ответа ИИ."""
    clean: dict[str, Any] = {}
    warnings: list[str] = []
    for name, value in raw.items():
        if name not in FIELD_NAMES or value is None or value == "":
            continue
        ok, normalized = _valid(name, value)
        if ok and normalized is not None:
            clean[name] = normalized
        else:
            warnings.append(f"ИИ вернул недопустимое значение для «{PARAM_META[name]['label']}», оно отброшено")
    return clean, warnings


@dataclass
class Case:
    """Разобранный случай: всё, что нужно экспертам."""

    text: str
    params: Params
    sources: dict[str, str]
    topics: set[str]
    warnings: list[str] = field(default_factory=list)


def build_case(
    text: str,
    form: Params | None = None,
    ai_values: dict[str, Any] | None = None,
) -> Case:
    extraction = extract_from_text(text)
    values: dict[str, Any] = {}
    sources: dict[str, str] = {}

    for name, value in extraction.values.items():
        values[name] = value
        sources[name] = "text"
    for name, value in (ai_values or {}).items():
        if name not in values:
            values[name] = value
            sources[name] = "ai"
    if form is not None:
        for name, value in form.given().items():
            values[name] = value
            sources[name] = "form"

    params = Params.model_validate(values)
    topics = detect_topics(text, params.given())
    return Case(text=text, params=params, sources=sources, topics=topics, warnings=extraction.warnings)
