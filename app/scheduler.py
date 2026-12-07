"""Reminder scheduler entry point.

Run it as a single process (or behind the Redis lock with several replicas):

    python -m app.scheduler

It scans immediately, then every REMINDER_INTERVAL_SECONDS (default 600).
"""

from __future__ import annotations

import logging
import time

import redis

from app.config import Settings
from app.container import build_container

logger = logging.getLogger(__name__)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    settings = Settings.from_env()
    container = build_container(settings)
    lock = None
    if settings.redis_url:
        client = redis.Redis.from_url(settings.redis_url, decode_responses=True)
        from app.services.scan_lock import RedisScanLock

        lock = RedisScanLock(client, ttl_seconds=max(900, settings.reminder_interval_seconds * 3))

    scanner = container.reminder_scanner
    while True:
        try:
            if lock is None:
                outcomes = scanner.scan()
            else:
                with lock.hold() as acquired:
                    outcomes = scanner.scan() if acquired else []
            logger.info("reminder scan finished, outcomes=%d", len(outcomes))
        except Exception:  # keep the loop alive across transient database errors
            logger.exception("reminder scan failed")
        time.sleep(settings.reminder_interval_seconds)


if __name__ == "__main__":  # pragma: no cover
    main()
