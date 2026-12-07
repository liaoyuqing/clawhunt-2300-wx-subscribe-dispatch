"""Domain event consumers.

Each event type is validated against an explicit schema (extra keys are
rejected) and mapped to one subscription scene. The dedupe key combines the
event id with the member id, so redelivering the same event never sends the
same member a second message, while a broadcast event can still reach every
member it targets.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Callable, Mapping

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.services.dispatch import DispatchJob, DispatchOutcome, DispatchService


class DomainEvent(BaseModel):
    """Envelope shared by every member domain event."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str = Field(min_length=1, max_length=128)
    type: str = Field(min_length=1, max_length=64)
    org_id: uuid.UUID
    site_id: uuid.UUID | None = None
    occurred_at: datetime
    data: dict[str, Any]


class EventDataError(ValueError):
    """Raised when an event body does not match its declared schema."""

    def __init__(self, event_type: str, location: str) -> None:
        self.event_type = event_type
        self.location = location
        super().__init__(f"invalid data for {event_type} at {location}")


class _Data(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class SignupCreatedData(_Data):
    member_id: uuid.UUID
    event_ref: str = Field(min_length=1, max_length=64)
    event_title: str = Field(min_length=1, max_length=200)
    signup_status: str
    starts_at: datetime
    location: str = Field(default="", max_length=200)


class SignupReviewedData(_Data):
    member_id: uuid.UUID
    event_ref: str = Field(min_length=1, max_length=64)
    event_title: str = Field(min_length=1, max_length=200)
    decision: str
    note: str = Field(default="", max_length=200)
    reviewed_at: datetime


class SignupPromotedData(_Data):
    member_id: uuid.UUID
    event_ref: str = Field(min_length=1, max_length=64)
    event_title: str = Field(min_length=1, max_length=200)
    starts_at: datetime


class WaitlistExpiredData(_Data):
    member_id: uuid.UUID
    event_ref: str = Field(min_length=1, max_length=64)
    event_title: str = Field(min_length=1, max_length=200)
    starts_at: datetime


class SurveyAttendee(_Data):
    member_id: uuid.UUID
    checked_in: bool = False


class SurveyOpenedData(_Data):
    survey_ref: str = Field(min_length=1, max_length=64)
    survey_title: str = Field(min_length=1, max_length=200)
    event_title: str = Field(min_length=1, max_length=200)
    closes_at: datetime
    instruction: str = Field(default="请于截止时间前完成填写", max_length=200)
    attendees: list[SurveyAttendee]


class SupportRepliedData(_Data):
    member_id: uuid.UUID
    ticket_ref: str = Field(min_length=1, max_length=64)
    subject: str = Field(min_length=1, max_length=200)
    reply_excerpt: str = Field(min_length=1, max_length=200)
    replied_at: datetime


class ButlerReplyReadyData(_Data):
    member_id: uuid.UUID
    thread_ref: str = Field(min_length=1, max_length=64)
    service_title: str = Field(min_length=1, max_length=200)
    reply_excerpt: str = Field(min_length=1, max_length=200)
    replied_at: datetime


class PostRejectedData(_Data):
    member_id: uuid.UUID
    post_ref: str = Field(min_length=1, max_length=64)
    post_title: str = Field(min_length=1, max_length=200)
    decision: str = "rejected"
    reason: str = Field(default="", max_length=200)
    reviewed_at: datetime


class DeactivationProgressData(_Data):
    member_id: uuid.UUID
    request_ref: str = Field(min_length=1, max_length=64)
    stage: str
    note: str = Field(default="", max_length=200)
    updated_at: datetime


@dataclass(frozen=True, slots=True)
class EventRoute:
    scene: str
    variant: str | None
    model: type[BaseModel]
    build: Callable[[DomainEvent, Any], list[DispatchJob]]


def _key(event: DomainEvent, member_id: uuid.UUID) -> str:
    return f"{event.type}:{event.id}:{member_id}"


def _one(event: DomainEvent, scene: str, variant: str | None, context: Mapping[str, Any], member_id: uuid.UUID) -> DispatchJob:
    return DispatchJob(
        org_id=event.org_id,
        site_id=event.site_id,
        member_id=member_id,
        scene=scene,
        variant=variant,
        dedupe_key=_key(event, member_id),
        event_id=event.id,
        context=dict(context),
    )


def _build_signup_created(event: DomainEvent, data: SignupCreatedData) -> list[DispatchJob]:
    return [
        _one(
            event,
            "signup_result",
            None,
            {
                "event_ref": data.event_ref,
                "event_title": data.event_title,
                "signup_status": data.signup_status,
                "starts_at": data.starts_at,
                "location": data.location or "详见活动详情",
            },
            data.member_id,
        )
    ]


def _build_signup_reviewed(event: DomainEvent, data: SignupReviewedData) -> list[DispatchJob]:
    return [
        _one(
            event,
            "review_result",
            None,
            {
                "event_ref": data.event_ref,
                "event_title": data.event_title,
                "decision": data.decision,
                "note": data.note or "请在小程序查看详情",
                "reviewed_at": data.reviewed_at,
            },
            data.member_id,
        )
    ]


def _build_signup_promoted(event: DomainEvent, data: SignupPromotedData) -> list[DispatchJob]:
    return [
        _one(
            event,
            "waitlist_result",
            "promoted",
            {
                "event_ref": data.event_ref,
                "event_title": data.event_title,
                "starts_at": data.starts_at,
            },
            data.member_id,
        )
    ]


def _build_waitlist_expired(event: DomainEvent, data: WaitlistExpiredData) -> list[DispatchJob]:
    return [
        _one(
            event,
            "waitlist_result",
            "expired",
            {
                "event_ref": data.event_ref,
                "event_title": data.event_title,
                "starts_at": data.starts_at,
            },
            data.member_id,
        )
    ]


def _build_survey_opened(event: DomainEvent, data: SurveyOpenedData) -> list[DispatchJob]:
    jobs: list[DispatchJob] = []
    for attendee in data.attendees:
        if not attendee.checked_in:
            continue
        jobs.append(
            _one(
                event,
                "survey_invite",
                None,
                {
                    "survey_ref": data.survey_ref,
                    "survey_title": data.survey_title,
                    "event_title": data.event_title,
                    "closes_at": data.closes_at,
                    "instruction": data.instruction,
                },
                attendee.member_id,
            )
        )
    return jobs


def _build_support_replied(event: DomainEvent, data: SupportRepliedData) -> list[DispatchJob]:
    return [
        _one(
            event,
            "handoff_replied",
            None,
            {
                "ticket_ref": data.ticket_ref,
                "subject": data.subject,
                "reply_excerpt": data.reply_excerpt,
                "replied_at": data.replied_at,
            },
            data.member_id,
        )
    ]


def _build_butler_reply(event: DomainEvent, data: ButlerReplyReadyData) -> list[DispatchJob]:
    return [
        _one(
            event,
            "butler_reply",
            None,
            {
                "thread_ref": data.thread_ref,
                "service_title": data.service_title,
                "reply_excerpt": data.reply_excerpt,
                "replied_at": data.replied_at,
            },
            data.member_id,
        )
    ]


def _build_post_rejected(event: DomainEvent, data: PostRejectedData) -> list[DispatchJob]:
    return [
        _one(
            event,
            "post_review",
            None,
            {
                "post_ref": data.post_ref,
                "post_title": data.post_title,
                "decision": data.decision,
                "reason": data.reason or "请调整后重新提交",
                "reviewed_at": data.reviewed_at,
            },
            data.member_id,
        )
    ]


def _build_deactivation_progress(event: DomainEvent, data: DeactivationProgressData) -> list[DispatchJob]:
    return [
        _one(
            event,
            "deactivation_progress",
            None,
            {
                "request_ref": data.request_ref,
                "stage": data.stage,
                "note": data.note or "进度更新",
                "updated_at": data.updated_at,
            },
            data.member_id,
        )
    ]


ROUTES: dict[str, EventRoute] = {
    "signup.created": EventRoute("signup_result", None, SignupCreatedData, _build_signup_created),
    "signup.reviewed": EventRoute("review_result", None, SignupReviewedData, _build_signup_reviewed),
    "signup.promoted": EventRoute("waitlist_result", "promoted", SignupPromotedData, _build_signup_promoted),
    "waitlist.expired": EventRoute("waitlist_result", "expired", WaitlistExpiredData, _build_waitlist_expired),
    "survey.opened": EventRoute("survey_invite", None, SurveyOpenedData, _build_survey_opened),
    "support.replied": EventRoute("handoff_replied", None, SupportRepliedData, _build_support_replied),
    "butler.reply_ready": EventRoute("butler_reply", None, ButlerReplyReadyData, _build_butler_reply),
    "post.rejected": EventRoute("post_review", None, PostRejectedData, _build_post_rejected),
    "deactivation.progress": EventRoute("deactivation_progress", None, DeactivationProgressData, _build_deactivation_progress),
}


class EventConsumer:
    def __init__(self, dispatch: DispatchService) -> None:
        self._dispatch = dispatch

    @property
    def supported_types(self) -> tuple[str, ...]:
        return tuple(ROUTES)

    def handle(self, event: DomainEvent) -> list[DispatchOutcome]:
        route = ROUTES.get(event.type)
        if route is None:
            return [
                DispatchOutcome(
                    scene=event.type,
                    status="ignored",
                    reason="unsupported_event",
                )
            ]

        try:
            data = route.model.model_validate(event.data)
        except ValidationError as exc:
            first = exc.errors()[0] if exc.errors() else {"loc": ()}
            location = ".".join(str(part) for part in first.get("loc", ())) or "data"
            raise EventDataError(event.type, location) from None

        jobs = route.build(event, data)
        outcomes: list[DispatchOutcome] = []
        for job in jobs:
            outcomes.append(self._dispatch.dispatch(job))
        return outcomes
