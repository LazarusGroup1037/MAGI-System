"""Единый формат данных MAGI System.

Каждый эксперт возвращает ExpertResult. Арбитр принимает список таких
результатов и возвращает ArbiterResult. Эти модели - контракт между частями
проекта: менять их нужно осознанно и сообщать всей команде.
"""

from enum import Enum
from typing import Any

from pydantic import BaseModel, Field, model_validator

from .config import MAX_TEXT_CHARS
from .params import Params

NORMATIV = "normativ"
CONSTRUCTOR = "constructor"
SMETCHIK = "smetchik"
# Три отдельных ИИ-агента: у каждого своя база, промпт и модель. Ответ помечен как непроверенный.
AI_NORMATIV = "ai_normativ"
AI_CONSTRUCTOR = "ai_constructor"
AI_SMETCHIK = "ai_smetchik"
AI_EXPERTS = (AI_NORMATIV, AI_CONSTRUCTOR, AI_SMETCHIK)
AI_OF = {NORMATIV: AI_NORMATIV, CONSTRUCTOR: AI_CONSTRUCTOR, SMETCHIK: AI_SMETCHIK}  # кодовый эксперт -> его ИИ

EXPERT_LABEL = {
    NORMATIV: "Норматив",
    CONSTRUCTOR: "Конструктор",
    SMETCHIK: "Сметчик",
    AI_NORMATIV: "Норматив-ИИ",
    AI_CONSTRUCTOR: "Конструктор-ИИ",
    AI_SMETCHIK: "Сметчик-ИИ",
}


class Status(str, Enum):
    ACCEPT = "accept"
    REVISE = "revise"
    REJECT = "reject"
    NEED_DATA = "need_data"
    UNAVAILABLE = "unavailable"
    SKIPPED = "skipped"


STATUS_LABEL = {
    Status.ACCEPT: "Принять",
    Status.REVISE: "Доработать",
    Status.REJECT: "Отклонить",
    Status.NEED_DATA: "Нужны данные",
    Status.UNAVAILABLE: "Недоступен",
    Status.SKIPPED: "Не применимо",
}


class Verdict(str, Enum):
    ACCEPT = "accept"
    ACCEPT_WITH_NOTES = "accept_with_notes"
    REVISE = "revise"
    REJECT = "reject"
    NEED_DATA = "need_data"
    INCONCLUSIVE = "inconclusive"


class Evidence(BaseModel):
    """Доказательство вывода: пункт нормы, расчёт, значение из базы или строка прайса."""

    kind: str = Field(description="norm | calculation | data | price | ai")
    ref: str = Field(description="Документ и пункт, формула, название данных или поставщик")
    detail: str = ""
    verified: bool | None = None
    demo: bool = False
    source_id: str = ""


class CheckRequest(BaseModel):
    text: str = Field(default="", max_length=MAX_TEXT_CHARS)
    params: Params | None = None
    use_ai: bool = True

    @model_validator(mode="after")
    def _not_empty(self) -> "CheckRequest":
        has_params = self.params is not None and bool(self.params.given())
        if not self.text.strip() and not has_params:
            raise ValueError("Опишите проектное решение или заполните параметры.")
        return self


class ExpertResult(BaseModel):
    expert: str
    status: Status
    summary: str
    evidence: list[Evidence] = Field(default_factory=list)
    missing_params: list[str] = Field(default_factory=list)
    details: dict[str, Any] = Field(default_factory=dict)


class ArbiterResult(BaseModel):
    verdict: Verdict
    reasons: list[str] = Field(default_factory=list)
    agreement: str = ""
    dissent: list[str] = Field(default_factory=list)
    questions: list[str] = Field(default_factory=list)


class ParamOut(BaseModel):
    name: str
    label: str
    unit: str
    value: float | int | str
    source: str = Field(description="form | text | ai")


class AIInfo(BaseModel):
    enabled: bool = False
    extraction_model: str | None = None
    filled: list[str] = Field(default_factory=list)
    narrative: str | None = None
    narrative_model: str | None = None
    notes: list[str] = Field(default_factory=list)


class CheckResponse(BaseModel):
    experts: list[ExpertResult]
    arbiter: ArbiterResult
    params: list[ParamOut]
    topics: list[str]
    ai: AIInfo
    data_quality: str = Field(description="demo | unverified | verified | none")
    notices: list[str] = Field(default_factory=list)
    disclaimer: str
