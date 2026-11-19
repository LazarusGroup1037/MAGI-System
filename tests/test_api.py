"""Дымовой тест живого сервера: поднимаем uvicorn в потоке и ходим по HTTP."""

import json
import threading
import time
import urllib.error
import urllib.request

import pytest
import uvicorn

from backend.app.main import app

PORT = 8765
BASE = f"http://127.0.0.1:{PORT}"


@pytest.fixture(scope="module", autouse=True)
def server():
    srv = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=PORT, log_level="warning"))
    t = threading.Thread(target=srv.run, daemon=True)
    t.start()
    for _ in range(50):
        if srv.started:
            break
        time.sleep(0.1)
    yield
    srv.should_exit = True
    t.join(timeout=5)


def call(path, body=None):
    req = urllib.request.Request(BASE + path, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"content-type": "application/json"})
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, dict(r.headers), r.read()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), e.read()


def test_health_and_index_and_static():
    assert json.loads(call("/api/health")[2]) == {"status": "ok"}
    status, headers, body = call("/")
    assert status == 200 and b"MAGI System" in body
    assert "default-src 'self'" in headers.get("content-security-policy", "")
    assert call("/static/js/app.js")[0] == 200
    assert call("/some/page")[0] == 200  # запасной путь для SPA


def test_check_endpoint_returns_verdict_and_disclaimer():
    status, _, raw = call("/api/check", {"text": "Плита перекрытия толщиной 80 мм, пролёт 6 м, бетон B25, нагрузка 3 кН/м2.", "use_ai": False})
    data = json.loads(raw)
    assert status == 200 and data["arbiter"]["verdict"] == "reject" and data["disclaimer"]


def test_validation_errors_are_friendly_json():
    status, _, raw = call("/api/check", {})
    assert status == 422 and "error" in json.loads(raw)
    status, _, raw = call("/api/check", {"params": {"floors": -3}})
    assert status == 422 and "error" in json.loads(raw)


def test_unknown_api_is_json_404():
    status, _, raw = call("/api/nope")
    assert status == 404 and "error" in json.loads(raw)


def test_kb_ask_eval_endpoints():
    assert json.loads(call("/api/kb/stats")[2])["problems"] == []
    assert json.loads(call("/api/ask", {"question": "ширина лестничного марша", "use_ai": False})[2])["sources"]
    assert json.loads(call("/api/eval")[2])["dangerous_misses"] == []
