"""Domain event consumers: mapping, validation and broadcast behaviour."""

from __future__ import annotations

from datetime import timedelta

import pytest

from app.services.events import DomainEvent, EventConsumer, EventDataError
from app.templates.registry import template_id_for
from tests.support import (
    MEMBER_ID,
    NOW,
    OTHER_MEMBER_ID,
    OTHER_OPENID,
    grant_quota,
    logs,
    make_service,
    seed_member,
)

STARTS_AT = NOW + timedelta(days=3)


def event(event_type: str, data: dict) -> DomainEvent:
    return DomainEvent(
        id=f"evt-{event_type}-0001",
        type=event_type,
        org_id="11111111-1111-4111-8111-111111111111",
        site_id="22222222-2222-4222-8222-222222222222",
        occurred_at=NOW,
        data=data,
    )


def data_for(event_type: str) -> dict:
    member = str(MEMBER_ID)
    mapping = {
        "signup.created": {
            "member_id": member,
            "event_ref": "EVT-2026-0001",
            "event_title": "产业资源对接会（第3期）",
            "signup_status": "confirmed",
            "starts_at": STARTS_AT.isoformat(),
            "location": "会员空间三层多功能厅",
        },
        "signup.reviewed": {
            "member_id": member,
            "event_ref": "EVT-2026-0002",
            "event_title": "闭门研讨会（第2期）",
            "decision": "approved",
            "note": "请凭通知入场",
            "reviewed_at": NOW.isoformat(),
        },
        "signup.promoted": {
            "member_id": member,
            "event_ref": "EVT-2026-0003",
            "event_title": "年度会员大会",
            "starts_at": STARTS_AT.isoformat(),
        },
        "waitlist.expired": {
            "member_id": member,
            "event_ref": "EVT-2026-0003",
            "event_title": "年度会员大会",
            "starts_at": STARTS_AT.isoformat(),
        },
        "survey.opened": {
            "survey_ref": "SRV-2026-0005",
            "survey_title": "活动体验回访问卷",
            "event_title": "产业资源对接会（第3期）",
            "closes_at": (NOW + timedelta(days=7)).isoformat(),
            "instruction": "请于截止时间前完成填写",
            "attendees": [{"member_id": member, "checked_in": True}],
        },
        "support.replied": {
            "member_id": member,
            "ticket_ref": "TCK-2026-0006",
            "subject": "会员权益咨询",
            "reply_excerpt": "已为您补充权益说明",
            "replied_at": NOW.isoformat(),
        },
        "butler.reply_ready": {
            "member_id": member,
            "thread_ref": "BTR-2026-0007",
            "service_title": "会议室预订",
            "reply_excerpt": "预订已确认，请按时到场",
            "replied_at": NOW.isoformat(),
        },
        "post.rejected": {
            "member_id": member,
            "post_ref": "PST-2026-0008",
            "post_title": "资源对接需求分享",
            "decision": "rejected",
            "reason": "请补充完整的合作信息",
            "reviewed_at": NOW.isoformat(),
        },
        "deactivation.progress": {
            "member_id": member,
            "request_ref": "DEA-2026-0009",
            "stage": "reviewing",
            "note": "资料核验中",
            "updated_at": NOW.isoformat(),
        },
    }
    return mapping[event_type]


CASES = [
    ("signup.created", "signup_result", None),
    ("signup.reviewed", "review_result", None),
    ("signup.promoted", "waitlist_result", "promoted"),
    ("waitlist.expired", "waitlist_result", "expired"),
    ("survey.opened", "survey_invite", None),
    ("support.replied", "handoff_replied", None),
    ("butler.reply_ready", "butler_reply", None),
    ("post.rejected", "post_review", None),
    ("deactivation.progress", "deactivation_progress", None),
]


@pytest.mark.parametrize("event_type,scene,variant", CASES)
def test_event_maps_to_expected_scene_and_sends(
    event_type, scene, variant, session_factory, wechat
) -> None:
    seed_member(session_factory)
    template = template_id_for(scene)
    grant_quota(session_factory, remaining=2, template_id=template)

    consumer = EventConsumer(make_service(session_factory, wechat))
    outcomes = consumer.handle(event(event_type, data_for(event_type)))

    assert len(outcomes) == 1
    assert outcomes[0].status == "sent"
    assert outcomes[0].scene == scene
    assert len(wechat.calls) == 1
    assert wechat.calls[0]["template_id"] == template
    assert wechat.calls[0]["page"].startswith("pages/")


def test_survey_is_only_sent_to_checked_in_members(session_factory, wechat) -> None:
    seed_member(session_factory)
    seed_member(session_factory, member_id=OTHER_MEMBER_ID, openid=OTHER_OPENID)
    template = template_id_for("survey_invite")
    grant_quota(session_factory, remaining=2, template_id=template)
    grant_quota(session_factory, remaining=2, template_id=template, member_id=OTHER_MEMBER_ID)

    payload = data_for("survey.opened")
    payload["attendees"] = [
        {"member_id": str(MEMBER_ID), "checked_in": True},
        {"member_id": str(OTHER_MEMBER_ID), "checked_in": False},
    ]

    outcomes = EventConsumer(make_service(session_factory, wechat)).handle(
        event("survey.opened", payload)
    )

    assert len(outcomes) == 1
    assert outcomes[0].status == "sent"
    assert len(wechat.calls) == 1
    assert wechat.calls[0]["openid"] == "openid-synthetic-member-0001"


def test_unsupported_event_is_ignored(session_factory, wechat) -> None:
    consumer = EventConsumer(make_service(session_factory, wechat))
    outcomes = consumer.handle(event("member.renamed", {"member_id": str(MEMBER_ID)}))
    assert outcomes[0].status == "ignored"
    assert outcomes[0].reason == "unsupported_event"
    assert wechat.calls == []


def test_invalid_event_data_is_rejected(session_factory, wechat) -> None:
    consumer = EventConsumer(make_service(session_factory, wechat))
    with pytest.raises(EventDataError) as error:
        consumer.handle(event("signup.created", {"event_ref": "EVT-1"}))
    assert error.value.event_type == "signup.created"
    assert "member_id" in error.value.location


def test_extra_event_fields_are_rejected(session_factory, wechat) -> None:
    payload = data_for("signup.created")
    payload["phone_number"] = "13800138000"
    consumer = EventConsumer(make_service(session_factory, wechat))
    with pytest.raises(EventDataError):
        consumer.handle(event("signup.created", payload))


def test_redelivered_event_is_sent_once(session_factory, wechat) -> None:
    seed_member(session_factory)
    grant_quota(session_factory, remaining=5, template_id=template_id_for("signup_result"))
    consumer = EventConsumer(make_service(session_factory, wechat))
    payload = event("signup.created", data_for("signup.created"))

    first = consumer.handle(payload)
    second = consumer.handle(payload)

    assert first[0].status == "sent"
    assert second[0].status == "duplicate"
    assert len(wechat.calls) == 1
    assert len(logs(session_factory)) == 1
