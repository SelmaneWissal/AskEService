from fastapi.testclient import TestClient

from backend.main import app

client = TestClient(app)


def test_root_returns_service_info() -> None:
    response = client.get("/")

    assert response.status_code == 200
    assert response.json()["service"] == "AskEService"
    assert response.json()["health"] == "/api/v1/health"


def test_health_returns_status() -> None:
    response = client.get("/api/v1/health")

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ok"
    assert "gemini_configured" in payload
    assert "chroma_index_exists" in payload
