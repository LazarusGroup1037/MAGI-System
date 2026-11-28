from backend.app.knowledge import get_kb
from backend.app.llm import LLMError, LLMService
from backend.app.rag import ask


def svc(reply):
    def post(url, headers, body, timeout):
        if isinstance(reply, Exception):
            raise reply
        return {"content": [{"type": "text", "text": reply}]}

    return LLMService(env={"ANTHROPIC_API_KEY": "k"}, http_post=post, sleep=lambda s: None)


OFFLINE = LLMService(env={})


def test_no_hits_says_not_found_and_invents_nothing():
    r = ask(OFFLINE, get_kb(), "суши с лососем")
    assert r["mode"] == "none" and r["sources"] == []


def test_extractive_without_ai_cites_real_clause():
    r = ask(OFFLINE, get_kb(), "какая ширина лестничного марша?")
    assert r["mode"] == "extractive" and "п. 4.4.3.6" in r["answer"]
    assert r["sources"][0]["id"] == "SPRK3.02-101-4.4.3.6-t6" and r["sources"][0]["demo"] is False and r["sources"][0]["verified"] is False
    assert any("нет ключей" in n for n in r["notes"])


def test_ai_answer_with_valid_citation_is_kept():
    r = ask(svc("Не менее 1,05 м [SPRK3.02-101-4.4.3.6-t6]."), get_kb(), "ширина лестничного марша")
    assert r["mode"] == "ai" and r["model"].startswith("anthropic:")


def test_ai_answer_citing_unknown_clause_is_rejected():
    r = ask(svc("Не менее 2 м [SP-999]."), get_kb(), "ширина лестничного марша")
    assert r["mode"] == "extractive" and any("проверкой ссылок" in n for n in r["notes"])


def test_ai_answer_without_citation_is_rejected():
    r = ask(svc("Наверное, около метра."), get_kb(), "ширина лестничного марша")
    assert r["mode"] == "extractive"


def test_ai_says_no_answer():
    r = ask(svc("НЕТ ОТВЕТА"), get_kb(), "ширина лестничного марша")
    assert r["mode"] == "none"


def test_ai_outage_falls_back_to_extractive():
    r = ask(svc(LLMError("HTTP 500", True)), get_kb(), "ширина лестничного марша")
    assert r["mode"] == "extractive" and any("недоступен" in n for n in r["notes"])
