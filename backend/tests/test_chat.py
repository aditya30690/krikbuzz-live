"""Fan chat: persistence, live push, 5-per-10 s rate limit, moderation 422, login throttle."""

import asyncio
import uuid

import pytest

from app.services.moderation import local_verdict
from app.services.ratelimit import RateLimiter

pytestmark = pytest.mark.anyio
PW = "fan-password-123"


async def fan(client) -> dict:
    email = f"c_{uuid.uuid4().hex[:10]}@example.test"
    r = await client.post(
        "/api/auth/signup", json={"email": email, "password": PW, "name": "Chat Fan"}
    )
    return {"Authorization": f"Bearer {r.json()['token']}"}


async def say(client, f, text):
    return await client.post("/api/matches/demo/chat", headers=f, json={"text": text})


async def test_chat_persists_and_is_pushed_live(app, client):
    f = await fan(client)
    watcher = app.state.hub.register("demo")
    try:
        r = await say(client, f, "  What   a shot!  ")
        assert r.status_code == 201
        msg = r.json()["message"]
        assert msg["type"] == "chat" and msg["text"] == "What a shot!"
        assert msg["user"]["name"] == "Chat Fan" and "email" not in msg["user"]
        await asyncio.sleep(0.5)
        pushed = []
        while not watcher.queue.empty():
            pushed.append(watcher.queue.get_nowait()[1])
        assert any(f'"id":{msg["id"]}' in p for p in pushed)
    finally:
        app.state.hub.unregister("demo", watcher)
    hist = (await client.get("/api/matches/demo/chat", params={"limit": 100})).json()["messages"]
    assert any(m["id"] == msg["id"] for m in hist)
    ids = [m["id"] for m in hist]
    assert ids == sorted(ids)


async def test_rate_limit_five_per_ten_seconds(client):
    f = await fan(client)
    codes = [(await say(client, f, f"msg {i}")).status_code for i in range(5)]
    assert codes == [201] * 5
    r = await say(client, f, "one too many")
    assert r.status_code == 429
    assert 0 < float(r.json()["retryAfter"]) <= 10 and int(r.headers["retry-after"]) >= 1
    other = await fan(client)  # limits are per fan
    assert (await say(client, other, "hello")).status_code == 201


async def test_blocked_messages_return_422_and_count_toward_limit(client):
    f = await fan(client)
    r = await say(client, f, "you are a b1tch")
    assert r.status_code == 422 and "moderation" in r.json()["detail"]
    for i in range(4):
        await say(client, f, f"clean {i}")
    assert (await say(client, f, "clean 5")).status_code == 429


async def test_chat_validation_auth_and_404(client):
    f = await fan(client)
    assert (await say(client, f, "   ")).status_code == 422
    assert (await say(client, f, "x" * 281)).status_code == 422
    assert (await client.post("/api/matches/demo/chat", json={"text": "hi"})).status_code == 401
    r = await client.post("/api/matches/nope/chat", headers=f, json={"text": "hi"})
    assert r.status_code == 404


async def test_login_throttled_after_ten_attempts(client):
    email = f"t_{uuid.uuid4().hex[:10]}@example.test"
    await client.post("/api/auth/signup", json={"email": email, "password": PW})
    for _ in range(10):
        r = await client.post("/api/auth/login", json={"email": email, "password": "wrong-pass"})
        assert r.status_code == 401
    r = await client.post("/api/auth/login", json={"email": email, "password": PW})
    assert r.status_code == 429  # even the right password, until the window passes


# ---------------------------------------------------------------- units
@pytest.mark.parametrize(
    "text",
    [
        "you are a b1tch",
        "F U C K off",
        "fuuuuuck this",
        "m.a.d.a.r.c.h.o.d",
        "I will kill you",
        "BHENCHOD",
    ],
)
def test_moderation_blocks_abuse(text):
    assert local_verdict(text) is not None


@pytest.mark.parametrize(
    "text",
    [
        "What a shot!",
        "Scunthorpe fans watching",
        "class batting, pass the ball",
        "he will kill it in the death overs",
        "bc it rained, the match was delayed",
        "Dickson bowled a beauty",
    ],
)
def test_moderation_allows_clean_cricket_talk(text):
    assert local_verdict(text) is None


async def test_local_rate_limiter_window():
    rl = RateLimiter()
    assert all([await rl.hit("k", 2, 0.3) is None for _ in range(2)])
    wait = await rl.hit("k", 2, 0.3)
    assert wait is not None and 0 < wait <= 0.3
    await asyncio.sleep(0.35)
    assert await rl.hit("k", 2, 0.3) is None


def test_layer1_blocks_personal_insults_but_allows_banter():
    from app.services.moderation import local_verdict

    for text in [
        "you are an idiot and a moron",
        "u r such a loser",
        "you're stupid",
        "ur a total clown",
        "tu pagal hai",
        "the umpire is an absolute idiot",
    ]:
        assert local_verdict(text) == "personal insult", text
    for text in [
        "that shot was stupid",
        "useless bowling today",
        "kill the bowling",
        "you are a legend",
        "dumb luck that edge",
    ]:
        assert local_verdict(text) is None, text
