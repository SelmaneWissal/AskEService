import logging
import uuid

from fastapi.testclient import TestClient

from backend.core.telemetry import JSONLogFormatter
from backend.main import app

client = TestClient(app)


def test_metrics_endpoint_returns_prometheus_metrics() -> None:
    response = client.get("/metrics")
    assert response.status_code == 200
    assert "text/plain" in response.headers["content-type"]
    text = response.text
    assert "askeservice_rag_requests_total" in text
    assert "askeservice_rag_search_duration_seconds" in text
    assert "askeservice_rag_llm_duration_seconds" in text
    assert "askeservice_user_feedback_total" in text


def test_request_id_middleware_propagation() -> None:
    custom_id = "test-corr-uuid-12345"
    response = client.get("/api/v1/health", headers={"X-Request-ID": custom_id})
    assert response.status_code == 200
    assert response.headers.get("X-Request-ID") == custom_id


def test_request_id_header_matches_response_body() -> None:
    for custom_id in (None, "test-corr-ask-12345"):
        headers = {"X-Request-ID": custom_id} if custom_id else {}
        response = client.post("/api/v1/ask", json={"question": "Bonjour"}, headers=headers)
        assert response.status_code == 200
        header_id = response.headers.get("X-Request-ID")
        body_id = response.json().get("request_id")
        assert header_id and body_id and header_id == body_id
        if custom_id:
            assert header_id == custom_id


def test_feedback_submission_and_retrieval() -> None:
    # 1. Soumission d'un avis positif
    payload = {
        "request_id": "req-obs-test-01",
        "rating": "thumbs_up",
        "comment": "Excellente réponse",
        "question": "Où trouver l'emploi du temps ?",
        "answer": "Sur e-Services rubrique avis.",
    }
    post_res = client.post("/api/v1/feedback", json=payload)
    assert post_res.status_code == 200
    data = post_res.json()
    assert data["status"] == "saved"
    assert data["request_id"] == "req-obs-test-01"

    # 2. Validation rejet d'un rating invalide
    invalid_res = client.post(
        "/api/v1/feedback", json={"request_id": "r1", "rating": "invalid_vote"}
    )
    assert invalid_res.status_code == 422

    # 3. Récupération des feedbacks
    get_res = client.get("/api/v1/feedback?limit=10")
    assert get_res.status_code == 200
    feedbacks = get_res.json()
    assert isinstance(feedbacks, list)
    assert any(f["request_id"] == "req-obs-test-01" for f in feedbacks)


def test_feedback_comment_update_does_not_create_duplicate() -> None:
    req_id = f"req-comment-{uuid.uuid4()}"
    post_res = client.post("/api/v1/feedback", json={"request_id": req_id, "rating": "thumbs_down"})
    assert post_res.status_code == 200

    patch_res = client.patch(
        "/api/v1/feedback", json={"request_id": req_id, "comment": "Date erronée"}
    )
    assert patch_res.status_code == 200
    assert patch_res.json()["status"] == "updated"

    feedbacks = client.get("/api/v1/feedback?limit=50").json()
    matches = [f for f in feedbacks if f["request_id"] == req_id]
    assert len(matches) == 1
    assert matches[0]["comment"] == "Date erronée"


def test_history_length_is_limited() -> None:
    payload = {
        "question": "Bonjour",
        "history": [{"role": "user", "content": "Question"}] * 21,
    }
    response = client.post("/api/v1/ask", json=payload)
    assert response.status_code == 422


def test_json_log_formatter() -> None:
    formatter = JSONLogFormatter()
    record = logging.LogRecord(
        name="test_logger",
        level=logging.INFO,
        pathname="test.py",
        lineno=10,
        msg="Message de test télémétrie",
        args=(),
        exc_info=None,
    )
    formatted = formatter.format(record)
    assert "Message de test télémétrie" in formatted
    assert '"level": "INFO"' in formatted
