"""Internal HTTP endpoints.

The service is normally driven by the event bus, the scheduler and the
operations console. These endpoints are the integration seams for the rest of
the platform and the read-only view used to inspect failures.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, status
from sqlalchemy import select

from app.api.schemas import (
    EventRequest,
    EventResponse,
    FieldItem,
    LogListResponse,
    OutcomeItem,
    ScanRequest,
    ScanResponse,
    SendLogItem,
    TemplateItem,
    TemplateListResponse,
)
from app.container import Container
from app.models import SubscribeSendLog
from app.services.dispatch import DispatchOutcome
from app.services.events import DomainEvent, EventDataError

router = APIRouter(prefix="/api/v1")


def get_container(request: Request) -> Container:
    return request.app.state.container


def require_internal_token(
    request: Request,
    x_internal_token: Annotated[str | None, Header()] = None,
) -> None:
    expected = request.app.state.container.settings.internal_api_token
    if not expected:
        return
    import hmac

    if not x_internal_token or not hmac.compare_digest(x_internal_token, expected):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "invalid_internal_token"},
        )


def _outcome_item(outcome: DispatchOutcome) -> OutcomeItem:
    return OutcomeItem(
        scene=outcome.scene,
        status=outcome.status,
        log_id=outcome.log_id,
        errcode=outcome.errcode,
        retry_count=outcome.retry_count,
        reason=outcome.reason,
    )


@router.get("/healthz")
def healthz() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/readyz")
def readyz(container: Container = Depends(get_container)) -> dict[str, str]:
    from sqlalchemy import text

    with container.engine.connect() as connection:
        connection.execute(text("SELECT 1"))
    return {"status": "ready"}


@router.post(
    "/internal/events",
    response_model=EventResponse,
    dependencies=[Depends(require_internal_token)],
)
def ingest_event(
    payload: EventRequest,
    container: Container = Depends(get_container),
) -> EventResponse:
    event = DomainEvent.model_validate(payload.model_dump())
    try:
        outcomes = container.event_consumer.handle(event)
    except EventDataError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"code": "invalid_event_data", "type": exc.event_type, "loc": exc.location},
        ) from None
    items = [_outcome_item(outcome) for outcome in outcomes]
    return EventResponse(accepted=len(items), outcomes=items)


@router.post(
    "/internal/reminders/scan",
    response_model=ScanResponse,
    dependencies=[Depends(require_internal_token)],
)
def scan_reminders(
    payload: ScanRequest | None = None,
    container: Container = Depends(get_container),
) -> ScanResponse:
    now: datetime | None = payload.now if payload else None
    outcomes = container.reminder_scanner.scan(now)
    return ScanResponse(outcomes=[_outcome_item(outcome) for outcome in outcomes])


@router.get("/subscribe-logs", response_model=LogListResponse)
def list_logs(
    member_id: uuid.UUID | None = None,
    scene: str | None = None,
    result: str | None = Query(default=None, pattern="^(sent|skipped_no_quota|failed)$"),
    limit: int = Query(default=50, ge=1, le=200),
    container: Container = Depends(get_container),
) -> LogListResponse:
    statement = select(SubscribeSendLog).where(SubscribeSendLog.deleted_at.is_(None))
    if member_id is not None:
        statement = statement.where(SubscribeSendLog.member_id == member_id)
    if scene is not None:
        statement = statement.where(SubscribeSendLog.scene == scene)
    if result is not None:
        statement = statement.where(SubscribeSendLog.result == result)
    statement = statement.order_by(SubscribeSendLog.created_at.desc()).limit(limit)

    with container.session_factory() as session:
        rows = list(session.execute(statement).scalars())
    items = [SendLogItem.model_validate(row) for row in rows]
    return LogListResponse(items=items, count=len(items))


@router.get("/templates", response_model=TemplateListResponse)
def list_templates(container: Container = Depends(get_container)) -> TemplateListResponse:
    items: list[TemplateItem] = []
    for spec in container.registry.scenes:
        items.append(
            TemplateItem(
                scene=spec.scene,
                label=spec.label,
                env_var=spec.env_var,
                configured=container.registry.template_id(spec.scene) is not None,
                page_template=spec.page_template,
                fields=[
                    FieldItem(key=field.key, wtype=field.wtype, label=field.label)
                    for field in spec.fields
                ],
            )
        )
    return TemplateListResponse(items=items, count=len(items))
