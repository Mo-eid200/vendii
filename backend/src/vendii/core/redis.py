"""Redis: event streams, realtime fan-out, rate limits, short-lived caches."""

from __future__ import annotations

import time

from redis.asyncio import Redis

from vendii.config import Settings
from vendii.core.errors import RateLimited

_client: Redis | None = None

EVENTS_STREAM = "vendii:events"
REALTIME_CHANNEL = "vendii:rt:{account_id}"


def init_redis(settings: Settings) -> Redis:
    global _client
    if _client is None:
        _client = Redis.from_url(settings.redis_url, decode_responses=True, health_check_interval=30)
    return _client


def redis() -> Redis:
    if _client is None:
        raise RuntimeError("redis not initialised")
    return _client


async def close_redis() -> None:
    global _client
    if _client is not None:
        await _client.aclose()
        _client = None


# Sliding-window limiter in one round trip (sorted set per key).
_LIMIT_LUA = """
local key, now, window, limit = KEYS[1], tonumber(ARGV[1]), tonumber(ARGV[2]), tonumber(ARGV[3])
redis.call('ZREMRANGEBYSCORE', key, 0, now - window)
local count = redis.call('ZCARD', key)
if count >= limit then
  local oldest = redis.call('ZRANGE', key, 0, 0, 'WITHSCORES')
  return {0, math.ceil((tonumber(oldest[2]) + window - now) / 1000)}
end
redis.call('ZADD', key, now, ARGV[4])
redis.call('PEXPIRE', key, window)
return {1, 0}
"""


async def rate_limit(key: str, *, limit: int, window_s: int) -> None:
    now_ms = int(time.time() * 1000)
    allowed, retry_after = await redis().eval(  # type: ignore[misc,unused-ignore]
        _LIMIT_LUA, 1, f"rl:{key}", now_ms, window_s * 1000, limit, f"{now_ms}-{time.perf_counter_ns()}"
    )
    if not int(allowed):
        raise RateLimited("too many requests, slow down", details={"retry_after_s": int(retry_after)})
