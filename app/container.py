"""Dependency container wiring settings, database and domain services."""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Callable

import httpx
from sqlalchemy import Engine

from app.config import Settings
from app.db import build_engine, build_session_factory
from app.services.clock import Clock, SystemClock
from app.services.dispatch import DispatchService
from app.services.events import EventConsumer
from app.services.members import MemberDirectoryPort, SqlMemberDirectory
from app.services.quota import QuotaPort, SqlQuotaStore
from app.services.reminders import ReminderScanner
from app.services.wechat import (
    ClientCredentialTokenProvider,
    HttpWechatClient,
    StaticAccessTokenProvider,
    StubWechatClient,
    WechatClient,
)
from app.templates.registry import TemplateRegistry

StubNotice = str


@dataclass
class Container:
    settings: Settings
    engine: Engine
    session_factory: object
    registry: TemplateRegistry
    wechat_client: WechatClient
    dispatcher: DispatchService
    event_consumer: EventConsumer
    reminder_scanner: ReminderScanner
    clock: Clock
    http_client: httpx.Client | None = None

    def close(self) -> None:
        if self.http_client is not None:
            self.http_client.close()
        self.engine.dispose()


def build_wechat_client(
    settings: Settings,
    *,
    clock: Clock,
) -> tuple[WechatClient, httpx.Client | None]:
    """Use the shared token when present, fall back to the stub otherwise."""

    if settings.wx_access_token:
        http = httpx.Client(timeout=settings.wx_http_timeout_seconds)
        client = HttpWechatClient(
            StaticAccessTokenProvider(settings.wx_access_token),
            http,
            base_url=settings.wx_api_base,
        )
        return client, http

    if settings.wx_app_id and settings.wx_app_secret:
        http = httpx.Client(timeout=settings.wx_http_timeout_seconds)
        provider = ClientCredentialTokenProvider(
            settings.wx_app_id,
            settings.wx_app_secret,
            http,
            settings.wx_api_base,
            clock,
        )
        return HttpWechatClient(provider, http, base_url=settings.wx_api_base), http

    return StubWechatClient(), None


def build_container(
    settings: Settings,
    *,
    wechat_client: WechatClient | None = None,
    clock: Clock | None = None,
    sleeper: Callable[[float], None] = time.sleep,
    registry: TemplateRegistry | None = None,
    quota: QuotaPort | None = None,
    members: MemberDirectoryPort | None = None,
    engine: Engine | None = None,
) -> Container:
    resolved_clock = clock or SystemClock()
    resolved_engine = engine or build_engine(settings.database_url)
    session_factory = build_session_factory(resolved_engine)
    resolved_registry = registry or TemplateRegistry(timezone=settings.timezone)

    http_client: httpx.Client | None = None
    if wechat_client is None:
        wechat_client, http_client = build_wechat_client(settings, clock=resolved_clock)

    dispatcher = DispatchService(
        session_factory,
        registry=resolved_registry,
        quota=quota or SqlQuotaStore(),
        members=members or SqlMemberDirectory(),
        wechat=wechat_client,
        clock=resolved_clock,
        sleeper=sleeper,
        max_retries=settings.retry_max_retries,
        retry_base_delay_seconds=settings.retry_base_delay_seconds,
    )
    scanner = ReminderScanner(
        session_factory,
        dispatcher,
        clock=resolved_clock,
        interval_seconds=settings.reminder_interval_seconds,
        grace_seconds=settings.reminder_grace_seconds,
    )

    return Container(
        settings=settings,
        engine=resolved_engine,
        session_factory=session_factory,
        registry=resolved_registry,
        wechat_client=wechat_client,
        dispatcher=dispatcher,
        event_consumer=EventConsumer(dispatcher),
        reminder_scanner=scanner,
        clock=resolved_clock,
        http_client=http_client,
    )
