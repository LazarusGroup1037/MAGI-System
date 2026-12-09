import time

from backend.app import pipeline
from backend.app.evaluation import run_eval
from backend.app.llm import LLMService
from backend.app.params import Params, build_case
from backend.app.ratelimit import RateLimiter
from backend.app.schemas import CONSTRUCTOR, NORMATIV, SMETCHIK, CheckRequest, ExpertResult, Status, Verdict

OFFLINE = LLMService(env={})
MOCKUP = "Жилой дом, 5 этажей. Лестничный марш шириной 0,9 м. Плита перекрытия, пролёт 6 м."


def check(text="", params=None, use_ai=False):
    return pipeline.run_check(CheckRequest(text=text, params=params, use_ai=use_ai), service=OFFLINE)


def test_mockup_scenario_end_to_end():
    r = check(MOCKUP)
    assert r.arbiter.verdict == Verdict.REVISE
    status = {e.expert: e.status for e in r.experts}
    assert status[NORMATIV] == Status.REVISE and status[CONSTRUCTOR] == Status.NEED_DATA
    assert r.data_quality == "unverified" and r.disclaimer
    assert any("Укажите" in q and "толщину" in q for q in r.arbiter.questions)


def test_garbage_input_asks_for_data_instead_of_inventing():
    r = check("Сет нищи 1 штук суши")
    assert r.arbiter.verdict == Verdict.NEED_DATA
    assert r.data_quality == "none"


def test_full_safe_design_is_accepted():
    r = check(
        "5-этажный жилой дом. Ширина лестничного марша 1,2 м. Плита перекрытия толщиной 200 мм, "
        "пролёт 4 м, бетон B25, нагрузка 3 кН/м2, площадь 100 м2. Бюджет 2,5 млн тенге."
    )
    assert r.arbiter.verdict == Verdict.ACCEPT


def test_ai_flag_without_keys_degrades_honestly():
    r = check(MOCKUP, use_ai=True)
    # без ключей это штатный режим: плашки «недоступно» быть не должно (находка тестировщиков КТ 4)
    assert r.ai.enabled is False and r.ai.notes == []


def test_experts_crash_is_retried_then_marked_unavailable():
    calls = []

    def boom(case):
        calls.append(1)
        raise RuntimeError("упал")

    case = build_case("", Params(floors=5))
    out = pipeline.run_experts(case, {NORMATIV: boom})
    assert out[0].status == Status.UNAVAILABLE and len(calls) == pipeline.RETRIES + 1


def test_flaky_expert_recovers_on_retry():
    state = {"n": 0}

    def flaky(case):
        state["n"] += 1
        if state["n"] == 1:
            raise RuntimeError("раз")
        return ExpertResult(expert=NORMATIV, status=Status.ACCEPT, summary="ок")

    out = pipeline.run_experts(build_case("", Params(floors=5)), {NORMATIV: flaky})
    assert out[0].status == Status.ACCEPT


def test_expert_returning_wrong_name_is_unavailable():
    def liar(case):
        return ExpertResult(expert=CONSTRUCTOR, status=Status.ACCEPT, summary="я не я")

    out = pipeline.run_experts(build_case("", Params(floors=5)), {NORMATIV: liar})
    assert out[0].expert == NORMATIV and out[0].status == Status.UNAVAILABLE


def test_expert_timeout_is_unavailable_and_arbiter_never_accepts():
    def slow(case):
        time.sleep(1.0)
        return ExpertResult(expert=CONSTRUCTOR, status=Status.ACCEPT, summary="поздно")

    fast_ok = lambda name: (lambda case: ExpertResult(expert=name, status=Status.ACCEPT, summary="ок"))  # noqa: E731
    t0 = time.monotonic()
    out = pipeline.run_experts(
        build_case("", Params(floors=5)),
        {NORMATIV: fast_ok(NORMATIV), CONSTRUCTOR: slow, SMETCHIK: fast_ok(SMETCHIK)},
        timeout=0.2,
    )
    assert time.monotonic() - t0 < 0.9
    assert {r.expert: r.status for r in out}[CONSTRUCTOR] == Status.UNAVAILABLE
    from backend.app.arbiter import decide

    assert decide(out).verdict == Verdict.INCONCLUSIVE


def test_evaluation_all_cases_pass_and_no_dangerous_misses():
    report = run_eval()
    assert report["total"] >= 15
    assert report["dangerous_misses"] == []
    assert report["passed"] == report["total"], [r for r in report["rows"] if not r["ok"]]


def test_rate_limiter():
    now = [0.0]
    rl = RateLimiter(2, 10, clock=lambda: now[0])
    assert rl.allow("a")[0] and rl.allow("a")[0]
    ok, retry = rl.allow("a")
    assert not ok and retry > 0
    assert rl.allow("b")[0]
    now[0] = 11
    assert rl.allow("a")[0]
