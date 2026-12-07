"""Acceptance criterion 2: zero quota never calls WeChat and logs skipped_no_quota."""

from __future__ import annotations

from tests.support import (
    grant_quota,
    logs,
    make_job,
    make_service,
    quota_remaining,
    receipts,
    seed_member,
)


def test_zero_quota_skips_without_calling_wechat(session_factory, wechat) -> None:
    seed_member(session_factory)
    grant_quota(session_factory, remaining=0, template_id="tpl-signup-result-0001")

    outcome = make_service(session_factory, wechat).dispatch(
        make_job("signup_result", dedupe_key="event-1")
    )

    assert outcome.status == "skipped_no_quota"
    assert wechat.calls == []
    assert outcome.log_id is not None

    rows = logs(session_factory)
    assert len(rows) == 1
    assert rows[0].result == "skipped_no_quota"
    assert rows[0].retry_count == 0
    assert rows[0].errcode is None
    assert rows[0].failure_reason == "no_subscription_quota"

    receipt_rows = receipts(session_factory)
    assert len(receipt_rows) == 1
    assert receipt_rows[0].status == "skipped_no_quota"
    assert receipt_rows[0].send_log_id == rows[0].id


def test_missing_quota_row_is_treated_as_zero(session_factory, wechat) -> None:
    seed_member(session_factory)
    outcome = make_service(session_factory, wechat).dispatch(
        make_job("signup_result", dedupe_key="event-2")
    )
    assert outcome.status == "skipped_no_quota"
    assert wechat.calls == []


def test_success_consumes_one_quota_unit(session_factory, wechat) -> None:
    seed_member(session_factory)
    grant_quota(session_factory, remaining=2, template_id="tpl-signup-result-0001")

    outcome = make_service(session_factory, wechat).dispatch(
        make_job("signup_result", dedupe_key="event-3")
    )

    assert outcome.status == "sent"
    assert outcome.errcode == 0
    assert len(wechat.calls) == 1
    assert wechat.calls[0]["template_id"] == "tpl-signup-result-0001"
    assert quota_remaining(session_factory, template_id="tpl-signup-result-0001") == 1
    assert logs(session_factory)[0].result == "sent"


def test_unconfigured_template_fails_without_calling_wechat(session_factory, wechat, monkeypatch) -> None:
    monkeypatch.delenv("WX_TPL_SIGNUP_RESULT")
    seed_member(session_factory)
    grant_quota(session_factory, remaining=2, template_id="tpl-signup-result-0001")

    outcome = make_service(session_factory, wechat).dispatch(
        make_job("signup_result", dedupe_key="event-4")
    )

    assert outcome.status == "failed"
    assert outcome.reason == "template_not_configured"
    assert wechat.calls == []
    assert logs(session_factory)[0].failure_reason == "template_not_configured"


def test_missing_openid_is_not_claimed(session_factory, wechat) -> None:
    seed_member(session_factory, openid=None)
    grant_quota(session_factory, remaining=2, template_id="tpl-signup-result-0001")

    outcome = make_service(session_factory, wechat).dispatch(
        make_job("signup_result", dedupe_key="event-5")
    )

    assert outcome.status == "failed"
    assert outcome.reason == "missing_openid"
    assert wechat.calls == []
    assert receipts(session_factory) == []
    assert quota_remaining(session_factory, template_id="tpl-signup-result-0001") == 2


def test_preview_and_digest_are_logged(session_factory, wechat) -> None:
    seed_member(session_factory)
    grant_quota(session_factory, remaining=1, template_id="tpl-signup-result-0001")

    make_service(session_factory, wechat).dispatch(
        make_job("signup_result", dedupe_key="event-6")
    )

    row = logs(session_factory)[0]
    assert len(row.payload_digest) == 64
    assert "tpl-signup-result-0001" in row.payload_preview
    assert "pages/events/detail" in row.payload_preview
