"""Ten minute reminder scanner: 24 hour and 2 hour windows, deduplicated."""

from __future__ import annotations

from datetime import timedelta

from app.services.reminders import ReminderScanner
from app.templates.registry import template_id_for
from tests.support import (
    NOW,
    OTHER_MEMBER_ID,
    OTHER_OPENID,
    add_reminder_source,
    grant_quota,
    make_service,
    seed_member,
)


def _template() -> str:
    template = template_id_for("event_reminder")
    assert template is not None
    return template


def scanner(session_factory, wechat) -> ReminderScanner:
    return ReminderScanner(
        session_factory,
        make_service(session_factory, wechat),
        interval_seconds=600,
        grace_seconds=300,
    )


def test_24h_window_sends_one_reminder(session_factory, wechat) -> None:
    seed_member(session_factory)
    grant_quota(session_factory, remaining=5, template_id=_template())
    add_reminder_source(
        session_factory,
        event_id="EVT-REM-1",
        starts_at=NOW + timedelta(hours=24, minutes=5),
    )

    outcomes = scanner(session_factory, wechat).scan(NOW)

    assert len(outcomes) == 1
    assert outcomes[0].status == "sent"
    assert outcomes[0].scene == "event_reminder"
    assert len(wechat.calls) == 1
    assert wechat.calls[0]["data"]["thing3"] == "活动将在24小时后开始"
    assert "24" in wechat.calls[0]["data"]["time2"] or "年" in wechat.calls[0]["data"]["time2"]


def test_2h_window_sends_the_short_notice(session_factory, wechat) -> None:
    seed_member(session_factory)
    grant_quota(session_factory, remaining=5, template_id=_template())
    add_reminder_source(
        session_factory,
        event_id="EVT-REM-2",
        starts_at=NOW + timedelta(hours=2, minutes=1),
    )

    outcomes = scanner(session_factory, wechat).scan(NOW)

    assert len(outcomes) == 1
    assert wechat.calls[0]["data"]["thing3"] == "活动将在2小时后开始"


def test_event_outside_the_window_is_ignored(session_factory, wechat) -> None:
    seed_member(session_factory)
    grant_quota(session_factory, remaining=5, template_id=_template())
    add_reminder_source(
        session_factory,
        event_id="EVT-REM-3",
        starts_at=NOW + timedelta(days=3),
    )

    assert scanner(session_factory, wechat).scan(NOW) == []
    assert wechat.calls == []


def test_repeated_scan_does_not_resend(session_factory, wechat) -> None:
    seed_member(session_factory)
    grant_quota(session_factory, remaining=5, template_id=_template())
    add_reminder_source(
        session_factory,
        event_id="EVT-REM-4",
        starts_at=NOW + timedelta(hours=24, minutes=3),
    )

    scan = scanner(session_factory, wechat)
    first = scan.scan(NOW)
    second = scan.scan(NOW)

    assert len(first) == 1 and first[0].status == "sent"
    assert len(second) == 1 and second[0].status == "duplicate"
    assert len(wechat.calls) == 1


def test_each_registered_member_gets_the_reminder(session_factory, wechat) -> None:
    seed_member(session_factory)
    seed_member(session_factory, member_id=OTHER_MEMBER_ID, openid=OTHER_OPENID)
    grant_quota(session_factory, remaining=5, template_id=_template())
    grant_quota(session_factory, remaining=5, template_id=_template(), member_id=OTHER_MEMBER_ID)
    add_reminder_source(
        session_factory,
        event_id="EVT-REM-5",
        starts_at=NOW + timedelta(hours=24, minutes=2),
    )
    add_reminder_source(
        session_factory,
        event_id="EVT-REM-5",
        starts_at=NOW + timedelta(hours=24, minutes=2),
        member_id=OTHER_MEMBER_ID,
    )

    outcomes = scanner(session_factory, wechat).scan(NOW)

    assert len(outcomes) == 2
    assert {outcome.status for outcome in outcomes} == {"sent"}
    assert len(wechat.calls) == 2


def test_reminder_respects_zero_quota(session_factory, wechat) -> None:
    seed_member(session_factory)
    add_reminder_source(
        session_factory,
        event_id="EVT-REM-6",
        starts_at=NOW + timedelta(hours=24, minutes=2),
    )

    outcomes = scanner(session_factory, wechat).scan(NOW)

    assert outcomes[0].status == "skipped_no_quota"
    assert wechat.calls == []