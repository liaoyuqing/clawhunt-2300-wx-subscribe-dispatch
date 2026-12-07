"""Optional Redis lock so only one scheduler replica scans at a time.

Redis 3.0.504 (the version deployed with this project) supports SET NX EX and
EVAL, which is all this lock needs.
"""

from __future__ import annotations

import uuid
from contextlib import contextmanager
from typing import Iterator

import redis

RELEASE_SCRIPT = """
if redis.call('get', KEYS[1]) == ARGV[1] then
  return redis.call('del', KEYS[1])
end
return 0
"""


class RedisScanLock:
    def __init__(self, client: "redis.Redis", ttl_seconds: int = 900) -> None:
        self._client = client
        self._ttl = ttl_seconds

    @contextmanager
    def hold(self, key: str = "subscribe:reminder:scan") -> Iterator[bool]:
        token = uuid.uuid4().hex
        acquired = bool(self._client.set(key, token, nx=True, ex=self._ttl))
        try:
            yield acquired
        finally:
            if acquired:
                try:
                    self._client.eval(RELEASE_SCRIPT, 1, key, token)
                except redis.RedisError:  # pragma: no cover - best effort
                    pass
