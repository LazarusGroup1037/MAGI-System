import json

import pytest

from backend.app import pipeline
from backend.app.arbiter import decide
from backend.app.experts import ai_agents
from backend.app.llm import LLMError, LLMService
from backend.app.schemas import (
    AI_CONSTRUCTOR,
    AI_NORMATIV,
    AI_SMETCHIK,
    CONSTRUCTOR,
    NORMATIV,
    SMETCHIK,
    CheckRequest,
    ExpertResult,
    Status,
    Verdict,
)

ENV = {"GEMINI_API_KEY": "g", "MAGI_MODEL_GEMINI": "gm"}
STAIRS = "Жилой дом, 5 этажей. Лестничный марш шириной 1,2 м."
COLUMN = "Железобетонная колонна 400x400 мм, высота 3 м, нагрузка 1200 кН. Стоимость колонны 150 000 тенге."
AGENT_KEY = {"«Норматив»": "normativ", "«Конструктор»": "constructor", "«Сметчик»": "smetchik"}


def finding(complies="yes", **kw):
    f = {"topic": "тема", "requirement": "требование", "actual": "в решении", "complies": complies, "comment": "ок",
         "source_id": None, "source": None, "needs": []}
    f.update(kw)
    return f


def make(replies):
    """replies: имя агента (normativ/constructor/smetchik) -> список findings | исключение. Остальные роли отвечают пустым JSON."""
    calls = {"normativ": [], "constructor": [], "smetchik": [], "other": []}

    def post(url, headers, body, timeout):
        assert "generativelanguage" in url, "все ИИ идут только в Gemini"
        system = body["systemInstruction"]["parts"][0]["text"]
        agent = next((v for k, v in AGENT_KEY.items() if "ИИ-агент " + k in system), None)
        calls[agent or "other"].append(system)
        reply = replies.get(agent) if agent else []
        if isinstance(reply, Exception):
            raise reply
        text = json.dumps({"findings": reply or []}, ensure_ascii=False) if agent else "{}"
        return {"candidates": [{"content": {"parts": [{"text": text}]}}]}

    return LLMService(env=ENV, http_post=post, sleep=lambda s: None), calls


def run(text, replies):
    service, calls = make(replies)
    return pipeline.run_check(CheckRequest(text=text, use_ai=True), service=service), calls


def test_three_agents_use_own_prompts():
    r, calls = run(STAIRS, {})
    for name in ("normativ", "constructor", "smetchik"):
        assert len(calls[name]) == 1
    assert "«Норматив»" in calls["normativ"][0] and "«Конструктор»" in calls["constructor"][0] and "«Сметчик»" in calls["smetchik"][0]


def test_each_agent_gets_only_its_own_base():
    seen = {}

    def post(url, headers, body, timeout):
        system = body["systemInstruction"]["parts"][0]["text"]
        user = body["contents"][0]["parts"][0]["text"]
        if "ИИ-агент" in system:
            seen[system.split("«")[1].split("»")[0]] = user
        text = '{"findings": []}'
        return {"candidates": [{"content": {"parts": [{"text": text}]}}]}

    pipeline.run_check(CheckRequest(text=STAIRS + " Бетон B25.", use_ai=True), service=LLMService(env=ENV, http_post=post, sleep=lambda s: None))
    assert "СП РК" in seen["Норматив"] and "РБУ" not in seen["Норматив"]
    assert "модуль упругости" in seen["Конструктор"] and "РБУ" not in seen["Конструктор"] and "СП РК 3.02" not in seen["Конструктор"]
    assert "РБУ" in seen["Сметчик"] and "СП РК 3.02" not in seen["Сметчик"]


def test_normativ_ai_cites_only_ids_from_its_base():
    entry = ai_agents.get_kb().norms[0]
    ok = finding("no", source_id=entry["id"])
    r, _ = run("Лестничный марш шириной 0,9 м, " + entry["title"], {"normativ": [ok, finding("no", source_id="ВЫДУМАННЫЙ-ID")]})
    ai = next(e for e in r.experts if e.expert == AI_NORMATIV)
    assert ai.status == Status.REVISE
    assert all(not ev.source_id or ev.source_id == entry["id"] for ev in ai.evidence)
    assert not any(ev.source_id == "ВЫДУМАННЫЙ-ID" for ev in ai.evidence)


def test_sanitize_drops_urls_and_unknown_source_ids():
    f = ai_agents.sanitize({"findings": [finding("no", source="https://x.kz/norm", source_id="zzz")]}, {"a"})[0]
    assert f["source"] is None and f["source_id"] is None
    assert ai_agents.sanitize({"findings": "junk"}, set()) == []
    assert ai_agents.sanitize({"findings": [{"requirement": "x", "complies": "maybe"}]}, set())[0]["complies"] == "unknown"


def test_constructor_ai_finding_gives_revise():
    r, _ = run(COLUMN, {"constructor": [finding("no", topic="несущая способность")]})
    assert next(e for e in r.experts if e.expert == AI_CONSTRUCTOR).status == Status.REVISE
    assert r.arbiter.verdict == Verdict.REVISE


def test_smetchik_ai_cost_problem_is_note_only():
    r, _ = run(COLUMN, {"smetchik": [finding("no", topic="стоимость")], "constructor": [finding("yes")], "normativ": [finding("yes")]})
    assert next(e for e in r.experts if e.expert == AI_SMETCHIK).status == Status.ACCEPT
    assert r.arbiter.verdict == Verdict.ACCEPT_WITH_NOTES


def test_agent_is_skipped_with_note_when_gemini_is_down():
    r, _ = run(COLUMN, {"constructor": LLMError("HTTP 429", quota=True)})
    assert AI_CONSTRUCTOR not in {e.expert for e in r.experts}
    assert any("Конструктор-ИИ" in n and "HTTP 429" in n for n in r.ai.notes)


def test_agents_work_only_with_gemini_even_if_other_keys_exist():
    svc = LLMService(env={**ENV, "GROQ_API_KEY": "q", "MISTRAL_API_KEY": "m"})
    for role in ("normativ", "constructor", "smetchik"):
        assert [r.provider for r in svc.chain(role)] == ["gemini"]


def test_bad_json_is_retried_once():
    answers = ["Вот мой ответ без JSON", json.dumps({"findings": [finding("yes")]})]
    n = {"c": 0}

    def post(url, headers, body, timeout):
        system = body["systemInstruction"]["parts"][0]["text"]
        if "ИИ-агент «Сметчик»" in system:
            text = answers[min(n["c"], 1)]
            n["c"] += 1
        else:
            text = "{}"
        return {"candidates": [{"content": {"parts": [{"text": text}]}}]}

    svc = LLMService(env=ENV, http_post=post, sleep=lambda s: None)
    r = pipeline.run_check(CheckRequest(text=COLUMN, use_ai=True), service=svc)
    assert AI_SMETCHIK in {e.expert for e in r.experts}


def test_confirmations_do_not_downgrade_plain_accept():
    r, _ = run(STAIRS, {"normativ": [finding("yes")]})
    assert r.arbiter.verdict == Verdict.ACCEPT


def test_ai_gap_is_covered_by_matching_agent():
    r, _ = run(COLUMN, {"normativ": [finding("yes")], "constructor": [finding("yes")], "smetchik": [finding("yes")]})
    assert r.arbiter.verdict in (Verdict.ACCEPT_WITH_NOTES, Verdict.ACCEPT)
    assert int(r.arbiter.agreement.split(" из ")[1].split(":")[0]) <= 3  # согласие считается по трём экспертам, не по шести


def test_base_reject_is_not_overridden_by_ai_accept():
    results = [
        ExpertResult(expert=NORMATIV, status=Status.REJECT, summary="грубо"),
        ExpertResult(expert=CONSTRUCTOR, status=Status.ACCEPT, summary="ок"),
        ExpertResult(expert=AI_NORMATIV, status=Status.ACCEPT, summary="ок по ИИ"),
    ]
    assert decide(results).verdict == Verdict.REJECT


def test_json_mode_is_requested_from_gemini():
    bodies = []

    def post(url, headers, body, timeout):
        bodies.append(body)
        return {"candidates": [{"content": {"parts": [{"text": "{}"}]}}]}

    svc = LLMService(env=ENV, http_post=post, sleep=lambda s: None)
    svc.complete("normativ", "s", "p", json_mode=True)
    svc.complete("explain", "s", "p")
    assert bodies[0]["generationConfig"]["responseMimeType"] == "application/json"
    assert "responseMimeType" not in bodies[1]["generationConfig"]  # пояснение остаётся обычным текстом
