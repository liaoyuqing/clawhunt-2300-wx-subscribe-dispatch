"""Acceptance criterion 3: busy retries, 43101 policy and failure logging."""

from __future__ import annotations

from app.services.wechat import SendResult, WechatTransportError
from tests.support import (
    grant_quota,
    logs,
    make_job,
    make_service,
    quota_remaining,
    seed_member,
)

TEMPLATE = "tpl-signup-result-0001"


def test_busy_error_is_retried_three_times_then_failed(session_factory, wechat) -> None:
    seed_member(session_factory)
    grant_quota(session_factory, remaining=5, template_id=TEMPLATE)
    delays: list[float] = []
    wechat.responses = [SendResult(-1, "system busy")] * 4

    outcome = make_service(session_factory, wechat, sleeper=delays.append).dispatch(
        make_job("signup_result", dedupe_key="busy-1")
    )

    assert outcome.status == "failed"
    assert outcome.errcode == -1
    assert outcome.retry_count == 3
    assert len(wechat.calls) == 4
    assert delays == [0.5, 1.0, 2.0]

    row = logs(session_factory)[0]
    assert row.result == "failed"
    assert row.errcode == -1
    assert row.retry_count == 3
    assert row.failure_reason == "wechat_error"


def test_retry_stops_on_success(session_factory, wechat) -> None:
    seed_member(session_factory)
    grant_quota(session_factory, remaining=5, template_id=TEMPLATE)
    wechat.responses = [SendResult(45009, "api limit"), SendResult(-1, "busy"), SendResult(0, "ok")]

    outcome = make_service(session_factory, wechat).dispatch(
        make_job("signup_result", dedupe_key="busy-2")
    )

    assert outcome.status == "sent"
    assert outcome.retry_count == 2
    assert len(wechat.calls) == 3
    assert logs(session_factory)[0].result == "sent"


def test_43101_is_not_retried_and_clears_quota(session_factory, wechat) -> None:
    seed_member(session_factory)
    grant_quota(session_factory, remaining=5, template_id=TEMPLATE)
    wechat.responses = [SendResult(43101, "user refuse")]

    outcome = make_service(session_factory, wechat).dispatch(
        make_job("signup_result", dedupe_key="refused-1")
    )

    assert outcome.status == "failed"
    assert outcome.errcode == 43101
    assert outcome.retry_count == 0
    assert len(wechat.calls) == 1
    assert quota_remaining(session_factory, template_id=TEMPLATE) == 0

    row = logs(session_factory)[0]
    assert row.errcode == 43101
    assert row.retry_count == 0
    assert row.failure_reason == "user_refused_or_no_quota"


def test_43101_clears_quota_even_without_a_prior_row(session_factory, wechat) -> None:
    seed_member(session_factory)
    wechat.responses = [SendResult(43101, "user refuse")]

    make_service(session_factory, wechat).dispatch(
        make_job("signup_result", dedupe_key="refused-2")
    )

    assert quota_remaining(session_factory, template_id=TEMPLATE) is None


def test_non_busy_error_is_not_retried(session_factory, wechat) -> None:
    seed_member(session_factory)
    grant_quota(session_factory, remaining=5, template_id=TEMPLATE)
    wechat.responses = [SendResult(40003, "invalid openid")]

    outcome = make_service(session_factory, wechat).dispatch(
        make_job("signup_result", dedupe_key="bad-openid")
    )

    assert outcome.status == "failed"
    assert outcome.errcode == 40003
    assert outcome.retry_count == 0
    assert len(wechat.calls) == 1


def test_transport_error_is_retried_then_recorded(session_factory, wechat) -> None:
    seed_member(session_factory)
    grant_quota(session_factory, remaining=5, template_id=TEMPLATE)
    wechat.responses = [WechatTransportError("network down")] * 4

    outcome = make_service(session_factory, wechat).dispatch(
        make_job("signup_result", dedupe_key="transport-1")
    )

    assert outcome.status == "failed"
    assert outcome.errcode is None
    assert outcome.retry_count == 3
    assert outcome.reason == "transport_error"
    assert logs(session_factory)[0].failure_reason == "transport_error"
