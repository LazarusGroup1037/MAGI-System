import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")

from fastapi.testclient import TestClient  # noqa: E402

from backend.app.main import app  # noqa: E402

client = TestClient(app)


def test_health():
    assert client.get("/api/health").json() == {"status": "ok"}


def test_check_returns_three_experts_and_arbiter():
    response = client.post("/api/check", json={"text": "Жилой дом, 5 этажей."})
    assert response.status_code == 200
    data = response.json()
    assert len(data["experts"]) == 3
    assert data["arbiter"]["verdict"] in {
        "accept", "accept_with_notes", "revise", "reject", "need_data", "inconclusive",
    }
    assert data["disclaimer"]


def test_empty_text_is_rejected():
    assert client.post("/api/check", json={"text": ""}).status_code == 422


def test_index_page_is_served():
    response = client.get("/")
    assert response.status_code == 200
    assert "MAGI System" in response.text
