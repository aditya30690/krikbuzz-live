"""Event bus between API instances.

- LocalBus: in-process, for a single instance (development, tests).
- RedisBus: Redis Pub/Sub, so a ball bowled on one instance reaches fans on every instance.

Redis Pub/Sub is at-most-once: a subscriber that is reconnecting misses messages. That is
acceptable because Postgres is the source of truth: on every (re)subscribe the hub catches up
from the database, and its gap detection refills any missing seq.

Every message is HMAC-signed with a key derived from JWT_SECRET, so even if the Redis
credentials leaked, nobody could inject fake balls or chat into the live feed.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import logging
from collections.abc import Awaitable, Callable

log = logging.getLogger("krikbuzz.bus")

Handler = Callable[[str], Awaitable[None]]
CHANNEL = "krikbuzz:events"


class _Signer:
    def __init__(self, secret: str) -> None:
        self._key = hmac.new(secret.encode(), b"krikbuzz-bus-v1", hashlib.sha256).digest()

    def sign(self, body: str) -> str:
        mac = hmac.new(self._key, body.encode(), hashlib.sha256).hexdigest()[:32]
        return f"{mac}.{body}"

    def verify(self, raw: str) -> str | None:
        mac, sep, body = raw.partition(".")
        if not sep:
            return None
        good = hmac.new(self._key, body.encode(), hashlib.sha256).hexdigest()[:32]
        return body if hmac.compare_digest(mac, good) else None


class LocalBus:
    def __init__(self) -> None:
        self._handler: Handler | None = None

    async def publish(self, body: str) -> None:
        if self._handler:
            await self._handler(body)

    async def run(self, handler: Handler, on_subscribed: Callable[[], Awaitable[None]]) -> None:
        self._handler = handler
        await on_subscribed()

    async def close(self) -> None:
        self._handler = None


class RedisBus:
    def __init__(self, url: str, secret: str, channel: str = CHANNEL) -> None:
        import redis.asyncio as aioredis

        self.channel = channel
        self._signer = _Signer(secret)
        self.redis = aioredis.from_url(
            url,
            decode_responses=True,
            health_check_interval=15,
            socket_keepalive=True,
            socket_connect_timeout=5,
            retry_on_timeout=True,
        )

    async def publish(self, body: str) -> None:
        await self.redis.publish(self.channel, self._signer.sign(body))

    async def run(self, handler: Handler, on_subscribed: Callable[[], Awaitable[None]]) -> None:
        """Subscribe forever, reconnecting with backoff; catch up after each (re)subscribe."""
        backoff = 0.5
        while True:
            pubsub = self.redis.pubsub(ignore_subscribe_messages=True)
            try:
                await pubsub.subscribe(self.channel)
                await on_subscribed()
                backoff = 0.5
                async for msg in pubsub.listen():
                    if msg.get("type") != "message":
                        continue
                    body = self._signer.verify(msg["data"])
                    if body is None:
                        log.warning("dropped bus message with a bad signature")
                        continue
                    await handler(body)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                log.warning("redis subscription lost (%s); retrying in %.1fs", exc, backoff)
                await asyncio.sleep(backoff)
                backoff = min(backoff * 2, 10)
            finally:
                try:
                    await pubsub.aclose()
                except Exception:  # noqa: S110 - best-effort cleanup of a broken connection
                    pass

    async def close(self) -> None:
        await self.redis.aclose()
