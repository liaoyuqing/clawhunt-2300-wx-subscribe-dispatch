"""Request and response models for the internal API."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class EventRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1, max_length=128)
    type: str = Field(min_length=1, max_length=64)
    org_id: uuid.UUID
    site_id: uuid.UUID | None = None
    occurred_at: datetime
    data: dict[str, Any]


class OutcomeItem(BaseModel):
    scene: str
    status: str
    log_id: uuid.UUID | None = None
    errcode: int | None = None
    retry_count: int = 0
    reason: str | None = None


class EventResponse(BaseModel):
    accepted: int
    outcomes: list[OutcomeItem]


class ScanRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    now: datetime | None = None


class ScanResponse(BaseModel):
    outcomes: list[OutcomeItem]


class SendLogItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    member_id: uuid.UUID
    scene: str
    template_id: str | None
    event_id: str | None
    result: str
    errcode: int | None
    retry_count: int
    failure_reason: str | None
    payload_digest: str
    created_at: datetime


class LogListResponse(BaseModel):
    items: list[SendLogItem]
    count: int


class FieldItem(BaseModel):
    key: str
    wtype: str
    label: str


class TemplateItem(BaseModel):
    scene: str
    label: str
    env_var: str
    configured: bool
    page_template: str
    fields: list[FieldItem]


class TemplateListResponse(BaseModel):
    items: list[TemplateItem]
    count: int
