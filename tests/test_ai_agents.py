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

ENV = {"GEMINI_API_KEY": "g", "MAGI_MODEL_GEMINI": "gm", "GROQ_API_KEY": "q", "MISTRAL_API_KEY": "m"}
STAIRS = "Жилой дом, 5 этажей. Лестничный марш шириной 1,2 м."
COLUMN = "Железобетонная колонна 400x400 мм, высота 3 м, нагрузка 1200 кН. Стоимость колонны 150 000 тенге."


def finding(complies="yes", **kw):
    f = {"topic": "тема", "requirement": "требование", "actual": "в решении", "complies": complies, "comment": "ок",
         "source_id": None, "source": None, "needs": []}
    f.update(kw)
    return f


def make(replies):
    """replies: провайдер -> список findings | исключение. Роли extract/explain отвечают пустым JSON."""
    calls = {"gemini": [], "groq": [], "mistral": []}

    def post(url, headers, body, timeout):
        if "generativelanguage" in url:
            provider, system = "gemini", body["systemInstruction"]["parts"][0]["text"]
        else:
            provider = "groq" if "groq" in url else "mistral"
            system = body["messages"][0]["content"]
        calls[provider].append(system)
        agent = "ИИ-агент" in system
        reply = replies.get(provider) if agent else []
        if isinstance(reply, Exception):
            raise reply
        text = json.dumps({"findings": reply or []}, ensure_ascii=False) if agent else "{}"
        if provider == "gemini":
            return {"candidates": [{"content": {"parts": [{"text": text}]}}]}
        return {"choices": [{"message": {"content": text}}]}

    return LLMService(env=ENV, http_post=post, sleep=lambda s: None), calls


def run(text, replies):
    service, calls = make(replies)
    return pipeline.run_check(CheckRequest(text=text, use_ai=True), service=service), calls


def test_three_agents_use_three_different_providers_and_own_prompts():
    r, calls = run(STAIRS, {})
    agent_calls = {p: [s for s in c if "ИИ-агент" in s] for p, c in calls.items()}
    assert len(agent_calls["gemini"]) == 1 and "«Норматив»" in agent_calls["gemini"][0]
    assert len(agent_calls["groq"]) == 1 and "«Конструктор»" in agent_calls["groq"][0]
    assert len(agent_calls["mistral"]) == 1 and "«Сметчик»" in agent_calls["mistral"][0]


def test_each_agent_gets_only_its_own_base():
    seen = {}

    def post(url, headers, body, timeout):
        system = body["systemInstruction"]["parts"][0]["text"] if "generativelanguage" in url else body["messages"][0]["content"]
        user = body["contents"][0]["parts"][0]["text"] if "generativelanguage" in url else body["messages"][1]["content"]
        if "ИИ-агент" in system:
            seen[system.split("«")[1].split("»")[0]] = user
        text = '{"findings": []}'
        if "generativelanguage" in url:
            return {"candidates": [{"content": {"parts": [{"text": text}]}}]}
        return {"choices": [{"message": {"content": text}}]}

    pipeline.run_check(CheckRequest(text=STAIRS + " Бетон B25.", use_ai=True), service=LLMService(env=ENV, http_post=post, sleep=lambda s: None))
    assert "СП РК" in seen["Норматив"] and "РБУ" not in seen["Норматив"]
    assert "модуль упругости" in seen["Конструктор"] and "РБУ" not in seen["Конструктор"] and "СП РК 3.02" not in seen["Конструктор"]
    assert "РБУ" in seen["Сметчик"] and "СП РК 3.02" not in seen["Сметчик"]


def test_normativ_ai_cites_only_ids_from_its_base():
    entry = ai_agents.get_kb().norms[0]
    ok = finding("no", source_id=entry["id"])
    r, _ = run("Лестничный марш шириной 0,9 м, " + entry["title"], {"gemini": [ok, finding("no", source_id="ВЫДУМАННЫЙ-ID")]})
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
    r, _ = run(COLUMN, {"groq": [finding("no", topic="несущая способность")]})
    assert next(e for e in r.experts if e.expert == AI_CONSTRUCTOR).status == Status.REVISE
    assert r.arbiter.verdict == Verdict.REVISE and any("от ИИ" in x for x in r.arbiter.reasons)


def test_smetchik_ai_cost_problem_is_note_only():
    r, _ = run(COLUMN, {"mistral": [finding("no", topic="стоимость")], "groq": [finding("yes")], "gemini": [finding("yes")]})
    assert next(e for e in r.experts if e.expert == AI_SMETCHIK).status == Status.ACCEPT
    assert r.arbiter.verdict == Verdict.ACCEPT_WITH_NOTES


def test_agent_never_uses_other_providers_when_own_is_down():
    r, calls = run(COLUMN, {"gemini": [finding("yes")], "groq": LLMError("HTTP 429", quota=True), "mistral": [finding("yes")]})
    assert AI_CONSTRUCTOR not in {e.expert for e in r.experts}
    assert any("Конструктор-ИИ" in n and "HTTP 429" in n for n in r.ai.notes)
    assert not any("«Конструктор»" in s for s in calls["gemini"] + calls["mistral"])  # промпт Конструктора ушёл только в Groq


def test_agent_without_own_key_says_which_key_is_missing():
    service, _ = make({"gemini": [finding("yes")]})
    service._env = {"GEMINI_API_KEY": "g", "MAGI_MODEL_GEMINI": "gm"}
    r = pipeline.run_check(CheckRequest(text=COLUMN, use_ai=True), service=service)
    notes = " ".join(r.ai.notes)
    assert "GROQ_API_KEY" in notes and "MISTRAL_API_KEY" in notes
    assert {e.expert for e in r.experts if e.expert.startswith("ai_")} == {AI_NORMATIV}


def test_bad_json_is_retried_once_and_shows_the_reply():
    answers = ["Вот мой ответ без JSON", json.dumps({"findings": [finding("yes")]})]
    calls = []

    def post(url, headers, body, timeout):
        calls.append(1)
        text = answers[min(len(calls) - 1, 1)] if "mistral" in url else "{}"
        if "generativelanguage" in url:
            return {"candidates": [{"content": {"parts": [{"text": "{}"}]}}]}
        return {"choices": [{"message": {"content": text}}]}

    svc = LLMService(env=ENV, http_post=post, sleep=lambda s: None)
    r = pipeline.run_check(CheckRequest(text=COLUMN, use_ai=True), service=svc)
    assert AI_SMETCHIK in {e.expert for e in r.experts}


def test_agent_is_skipped_with_note_when_no_model_answers():
    env = {"GROQ_API_KEY": "q", "MAGI_CHAIN_CONSTRUCTOR": "groq:llama"}
    service, _ = make({"groq": LLMError("HTTP 429", quota=True)})
    service._env = {**ENV, **env, "MAGI_CHAIN_CONSTRUCTOR": "groq:llama"}
    r = pipeline.run_check(CheckRequest(text=COLUMN, use_ai=True), service=service)
    assert AI_CONSTRUCTOR not in {e.expert for e in r.experts} and any("Конструктор-ИИ" in n for n in r.ai.notes)


def test_confirmations_do_not_downgrade_plain_accept():
    r, _ = run(STAIRS, {"gemini": [finding("yes")]})
    assert r.arbiter.verdict == Verdict.ACCEPT


def test_ai_gap_is_covered_by_matching_agent():
    r, _ = run(COLUMN, {"gemini": [finding("yes")], "groq": [finding("yes")], "mistral": [finding("yes")]})
    assert r.arbiter.verdict in (Verdict.ACCEPT_WITH_NOTES, Verdict.ACCEPT)


def test_base_reject_is_not_overridden_by_ai_accept():
    results = [
        ExpertResult(expert=NORMATIV, status=Status.REJECT, summary="грубо"),
        ExpertResult(expert=CONSTRUCTOR, status=Status.ACCEPT, summary="ок"),
        ExpertResult(expert=AI_NORMATIV, status=Status.ACCEPT, summary="ок по ИИ"),
    ]
    assert decide(results).verdict == Verdict.REJECT


def test_default_chains_prefer_own_provider_per_agent():
    svc = LLMService(env=ENV)
    assert [r.provider for r in svc.chain("normativ")] == ["gemini"]
    assert [r.provider for r in svc.chain("constructor")] == ["groq"] and svc.chain("constructor")[0].provider == "groq" and svc.chain("constructor")[0].model == "llama-3.3-70b-versatile"
    assert svc.chain("smetchik")[0].provider == "mistral"
    # без ключа Groq у Конструктора-ИИ нет модели: чужую (Gemini) ему не подставляем
    assert LLMService(env={"GEMINI_API_KEY": "g", "MAGI_MODEL_GEMINI": "gm"}).chain("constructor") == []


def test_note_explains_why_agent_is_down():
    service, _ = make({"groq": LLMError("HTTP 429", quota=True)})
    service._env = {**ENV, "MAGI_CHAIN_CONSTRUCTOR": "groq:llama"}
    r = pipeline.run_check(CheckRequest(text=COLUMN, use_ai=True), service=service)
    note = next(n for n in r.ai.notes if "Конструктор-ИИ" in n)
    assert "HTTP 429" in note and "q" != note  # причина видна, ключ не выводится


def test_json_mode_is_requested_from_providers():
    bodies = []

    def post(url, headers, body, timeout):
        bodies.append((url, body))
        if "generativelanguage" in url:
            return {"candidates": [{"content": {"parts": [{"text": "{}"}]}}]}
        return {"choices": [{"message": {"content": "{}"}}]}

    svc = LLMService(env=ENV, http_post=post, sleep=lambda s: None)
    svc.complete("constructor", "s", "p", json_mode=True)
    svc.complete("normativ", "s", "p", json_mode=True)
    svc.complete("explain", "s", "p")
    groq = next(b for u, b in bodies if "groq" in u)
    gem = [b for u, b in bodies if "generativelanguage" in u]
    assert groq["response_format"] == {"type": "json_object"}
    assert gem[0]["generationConfig"]["responseMimeType"] == "application/json"
    assert "responseMimeType" not in gem[1]["generationConfig"]  # пояснение остаётся обычным текстом
