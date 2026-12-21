"""Contract tests: response bodies must match the competition API exactly (no database needed)."""

import httpx
import pytest

from app.main import create_app

pytestmark = pytest.mark.anyio


@pytest.fixture
async def bare_client():
    transport = httpx.ASGITransport(app=create_app())
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


async def test_health_exact_body(bare_client):
    r = await bare_client.get("/api/health")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("application/json")
    # Byte-level check: no extra keys or whitespace variations that strict graders might reject
    assert r.content == b'{"status":"ok"}'


async def test_health_rejects_wrong_method(bare_client):
    assert (await bare_client.post("/api/health")).status_code == 405


async def test_unknown_api_route_is_json_404(bare_client):
    r = await bare_client.get("/api/does-not-exist")
    assert r.status_code == 404
    assert r.json() == {"detail": "Not Found"}
