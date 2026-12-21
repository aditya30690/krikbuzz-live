"""Sliding-window rate limiter shared by all API instances (Redis), with an in-process
fallback for single-instance development. The Redis variant is one atomic Lua script per
attempt using the Redis server clock, so instances never disagree about the window."""

from __future__ import annotations

import time
import uuid
from collections import deque

_LUA = """
local t = redis.call('TIME')
local now = tonumber(t[1]) * 1000 + math.floor(tonumber(t[2]) / 1000)
local win = tonumber(ARGV[1])
local lim = tonumber(ARGV[2])
redis.call('ZREMRANGEBYSCORE', KEYS[1], 0, now - win)
if redis.call('ZCARD', KEYS[1]) >= lim then
  local oldest = redis.call('ZRANGE', KEYS[1], 0, 0, 'WITHSCORES')
  return tonumber(oldest[2]) + win - now
end
redis.call('ZADD', KEYS[1], now, ARGV[3])
redis.call('PEXPIRE', KEYS[1], win)
return -1
"""


class RateLimiter:
    def __init__(self, redis=None, prefix: str = "rl") -> None:
        self._redis = redis
        self._prefix = prefix
        self._script = redis.register_script(_LUA) if redis is not None else None
        self._local: dict[str, deque[float]] = {}

    async def hit(self, key: str, limit: int, window_s: float) -> float | None:
        """Record one attempt. Returns None if allowed, else seconds until the next slot."""
        if self._script is not None:
            wait_ms = await self._script(
                keys=[f"{self._prefix}:{key}"],
                args=[int(window_s * 1000), limit, uuid.uuid4().hex],
            )
            return None if int(wait_ms) < 0 else max(int(wait_ms), 1) / 1000
        now = time.monotonic()
        q = self._local.setdefault(key, deque())
        while q and q[0] <= now - window_s:
            q.popleft()
        if len(q) >= limit:
            return max(q[0] + window_s - now, 0.001)
        q.append(now)
        return None
