"""FastAPI application factory."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.routes import router
from app.config import Settings
from app.container import Container, build_container

logger = logging.getLogger(__name__)


def create_app(settings: Settings | None = None, container: Container | None = None) -> FastAPI:
    resolved_settings = settings or Settings.from_env()
    resolved_container = container or build_container(resolved_settings)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        logger.info(
            "subscribe dispatch started, wechat_client=%s",
            type(resolved_container.wechat_client).__name__,
        )
        try:
            yield
        finally:
            resolved_container.close()

    app = FastAPI(
        title="Subscription message dispatch",
        version="0.1.0",
        lifespan=lifespan,
    )
    app.state.container = resolved_container
    app.include_router(router)
    return app
