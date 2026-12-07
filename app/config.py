"""Environment backed configuration.

Every secret and every WeChat template id is read from the process environment.
Nothing in this module ships a credential, an account id or a template id.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from zoneinfo import ZoneInfo


def _env(name: str) -> str | None:
    value = os.environ.get(name, "").strip()
    return value or None


def _env_int(name: str, default: int) -> int:
    raw = _env(name)
    if raw is None:
        return default
    return int(raw)


def _env_float(name: str, default: float) -> float:
    raw = _env(name)
    if raw is None:
        return default
    return float(raw)


@dataclass(frozen=True, slots=True)
class Settings:
    """Runtime settings resolved once at process start."""

    database_url: str
    timezone_name: str = "Asia/Shanghai"
    redis_url: str | None = None
    internal_api_token: str | None = None
    wx_app_id: str | None = None
    wx_app_secret: str | None = None
    wx_access_token: str | None = None
    wx_api_base: str = "https://api.weixin.qq.com"
    wx_http_timeout_seconds: float = 5.0
    retry_max_retries: int = 3
    retry_base_delay_seconds: float = 0.5
    reminder_interval_seconds: int = 600
    reminder_grace_seconds: int = 300

    @property
    def timezone(self) -> ZoneInfo:
        return ZoneInfo(self.timezone_name)

    @classmethod
    def from_env(cls) -> "Settings":
        database_url = _env("DATABASE_URL")
        if database_url is None:
            raise RuntimeError("DATABASE_URL is required")
        return cls(
            database_url=database_url,
            timezone_name=os.environ.get("APP_TIMEZONE", "Asia/Shanghai"),
            redis_url=_env("REDIS_URL"),
            internal_api_token=_env("INTERNAL_API_TOKEN"),
            wx_app_id=_env("WX_APP_ID"),
            wx_app_secret=_env("WX_APP_SECRET"),
            wx_access_token=_env("WX_ACCESS_TOKEN"),
            wx_api_base=os.environ.get("WX_API_BASE", "https://api.weixin.qq.com").rstrip("/"),
            wx_http_timeout_seconds=_env_float("WX_HTTP_TIMEOUT_SECONDS", 5.0),
            retry_max_retries=_env_int("WX_SEND_MAX_RETRIES", 3),
            retry_base_delay_seconds=_env_float("WX_SEND_RETRY_BASE_SECONDS", 0.5),
            reminder_interval_seconds=_env_int("REMINDER_INTERVAL_SECONDS", 600),
            reminder_grace_seconds=_env_int("REMINDER_GRACE_SECONDS", 300),
        )
