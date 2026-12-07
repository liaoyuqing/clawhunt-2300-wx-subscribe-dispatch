"""Acceptance criterion 4: the same event is delivered at most once."""

from __future__ import annotations

import threading

from tests.support import (
    OTHER_MEMBER_ID,
    OTHER_OPENID,
    grant_quota,
    logs,
    make_job,
    make_service,
    receipts,
    seed_member,
)

TEMPLATE = "tpl-signup-result-0001"


def test_duplicate_event_is_sent_only_once(session_factory, wechat) -> None:
    seed_member(session_factory)
    grant_quota(session_factory, remaining=5, template_id=TEMPLATE)
    service = make_service(session_factory, wechat)

    first = service.dispatch(make_job("signup_result", dedupe_key="evt-1", event_id="evt-1"))
    second = service.dispatch(make_job("signup_result", dedupe_key="evt-1", event_id="evt-1"))

    assert first.status == "sent"
    assert second.status == "duplicate"
    assert len(wechat.calls) == 1
    assert len(logs(session_factory)) == 1
    assert len(receipts(session_factory)) == 1
    assert receipts(session_factory)[0].status == "sent"


def test_concurrent_duplicate_delivery_sends_once(session_factory, wechat) -> None:
    seed_member(session_factory)
    grant_quota(session_factory, remaining=5, template_id=TEMPLATE)
    service = make_service(session_factory, wechat)
    barrier = threading.Barrier(2)
    outcomes: list[str] = []
    lock = threading.Lock()

    def deliver() -> None:
        barrier.wait(timeout=5)
        outcome = service.dispatch(
            make_job("signup_result", dedupe_key="evt-concurrent", event_id="evt-concurrent")
        )
        with lock:
            outcomes.append(outcome.status)

    threads = [threading.Thread(target=deliver) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=15)

    assert sorted(outcomes) == ["duplicate", "sent"]
    assert len(wechat.calls) == 1
    assert len(logs(session_factory)) == 1


def test_same_event_for_two_members_sends_twice(session_factory, wechat) -> None:
    seed_member(session_factory)
    seed_member(session_factory, member_id=OTHER_MEMBER_ID, openid=OTHER_OPENID)
    grant_quota(session_factory, remaining=5, template_id=TEMPLATE)
    grant_quota(session_factory, remaining=5, template_id=TEMPLATE, member_id=OTHER_MEMBER_ID)
    service = make_service(session_factory, wechat)

    first = service.dispatch(make_job("signup_result", dedupe_key="evt-2:member-a", event_id="evt-2"))
    second = service.dispatch(
        make_job(
            "signup_result",
            dedupe_key="evt-2:member-b",
            event_id="evt-2",
            member_id=OTHER_MEMBER_ID,
        )
    )

    assert first.status == "sent"
    assert second.status == "sent"
    assert len(wechat.calls) == 2
    assert {call["openid"] for call in wechat.calls} == {"openid-synthetic-member-0001", OTHER_OPENID}
