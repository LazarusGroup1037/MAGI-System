from backend.app.arbiter import decide
from backend.app.schemas import (
    CONSTRUCTOR,
    NORMATIV,
    SMETCHIK,
    ExpertResult,
    Status,
    Verdict,
)


def res(expert, status, **kwargs):
    return ExpertResult(expert=expert, status=status, summary=f"{expert} {status.value}", **kwargs)


def trio(normativ, constructor, smetchik, **kwargs):
    return [
        res(NORMATIV, normativ, **kwargs.get("n", {})),
        res(CONSTRUCTOR, constructor, **kwargs.get("c", {})),
        res(SMETCHIK, smetchik, **kwargs.get("s", {})),
    ]


def test_all_accept():
    out = decide(trio(Status.ACCEPT, Status.ACCEPT, Status.ACCEPT))
    assert out.verdict == Verdict.ACCEPT
    assert out.agreement == "3 из 3: принять"
    assert out.dissent == []


def test_normativ_reject_is_veto_over_everyone():
    out = decide(trio(Status.REJECT, Status.ACCEPT, Status.ACCEPT))
    assert out.verdict == Verdict.REJECT
    assert out.agreement == "2 из 3: принять"


def test_constructor_reject_beats_revise_and_accept():
    out = decide(trio(Status.REVISE, Status.REJECT, Status.ACCEPT))
    assert out.verdict == Verdict.REJECT


def test_two_revise_one_accept_matches_mockup():
    out = decide(trio(Status.REVISE, Status.REVISE, Status.ACCEPT))
    assert out.verdict == Verdict.REVISE
    assert out.agreement == "2 из 3: доработать"
    assert out.dissent == ["Сметчик"]


def test_safety_revise_is_not_overridden_by_two_accepts():
    out = decide(trio(Status.REVISE, Status.ACCEPT, Status.ACCEPT))
    assert out.verdict == Verdict.REVISE


def test_cost_problem_with_safe_design_is_accept_with_notes():
    out = decide(trio(Status.ACCEPT, Status.ACCEPT, Status.REVISE))
    assert out.verdict == Verdict.ACCEPT_WITH_NOTES


def test_cost_unavailable_with_safe_design_is_accept_with_notes():
    out = decide(trio(Status.ACCEPT, Status.ACCEPT, Status.UNAVAILABLE))
    assert out.verdict == Verdict.ACCEPT_WITH_NOTES


def test_safety_expert_unavailable_never_accepts():
    out = decide(trio(Status.ACCEPT, Status.UNAVAILABLE, Status.ACCEPT))
    assert out.verdict == Verdict.INCONCLUSIVE


def test_reject_beats_unavailable_expert():
    out = decide(trio(Status.REJECT, Status.UNAVAILABLE, Status.ACCEPT))
    assert out.verdict == Verdict.REJECT


def test_missing_safety_expert_is_inconclusive():
    results = [res(NORMATIV, Status.ACCEPT), res(SMETCHIK, Status.ACCEPT)]
    assert decide(results).verdict == Verdict.INCONCLUSIVE


def test_need_data_collects_questions_without_duplicates():
    out = decide(
        trio(
            Status.NEED_DATA,
            Status.NEED_DATA,
            Status.ACCEPT,
            n={"missing_params": ["этажность"]},
            c={"missing_params": ["класс бетона", "пролёт"]},
        )
    )
    assert out.verdict == Verdict.NEED_DATA
    assert out.questions == [
        "Норматив: укажите этажность",
        "Конструктор: укажите класс бетона",
        "Конструктор: укажите пролёт",
    ]


def test_safety_revise_beats_need_data():
    out = decide(trio(Status.REVISE, Status.NEED_DATA, Status.ACCEPT))
    assert out.verdict == Verdict.REVISE


def test_no_agreement_when_all_opinions_differ():
    out = decide(trio(Status.REVISE, Status.NEED_DATA, Status.ACCEPT))
    assert out.agreement == "согласия нет, мнения расходятся"
