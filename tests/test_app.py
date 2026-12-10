from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)
ACK = {"decision": "ACK", "reason_codes": ["NONE"], "matched_rules": [], "actions": []}


def test_health() -> None:
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_decide_stub_returns_ack() -> None:
    response = client.post("/decide", json={"session_id": "S-1", "seq": 1, "type": "SESSION_END"})
    assert response.status_code == 200
    assert response.json() == ACK


def test_slashes_do_not_redirect() -> None:
    # Full URL: httpx would read a bare "//health" as a host name.
    for path in ("/health/", "http://testserver//health"):
        assert client.get(path, follow_redirects=False).json() == {"status": "ok"}
    assert client.post("/decide/", content=b"{}", follow_redirects=False).status_code == 200


def test_errors_are_json() -> None:
    missing = client.get("/nope")
    assert (missing.status_code, missing.json()) == (404, {"error": "NOT_FOUND"})
    wrong_method = client.get("/decide")
    assert (wrong_method.status_code, wrong_method.json()) == (405, {"error": "METHOD_NOT_ALLOWED"})
