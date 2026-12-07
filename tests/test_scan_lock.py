"""Optional integration test for the Redis scan lock (real Redis required)."""

from __future__ import annotations

import os

import pytest

redis = pytest.importorskip("redis")

from app.services.scan_lock import RedisScanLock  # noqa: E402

REDIS_URL = os.environ.get("TEST_REDIS_URL")

pytestmark = pytest.mark.skipif(not REDIS_URL, reason="TEST_REDIS_URL is not set")


@pytest.fixture()
def client():
    connection = redis.Redis.from_url(REDIS_URL, decode_responses=True)
    connection.delete("test:scan-lock")
    yield connection
    connection.delete("test:scan-lock")
    connection.close()


def test_lock_is_exclusive_and_released(client) -> None:
    lock = RedisScanLock(client, ttl_seconds=30)
    with lock.hold("test:scan-lock") as first:
        assert first is True
        with lock.hold("test:scan-lock") as second:
            assert second is False
    with lock.hold("test:scan-lock") as again:
        assert again is True
