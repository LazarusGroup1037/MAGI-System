import json

from backend.app import pipeline
from backend.app.arbiter import decide
from backend.app.experts import ai_helper
from backend.app.llm import LLMService
from backend.app.schemas import AI_EXPERT, CONSTRUCTOR, NORMATIV, CheckRequest, ExpertResult, Status, Verdict

SPAN7 = "Жилой дом, 5 этажей. Плита перекрытия толщиной 300 мм, пролёт 7,5 м, бетон B25, нагрузка 3 кН/м2, площадь 100 м2."
NO_BASE = "Склад с вентиляцией и системой дымоудаления на 3 этажа."


def svc(reply):
    """ИИ-заглушка: на любой запрос отвечает reply (dict -> JSON или исключение)."""

    gap_calls = []

    def post(url, headers, body, timeout):
        system = body["systemInstruction"]["parts"][0]["text"]
        if "не покрывают" not in system:  # извлечение параметров и пояснение: пустой ответ, база разберёт сама
            return {"candidates": [{"content": {"parts": [{"text": "{}"}]}}]}
        gap_calls.append(1)
        if isinstance(reply, Exception):
            raise reply
        return {"candidates": [{"content": {"parts": [{"text": json.dumps(reply, ensure_ascii=False)}]}}]}

    service = LLMService(env={"GEMINI_API_KEY": "k", "MAGI_MODEL_GEMINI": "m"}, http_post=post, sleep=lambda s: None)
    service.gap_calls = gap_calls
    return service


def run(text, reply):
    return pipeline.run_check(CheckRequest(text=text, use_ai=True), service=svc(reply))


def gap_calls(text):
    service = svc({})
    pipeline.run_check(CheckRequest(text=text, use_ai=True), service=service)
    return len(service.gap_calls)


def finding(complies, source="СП РК 1.01, п. 1", **kw):
    f = {"topic": "тема", "requirement": "не более L/250", "actual": "L/200", "complies": complies, "comment": "ок", "source": source}
    f.update(kw)
    return {"findings": [f]}


def test_ai_helper_not_called_when_base_has_no_gaps():
    assert gap_calls("5-этажный жилой дом. Ширина лестничного марша 1,2 м.") == 0
    assert gap_calls(SPAN7) == 1


def test_ai_fills_gap_and_influences_verdict_with_source():
    r = run(SPAN7, finding("no"))
    ai = next(e for e in r.experts if e.expert == AI_EXPERT)
    assert ai.status == Status.REVISE and ai.evidence[0].kind == "ai" and ai.evidence[0].ref == "СП РК 1.01, п. 1"
    assert r.arbiter.verdict == Verdict.REVISE and any("от ИИ" in x for x in r.arbiter.reasons)


def test_ai_without_confident_source_gives_no_reference():
    r = run(SPAN7, finding("no", source=None))
    ai = next(e for e in r.experts if e.expert == AI_EXPERT)
    assert ai.evidence[0].ref == "источник ИИ не назвал"


def test_urls_and_unknown_sources_are_dropped():
    assert ai_helper.sanitize(finding("no", source="https://example.com/norm"))[0]["source"] is None
    assert ai_helper.sanitize(finding("unknown"))[0]["source"] is None
    assert ai_helper.sanitize({"findings": [{"requirement": "x", "complies": "maybe"}]})[0]["complies"] == "unknown"
    assert ai_helper.sanitize({"findings": "junk"}) == []


def test_ai_accept_only_gives_accept_with_notes_never_plain_accept():
    r = run(SPAN7, finding("yes"))
    assert r.arbiter.verdict == Verdict.ACCEPT_WITH_NOTES


def test_ai_never_rejects():
    res = ai_helper.build_result(ai_helper.sanitize(finding("no")), "m")
    assert res.status == Status.REVISE


def test_ai_failure_falls_back_to_base_verdict():
    from backend.app.llm import LLMError

    r = run(SPAN7, LLMError("HTTP 503", True))
    assert all(e.expert != AI_EXPERT for e in r.experts)
    assert r.arbiter.verdict == Verdict.NEED_DATA and any("ИИ-помощник" in n for n in r.ai.notes)


def test_ai_helper_covers_topic_missing_in_base():
    r = run(NO_BASE, finding("yes"))
    assert any(e.expert == AI_EXPERT for e in r.experts)
    assert r.arbiter.verdict == Verdict.ACCEPT_WITH_NOTES


def test_arbiter_base_reject_is_not_overridden_by_ai_accept():
    base = [
        ExpertResult(expert=NORMATIV, status=Status.REJECT, summary="грубо"),
        ExpertResult(expert=CONSTRUCTOR, status=Status.ACCEPT, summary="ок"),
        ExpertResult(expert=AI_EXPERT, status=Status.ACCEPT, summary="ок по ИИ"),
    ]
    assert decide(base).verdict == Verdict.REJECT


COLUMN = "Железобетонная колонна 400x400 мм, высота 3 м, нагрузка 1200 кН. Стоимость колонны 150 000 тенге."


def roles_reply():
    return {
        "findings": [
            {"role": "constructor", "topic": "несущая способность колонны", "requirement": "N не более 1500 кН", "actual": "1200 кН",
             "complies": "yes", "comment": "запас есть", "source": None, "needs": []},
            {"role": "smetchik", "topic": "стоимость", "requirement": "около 130 000 тенге", "actual": "150 000 тенге",
             "complies": "no", "comment": "оценка выше рынка", "source": None, "needs": ["объём бетона"]},
        ]
    }


def test_ai_acts_as_constructor_and_smetchik_when_code_has_no_data():
    r = run(COLUMN, roles_reply())
    ai = next(e for e in r.experts if e.expert == AI_EXPERT)
    roles = {f["role"] for f in ai.details["findings"]}
    assert roles == {"constructor", "smetchik"}
    assert any("оценка ИИ, не из прайса" == ev.ref for ev in ai.evidence)
    assert r.arbiter.verdict == Verdict.ACCEPT_WITH_NOTES


def test_cost_finding_alone_never_gives_revise_or_reject():
    res = ai_helper.build_result(ai_helper.sanitize({"findings": roles_reply()["findings"][1:]}), "m")
    assert res.status == Status.ACCEPT


def test_constructor_no_finding_gives_revise():
    data = roles_reply()
    data["findings"][0]["complies"] = "no"
    assert run(COLUMN, data).arbiter.verdict == Verdict.REVISE


def test_slab_text_does_not_trigger_constructor_or_smetchik_gap():
    from backend.app.params import build_case
    from backend.app.pipeline import run_experts

    text = "Плита перекрытия толщиной 200 мм, пролёт 4 м, бетон B25, нагрузка 3 кН/м2, площадь 100 м2. Бюджет 2 млн тенге."
    case = build_case(text, None)
    gaps = ai_helper.find_gaps(run_experts(case), case)
    assert not any(g.startswith(("Конструктор", "Сметчик")) for g in gaps)
