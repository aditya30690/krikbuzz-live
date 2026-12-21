"""Contract tests: response bodies must match the competition API exactly."""

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_health_exact_body():
    r = client.get("/api/health")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("application/json")
    assert r.json() == {"status": "ok"}
    # Byte-level check: no extra keys or whitespace variations that strict graders might reject
    assert r.content == b'{"status":"ok"}'


def test_health_rejects_wrong_method():
    assert client.post("/api/health").status_code == 405


def test_unknown_api_route_is_json_404():
    r = client.get("/api/does-not-exist")
    assert r.status_code == 404
    assert r.json() == {"detail": "Not Found"}
