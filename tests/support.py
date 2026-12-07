"""Test doubles and synthetic fixtures.

All identifiers and member data in this module are invented; no real person,
company or platform credential is used anywhere.
"""

from __future__ import annotations

import threading
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Mapping

from sqlalchemy.orm import sessionmaker

from app.models import EventReminderSource, MemberChannel, SubscribeQuota
from app.services.dispatch import DispatchJob, DispatchService
from app.services.quota import SqlQuotaStore
from app.services.wechat import SendResult
from app.templates.registry import TemplateRegistry

ORG_ID = uuid.UUID("11111111-1111-4111-8111-111111111111")
SITE_ID = uuid.UUID("22222222-2222-4222-8222-222222222222")
MEMBER_ID = uuid.UUID("33333333-3333-4333-8333-333333333333")
OTHER_MEMBER_ID = uuid.UUID("44444444-4444-4444-8444-444444444444")
OPENID = "openid-synthetic-member-0001"
OTHER_OPENID = "openid-synthetic-member-0002"

NOW = datetime(2026, 12, 7, 1, 0, tzinfo=timezone.utc)


class RecordingWechatClient:
    """Deterministic client that records calls and plays scripted results."""

    def __init__(self, *responses: Any) -> None:
        self.calls: list[dict[str, Any]] = []
        self.responses: list[Any] = list(responses)
        self._lock = threading.Lock()

    def send(
        self,
        *,
        openid: str,
        template_id: str,
        page: str,
        data: Mapping[str, str],
        miniprogram_state: str = "formal",
        lang: str = "zh_CN",
    ) -> SendResult:
        with self._lock:
            self.calls.append(
                {
                    "openid": openid,
                    "template_id": template_id,
                    "page": page,
                    "data": dict(data),
                    "miniprogram_state": miniprogram_state,
                    "lang": lang,
                }
            )
            result = self.responses.pop(0) if self.responses else SendResult(0, "ok")
        if isinstance(result, Exception):
            raise result
        return result


def seed_member(
    session_factory: sessionmaker,
    *,
    member_id: uuid.UUID = MEMBER_ID,
    openid: str | None = OPENID,
    org_id: uuid.UUID = ORG_ID,
) -> None:
    if openid is None:
        return
    with session_factory() as session:
        session.add(
            MemberChannel(
                org_id=org_id,
                member_id=member_id,
                channel="wechat_miniprogram",
                external_id=openid,
            )
        )
        session.commit()


def grant_quota(
    session_factory: sessionmaker,
    *,
    remaining: int,
    member_id: uuid.UUID = MEMBER_ID,
    template_id: str,
    org_id: uuid.UUID = ORG_ID,
) -> None:
    with session_factory() as session:
        SqlQuotaStore().grant(
            session,
            org_id=org_id,
            member_id=member_id,
            template_id=template_id,
            remaining=remaining,
        )
        session.commit()


def quota_remaining(
    session_factory: sessionmaker,
    *,
    template_id: str,
    member_id: uuid.UUID = MEMBER_ID,
    org_id: uuid.UUID = ORG_ID,
) -> int | None:
    from sqlalchemy import select

    with session_factory() as session:
        return session.execute(
            select(SubscribeQuota.remaining).where(
                SubscribeQuota.org_id == org_id,
                SubscribeQuota.member_id == member_id,
                SubscribeQuota.template_id == template_id,
            )
        ).scalar_one_or_none()


def make_service(
    session_factory: sessionmaker,
    wechat: RecordingWechatClient,
    *,
    sleeper=None,
    max_retries: int = 3,
    retry_base_delay_seconds: float = 0.5,
) -> DispatchService:
    return DispatchService(
        session_factory,
        registry=TemplateRegistry(),
        quota=SqlQuotaStore(),
        wechat=wechat,
        sleeper=sleeper or (lambda _delay: None),
        max_retries=max_retries,
        retry_base_delay_seconds=retry_base_delay_seconds,
    )


def make_job(
    scene: str,
    *,
    dedupe_key: str,
    variant: str | None = None,
    member_id: uuid.UUID = MEMBER_ID,
    context: Mapping[str, Any] | None = None,
    event_id: str | None = None,
) -> DispatchJob:
    return DispatchJob(
        org_id=ORG_ID,
        site_id=SITE_ID,
        member_id=member_id,
        scene=scene,
        variant=variant,
        dedupe_key=dedupe_key,
        event_id=event_id or dedupe_key,
        context=dict(context or sample_context(scene, variant)),
    )


def sample_context(scene: str, variant: str | None = None) -> dict[str, Any]:
    starts_at = NOW + timedelta(days=3)
    base: dict[str, dict[str, Any]] = {
        "signup_result": {
            "event_ref": "EVT-2026-0001",
            "event_title": "产业资源对接会（第3期）",
            "signup_status": "confirmed",
            "starts_at": starts_at,
            "location": "会员空间三层多功能厅",
        },
        "review_result": {
            "event_ref": "EVT-2026-0002",
            "event_title": "闭门研讨会（第2期）",
            "decision": "approved",
            "note": "请凭通知入场",
            "reviewed_at": NOW,
        },
        "waitlist_result": {
            "event_ref": "EVT-2026-0003",
            "event_title": "年度会员大会",
            "starts_at": starts_at,
        },
        "event_reminder": {
            "event_ref": "EVT-2026-0004",
            "event_title": "行业趋势分享会",
            "starts_at": starts_at,
            "location": "会员空间一层路演厅",
        },
        "survey_invite": {
            "survey_ref": "SRV-2026-0005",
            "survey_title": "活动体验回访问卷",
            "event_title": "产业资源对接会（第3期）",
            "closes_at": NOW + timedelta(days=7),
            "instruction": "请于截止时间前完成填写",
        },
        "handoff_replied": {
            "ticket_ref": "TCK-2026-0006",
            "subject": "会员权益咨询",
            "reply_excerpt": "已为您补充权益说明",
            "replied_at": NOW,
        },
        "butler_reply": {
            "thread_ref": "BTR-2026-0007",
            "service_title": "会议室预订",
            "reply_excerpt": "预订已确认，请按时到场",
            "replied_at": NOW,
        },
        "post_review": {
            "post_ref": "PST-2026-0008",
            "post_title": "资源对接需求分享",
            "decision": "rejected",
            "reason": "请补充完整的合作信息",
            "reviewed_at": NOW,
        },
        "deactivation_progress": {
            "request_ref": "DEA-2026-0009",
            "stage": "reviewing",
            "note": "资料核验中",
            "updated_at": NOW,
        },
    }
    context = dict(base[scene])
    if scene == "waitlist_result":
        context["waitlist_status"] = "promoted" if variant != "expired" else "expired"
        context["follow_up"] = "名额已释放" if variant != "expired" else "名额已满"
    if scene == "event_reminder":
        context["reminder_text"] = "活动将在24小时后开始" if variant == "24h" else "活动将在2小时后开始"
    return context


def add_reminder_source(
    session_factory: sessionmaker,
    *,
    event_id: str,
    starts_at: datetime,
    member_id: uuid.UUID = MEMBER_ID,
    title: str = "行业趋势分享会",
    location: str = "会员空间一层路演厅",
) -> None:
    with session_factory() as session:
        session.add(
            EventReminderSource(
                org_id=ORG_ID,
                site_id=SITE_ID,
                event_id=event_id,
                member_id=member_id,
                title=title,
                starts_at=starts_at,
                location=location,
            )
        )
        session.commit()


def logs(session_factory: sessionmaker):
    from sqlalchemy import select

    from app.models import SubscribeSendLog

    with session_factory() as session:
        return list(
            session.execute(
                select(SubscribeSendLog).order_by(SubscribeSendLog.created_at)
            ).scalars()
        )


def receipts(session_factory: sessionmaker):
    from sqlalchemy import select

    from app.models import SubscribeEventReceipt

    with session_factory() as session:
        return list(
            session.execute(select(SubscribeEventReceipt)).scalars()
        )
