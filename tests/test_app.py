from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_health() -> None:
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_slashes_do_not_redirect() -> None:
    # Full URL: httpx would read a bare "//health" as a host name.
    for path in ("/health/", "http://testserver//health"):
        assert client.get(path, follow_redirects=False).json() == {"status": "ok"}
    response = client.post("/decide/", content=b"{", follow_redirects=False)
    assert (response.status_code, response.json()) == (400, {"error": "MALFORMED_JSON"})


def test_errors_are_json() -> None:
    missing = client.get("/nope")
    assert (missing.status_code, missing.json()) == (404, {"error": "NOT_FOUND"})
    wrong_method = client.get("/decide")
    assert (wrong_method.status_code, wrong_method.json()) == (405, {"error": "METHOD_NOT_ALLOWED"})
