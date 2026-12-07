"""Shared fixtures.

Integration tests require TEST_DATABASE_URL pointing at a disposable
PostgreSQL 16 database; the session fixture resets the public schema and runs
the real Alembic migration before any test executes.
"""

from __future__ import annotations

import os
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from alembic import command
from app.config import Settings
from app.services.clock import FixedClock
from tests.support import NOW, RecordingWechatClient

REPO_ROOT = Path(__file__).resolve().parents[1]
TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL")

TEMPLATE_IDS = {
    "WX_TPL_SIGNUP_RESULT": "tpl-signup-result-0001",
    "WX_TPL_REVIEW_RESULT": "tpl-review-result-0002",
    "WX_TPL_WAITLIST_RESULT": "tpl-waitlist-result-0003",
    "WX_TPL_EVENT_REMINDER": "tpl-event-reminder-0004",
    "WX_TPL_SURVEY_INVITE": "tpl-survey-invite-0005",
    "WX_TPL_HANDOFF_REPLIED": "tpl-handoff-replied-0006",
    "WX_TPL_BUTLER_REPLY": "tpl-butler-reply-0007",
    "WX_TPL_POST_REVIEW": "tpl-post-review-0008",
    "WX_TPL_DEACTIVATION_PROGRESS": "tpl-deactivation-progress-0009",
}


@pytest.fixture(scope="session", autouse=True)
def template_environment():
    previous = {name: os.environ.get(name) for name in TEMPLATE_IDS}
    os.environ.update(TEMPLATE_IDS)
    yield TEMPLATE_IDS
    for name, value in previous.items():
        if value is None:
            os.environ.pop(name, None)
        else:
            os.environ[name] = value


def _reset_schema(url: str) -> None:
    engine = create_engine(url, isolation_level="AUTOCOMMIT")
    with engine.connect() as connection:
        connection.execute(text("DROP SCHEMA IF EXISTS public CASCADE"))
        connection.execute(text("CREATE SCHEMA public"))
    engine.dispose()


@pytest.fixture(scope="session")
def database_url() -> str:
    if not TEST_DATABASE_URL:
        pytest.skip("TEST_DATABASE_URL is not set")
    _reset_schema(TEST_DATABASE_URL)
    os.environ["DATABASE_URL"] = TEST_DATABASE_URL

    config = Config(str(REPO_ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(REPO_ROOT / "alembic"))
    config.set_main_option("sqlalchemy.url", TEST_DATABASE_URL.replace("%", "%%"))
    command.upgrade(config, "head")
    return TEST_DATABASE_URL


@pytest.fixture(scope="session")
def engine(database_url):
    engine = create_engine(database_url, pool_pre_ping=True)
    yield engine
    engine.dispose()


@pytest.fixture()
def session_factory(engine):
    with engine.begin() as connection:
        connection.execute(
            text(
                "TRUNCATE TABLE subscribe_send_logs, subscribe_event_receipts, "
                "subscribe_quotas, member_channels, event_reminder_sources "
                "RESTART IDENTITY CASCADE"
            )
        )
    return sessionmaker(bind=engine, expire_on_commit=False, autoflush=False)


@pytest.fixture()
def settings(database_url) -> Settings:
    return Settings(
        database_url=database_url,
        timezone_name="Asia/Shanghai",
        retry_max_retries=3,
        retry_base_delay_seconds=0.5,
        reminder_interval_seconds=600,
        reminder_grace_seconds=300,
    )


@pytest.fixture()
def clock() -> FixedClock:
    return FixedClock(NOW)


@pytest.fixture()
def wechat() -> RecordingWechatClient:
    return RecordingWechatClient()


@pytest.fixture()
def sleeper():
    delays: list[float] = []
    return delays, delays.append


@pytest.fixture()
def timezone_info() -> ZoneInfo:
    return ZoneInfo("Asia/Shanghai")
