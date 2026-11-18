import time

from backend.app.pipeline import run_check, run_experts
from backend.app.schemas import (
    CONSTRUCTOR,
    NORMATIV,
    SMETCHIK,
    CheckRequest,
    ExpertResult,
    Status,
    Verdict,
)

REQUEST = CheckRequest(text="Жилой дом, 5 этажей.")


def ok(name):
    def check(request):
        return ExpertResult(expert=name, status=Status.ACCEPT, summary="ок")

    return check


def test_stub_experts_do_not_invent_a_verdict():
    response = run_check(REQUEST)
    assert response.stub_mode is True
    assert response.arbiter.verdict == Verdict.NEED_DATA
    assert {r.expert for r in response.experts} == {NORMATIV, CONSTRUCTOR, SMETCHIK}


def test_crashing_expert_becomes_unavailable():
    def broken(request):
        raise RuntimeError("boom")

    results = run_experts(
        REQUEST, {NORMATIV: ok(NORMATIV), CONSTRUCTOR: broken, SMETCHIK: ok(SMETCHIK)}
    )
    by_name = {r.expert: r for r in results}
    assert by_name[CONSTRUCTOR].status == Status.UNAVAILABLE
    assert by_name[NORMATIV].status == Status.ACCEPT


def test_flaky_expert_is_retried_once():
    calls = {"n": 0}

    def flaky(request):
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("first call fails")
        return ExpertResult(expert=NORMATIV, status=Status.ACCEPT, summary="ок")

    results = run_experts(REQUEST, {NORMATIV: flaky})
    assert results[0].status == Status.ACCEPT
    assert calls["n"] == 2


def test_expert_returning_wrong_name_is_unavailable():
    results = run_experts(REQUEST, {NORMATIV: ok(SMETCHIK)})
    assert results[0].expert == NORMATIV
    assert results[0].status == Status.UNAVAILABLE


def test_slow_expert_times_out():
    def slow(request):
        time.sleep(0.5)
        return ExpertResult(expert=NORMATIV, status=Status.ACCEPT, summary="ок")

    results = run_experts(REQUEST, {NORMATIV: slow}, timeout=0.05)
    assert results[0].status == Status.UNAVAILABLE
