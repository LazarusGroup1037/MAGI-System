import pytest

from backend.app import llm
from backend.app.llm import LLMError, LLMService, LLMUnavailable, numbers_grounded, parse_chain, parse_json_object

KEYS = {"ANTHROPIC_API_KEY": "k1", "OPENAI_API_KEY": "k2", "MAGI_MODEL_OPENAI": "gpt-test"}


class Fake:
    """Подменяет сеть: по хосту возвращает ответ или бросает ошибку."""

    def __init__(self, **by_host):
        self.by_host = by_host
        self.calls = []

    def __call__(self, url, headers, body, timeout):
        self.calls.append(url)
        for host, reply in self.by_host.items():
            if host in url:
                if isinstance(reply, Exception):
                    raise reply
                return reply
        raise AssertionError(url)


ANTHROPIC_OK = {"content": [{"type": "text", "text": "ответ A"}]}
OPENAI_OK = {"choices": [{"message": {"content": "ответ O"}}]}
GEMINI_OK = {"candidates": [{"content": {"parts": [{"text": "ответ G"}]}}]}


def service(env, fake, now=None):
    clock = (lambda: now[0]) if now else (lambda: 0.0)
    return LLMService(env=env, http_post=fake, clock=clock, sleep=lambda s: None)


def test_no_keys_means_unavailable_and_no_network():
    fake = Fake()
    svc = service({}, fake)
    assert not svc.available("extract")
    with pytest.raises(LLMUnavailable):
        svc.complete("extract", "s", "p")
    assert fake.calls == []


def test_each_provider_request_and_response_shape():
    for env, ok, host in [
        ({"ANTHROPIC_API_KEY": "k"}, ANTHROPIC_OK, "anthropic"),
        ({"OPENAI_API_KEY": "k", "MAGI_MODEL_OPENAI": "m1"}, OPENAI_OK, "openai"),
        ({"GEMINI_API_KEY": "k", "MAGI_MODEL_GEMINI": "gemini-x"}, GEMINI_OK, "googleapis"),
    ]:
        fake = Fake(**{host: ok})
        assert service(env, fake).complete("ask", "s", "p").text.startswith("ответ")
        assert host in fake.calls[0]


def test_falls_back_to_next_provider_when_first_fails():
    fake = Fake(anthropic=LLMError("HTTP 500", retryable=True), openai=OPENAI_OK)
    res = service(KEYS, fake).complete("ask", "s", "p")
    assert res.text == "ответ O" and res.model.provider == "openai"
    assert any("anthropic" in a for a in res.attempts)


def test_non_retryable_error_is_not_repeated():
    fake = Fake(anthropic=LLMError("HTTP 401"), openai=OPENAI_OK)
    service(KEYS, fake).complete("ask", "s", "p")
    assert sum("anthropic" in c for c in fake.calls) == 1


def test_all_fail_raises_unavailable_with_reasons():
    fake = Fake(anthropic=LLMError("HTTP 500", True), openai=LLMError("HTTP 500", True))
    with pytest.raises(LLMUnavailable) as exc:
        service(KEYS, fake).complete("ask", "s", "p")
    assert "anthropic" in str(exc.value) and "openai" in str(exc.value)


def test_circuit_breaker_opens_then_closes_after_window():
    now = [0.0]
    fake = Fake(anthropic=LLMError("HTTP 500", True))
    svc = service({"ANTHROPIC_API_KEY": "k"}, fake, now)
    for _ in range(2):  # 2 вызова по 2 попытки: порог в 3 ошибки пройден
        with pytest.raises(LLMUnavailable):
            svc.complete("ask", "s", "p")
    before = len(fake.calls)
    with pytest.raises(LLMUnavailable) as exc:
        svc.complete("ask", "s", "p")
    assert len(fake.calls) == before and "временно отключён" in str(exc.value)
    now[0] = 120.0
    fake.by_host["anthropic"] = ANTHROPIC_OK
    assert svc.complete("ask", "s", "p").text == "ответ A"


def test_daily_cap_stops_calls():
    fake = Fake(anthropic=ANTHROPIC_OK)
    svc = service({"ANTHROPIC_API_KEY": "k", "MAGI_LLM_DAILY_CAP": "2"}, fake)
    svc.complete("ask", "s", "p")
    svc.complete("ask", "s", "p")
    with pytest.raises(LLMUnavailable):
        svc.complete("ask", "s", "p")
    assert len(fake.calls) == 2


def test_malformed_and_empty_responses_become_errors():
    for bad in ({"oops": 1}, {"content": []}):
        svc = service({"ANTHROPIC_API_KEY": "k"}, Fake(anthropic=bad))
        with pytest.raises(LLMUnavailable):
            svc.complete("ask", "s", "p")


def test_bad_model_name_is_rejected_before_any_request():
    fake = Fake()
    svc = service({"OPENAI_API_KEY": "k", "MAGI_MODEL_OPENAI": "x/../../evil?"}, fake)
    with pytest.raises(LLMUnavailable):
        svc.complete("ask", "s", "p")
    assert fake.calls == []


def test_chain_env_override_and_parse():
    assert [str(r) for r in parse_chain("openai:a, gemini:b, junk:c, anthropic:")] == ["openai:a", "gemini:b"]
    svc = service({"MAGI_CHAIN_ASK": "openai:m", "OPENAI_API_KEY": "k"}, Fake())
    assert [str(r) for r in svc.chain("ask")] == ["openai:m"]


def test_status_never_leaks_keys():
    text = str(service(KEYS, Fake()).status())
    assert "k1" not in text and "k2" not in text


def test_parse_json_object_tolerates_wrapping_and_rejects_garbage():
    assert parse_json_object('вот:\n```json\n{"floors": 5}\n```') == {"floors": 5}
    for bad in ("нет json", "[1,2]", "{сломано}"):
        with pytest.raises(ValueError):
            parse_json_object(bad)


def test_numbers_grounded():
    src = '{"deflection_mm": 46.875, "limit": 30, "budget": "5 000 000"}'
    assert numbers_grounded("Прогиб 46,9 мм при пределе 30 мм.", src)
    assert numbers_grounded("Бюджет 5 000 000 тенге, плит 2.", src)
    assert not numbers_grounded("Прогиб 12 мм.", src)
    assert not numbers_grounded("Прогиб 46,9 мм, запас 77 %.", src)


def test_explain_rejects_invented_numbers_and_strips_markdown():
    facts = {"deflection_mm": 46.875}
    ok = Fake(anthropic={"content": [{"type": "text", "text": "**Прогиб** 46,9 мм."}]})
    text, _ = llm.explain(service({"ANTHROPIC_API_KEY": "k", "MAGI_AI_EXPLAIN": "1"}, ok), facts)
    assert text == "Прогиб 46,9 мм."
    bad = Fake(anthropic={"content": [{"type": "text", "text": "Прогиб 99 мм."}]})
    with pytest.raises(ValueError):
        llm.explain(service({"ANTHROPIC_API_KEY": "k", "MAGI_AI_EXPLAIN": "1"}, bad), facts)


def test_same_provider_chain_falls_back_to_next_model():
    # у каждой модели свой лимит: сбои первой не должны отключать вторую того же провайдера
    env = {"GEMINI_API_KEY": "k", "MAGI_CHAIN_ASK": "gemini:best,gemini:backup"}
    fake = Fake(**{"models/best:": LLMError("HTTP 503", True), "models/backup:": GEMINI_OK})
    svc = service(env, fake)
    for _ in range(3):  # у первой модели набирается больше порога ошибок
        res = svc.complete("ask", "s", "p")
        assert res.text == "ответ G" and res.model.model == "backup"
    assert any("models/best:" in c for c in fake.calls)


def test_quota_error_429_goes_to_next_model_without_retry():
    env = {"GEMINI_API_KEY": "k", "MAGI_CHAIN_ASK": "gemini:best,gemini:backup"}
    err = LLMError("HTTP 429", retryable=False)
    fake = Fake(**{"models/best:": err, "models/backup:": GEMINI_OK})
    res = service(env, fake).complete("ask", "s", "p")
    assert res.model.model == "backup" and sum("models/best:" in c for c in fake.calls) == 1


def _by_key(replies):
    calls = []

    def post(url, headers, body, timeout):
        key = headers["x-goog-api-key"]
        calls.append(key)
        reply = replies[key]
        if isinstance(reply, Exception):
            raise reply
        return reply

    return post, calls


def test_multiple_keys_rotate_when_quota_is_exhausted():
    post, calls = _by_key({"k1": LLMError("HTTP 429", quota=True), "k2": GEMINI_OK})
    now = [0.0]
    svc = LLMService(env={"GEMINI_API_KEYS": "k1, k2", "MAGI_MODEL_GEMINI": "m"}, http_post=post, clock=lambda: now[0], sleep=lambda s: None)
    assert svc.complete("ask", "s", "p").text == "ответ G"
    assert calls == ["k1", "k2"]
    calls.clear()
    assert svc.complete("ask", "s", "p").text == "ответ G"
    assert calls == ["k2"]  # ключ с исчерпанным лимитом 10 минут не трогаем
    now[0] = llm.QUOTA_COOLDOWN_SEC + 1
    calls.clear()
    svc.complete("ask", "s", "p")
    assert calls[0] == "k1"


def test_single_and_plural_key_variables_are_merged_without_duplicates():
    svc = LLMService(env={"GEMINI_API_KEY": "a", "GEMINI_API_KEYS": "a,b\nc"})
    assert svc.keys("gemini") == ["a", "b", "c"]


def test_keys_never_appear_in_error_text():
    post, _ = _by_key({"secret-1": LLMError("HTTP 429", quota=True), "secret-2": LLMError("HTTP 429", quota=True)})
    svc = LLMService(env={"GEMINI_API_KEYS": "secret-1,secret-2", "MAGI_MODEL_GEMINI": "m"}, http_post=post, sleep=lambda s: None)
    with pytest.raises(LLMUnavailable) as exc:
        svc.complete("ask", "s", "p")
    assert "secret" not in str(exc.value) and "ключ 2" in str(exc.value)


def test_total_time_budget_stops_slow_chain(monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(llm.time, "monotonic", lambda: now[0])
    calls = []

    def slow(url, headers, body, timeout):
        calls.append(url)
        now[0] += 10.0  # каждый вызов «висит» 10 секунд и падает
        raise LLMError("сеть или таймаут", retryable=True)

    env = {"GEMINI_API_KEYS": "a,b", "MAGI_CHAIN_ASK": "gemini:m1,gemini:m2,gemini:m3", "MAGI_LLM_BUDGET_SEC": "15"}
    svc = LLMService(env=env, http_post=slow, sleep=lambda s: None)
    with pytest.raises(LLMUnavailable) as exc:
        svc.complete("ask", "s", "p")
    assert len(calls) == 2 and "лимит времени" in str(exc.value)


def test_overloaded_model_is_skipped_at_once_and_remembered():
    now = [0.0]
    calls = []

    def post(url, headers, body, timeout):
        calls.append(url)
        if "models/best:" in url:
            raise LLMError("HTTP 503", overloaded=True)
        return GEMINI_OK

    env = {"GEMINI_API_KEY": "k", "MAGI_CHAIN_ASK": "gemini:best,gemini:backup"}
    svc = LLMService(env=env, http_post=post, clock=lambda: now[0], sleep=lambda s: None)
    assert svc.complete("ask", "s", "p").model.model == "backup"
    assert sum("models/best:" in c for c in calls) == 1  # без повтора той же модели
    calls.clear()
    svc.complete("ask", "s", "p")
    assert not any("models/best:" in c for c in calls)  # 90 секунд перегруженную модель не трогаем
    now[0] = llm.OVERLOAD_COOLDOWN_SEC + 1
    calls.clear()
    svc.complete("ask", "s", "p")
    assert any("models/best:" in c for c in calls)


def test_http_503_and_timeout_are_marked_overloaded():
    import io
    import urllib.error

    def boom(*a, **k):
        raise urllib.error.HTTPError("u", 503, "x", {}, io.BytesIO(b""))

    real = llm.urllib.request.urlopen
    llm.urllib.request.urlopen = boom
    try:
        with pytest.raises(LLMError) as exc:
            llm.default_http_post("https://x", {}, {}, 1)
    finally:
        llm.urllib.request.urlopen = real
    assert exc.value.overloaded and not exc.value.retryable


def test_cerebras_chain_works_for_smetchik_agent():
    seen = []

    def post(url, headers, body, timeout):
        seen.append(url)
        return {"choices": [{"message": {"content": "{}"}}]}

    svc = LLMService(env={"CEREBRAS_API_KEY": "k", "MAGI_CHAIN_SMETCHIK": "cerebras:llama-3.3-70b"}, http_post=post, sleep=lambda s: None)
    assert svc.available("smetchik")
    svc.complete("smetchik", "sys", "user")
    assert seen and "api.cerebras.ai" in seen[0]


def test_extract_and_explain_are_off_by_default_and_agents_use_ask_chain():
    env = {"GEMINI_API_KEY": "k", "GROQ_API_KEY": "q", "MAGI_CHAIN_ASK": "gemini:a,gemini:b,groq:x"}
    svc = LLMService(env=env)
    assert not svc.available("extract") and not svc.available("explain")
    assert [r.model for r in svc.chain("normativ")] == ["a", "b"]  # запасные модели Gemini, чужих нет
    assert LLMService(env={**env, "MAGI_AI_EXTRACT": "1"}).available("extract")
    assert [r["role"] for r in svc.status()["roles"]] == ["ask", "normativ", "constructor", "smetchik"]
