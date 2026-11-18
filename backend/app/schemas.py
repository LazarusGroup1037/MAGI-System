"""Единый формат данных MAGI-System.

Каждый эксперт возвращает ExpertResult. Арбитр принимает список таких
результатов и возвращает ArbiterResult. Эти модели - контракт между частями
проекта: менять их нужно осознанно и сообщать всей команде.
"""

from enum import Enum

from pydantic import BaseModel, Field

NORMATIV = "normativ"
CONSTRUCTOR = "constructor"
SMETCHIK = "smetchik"

EXPERT_LABEL = {
    NORMATIV: "Норматив",
    CONSTRUCTOR: "Конструктор",
    SMETCHIK: "Сметчик",
}


class Status(str, Enum):
    ACCEPT = "accept"
    REVISE = "revise"
    REJECT = "reject"
    NEED_DATA = "need_data"
    UNAVAILABLE = "unavailable"


STATUS_LABEL = {
    Status.ACCEPT: "Принять",
    Status.REVISE: "Доработать",
    Status.REJECT: "Отклонить",
    Status.NEED_DATA: "Нужны данные",
    Status.UNAVAILABLE: "Недоступен",
}


class Verdict(str, Enum):
    ACCEPT = "accept"
    ACCEPT_WITH_NOTES = "accept_with_notes"
    REVISE = "revise"
    REJECT = "reject"
    NEED_DATA = "need_data"
    INCONCLUSIVE = "inconclusive"


class Evidence(BaseModel):
    """Доказательство вывода эксперта: пункт нормы, расчёт или строка прайса."""

    kind: str = Field(description="norm | calculation | price")
    ref: str = Field(description="Документ и пункт, имя формулы или поставщик")
    detail: str = ""


class CheckRequest(BaseModel):
    text: str = Field(min_length=1, max_length=20000)
    budget_kzt: float | None = Field(default=None, gt=0)


class ExpertResult(BaseModel):
    expert: str
    status: Status
    summary: str
    evidence: list[Evidence] = Field(default_factory=list)
    missing_params: list[str] = Field(default_factory=list)
    stub: bool = False


class ArbiterResult(BaseModel):
    verdict: Verdict
    reasons: list[str] = Field(default_factory=list)
    agreement: str = ""
    dissent: list[str] = Field(default_factory=list)
    questions: list[str] = Field(default_factory=list)


class CheckResponse(BaseModel):
    experts: list[ExpertResult]
    arbiter: ArbiterResult
    stub_mode: bool
    disclaimer: str
