"""HTTP API: event ingestion, reminder scan, log lookup and template catalogue."""

from __future__ import annotations

import dataclasses
import uuid
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from app.container import build_container
from app.main import create_app
from app.services.clock import FixedClock
from app.templates.registry import template_id_for
from tests.support import (
    MEMBER_ID,
    NOW,
    add_reminder_source,
    grant_quota,
    make_job,
    make_service,
    seed_member,
)


@pytest.fixture()
def client(session_factory, settings, wechat, engine):
    container = build_container(
        settings,
        wechat_client=wechat,
        clock=FixedClock(NOW),
        sleeper=lambda _delay: None,
        engine=engine,
    )
    app = create_app(settings, container)
    with TestClient(app) as test_client:
        yield test_client


def _event_payload(event_id: str = "evt-api-1") -> dict:
    return {
        "id": event_id,
        "type": "signup.created",
        "org_id": str(uuid.UUID("11111111-1111-4111-8111-111111111111")),
        "site_id": str(uuid.UUID("22222222-2222-4222-8222-222222222222")),
        "occurred_at": NOW.isoformat(),
        "data": {
            "member_id": str(MEMBER_ID),
            "event_ref": "EVT-2026-0001",
            "event_title": "产业资源对接会（第3期）",
            "signup_status": "confirmed",
            "starts_at": (NOW + timedelta(days=3)).isoformat(),
            "location": "会员空间三层多功能厅",
        },
    }


def test_health_and_readiness(client) -> None:
    assert client.get("/api/v1/healthz").json() == {"status": "ok"}
    assert client.get("/api/v1/readyz").status_code == 200


def test_event_ingestion_returns_outcome(client, session_factory, wechat) -> None:
    seed_member(session_factory)
    grant_quota(session_factory, remaining=2, template_id=template_id_for("signup_result"))

    response = client.post("/api/v1/internal/events", json=_event_payload())

    assert response.status_code == 200
    body = response.json()
    assert body["accepted"] == 1
    assert body["outcomes"][0]["status"] == "sent"
    assert len(wechat.calls) == 1


def test_duplicate_event_ingestion_reports_duplicate(client, session_factory) -> None:
    seed_member(session_factory)
    grant_quota(session_factory, remaining=2, template_id=template_id_for("signup_result"))

    client.post("/api/v1/internal/events", json=_event_payload("evt-api-dup"))
    second = client.post("/api/v1/internal/events", json=_event_payload("evt-api-dup"))

    assert second.status_code == 200
    assert second.json()["outcomes"][0]["status"] == "duplicate"


def test_invalid_event_returns_422(client) -> None:
    payload = _event_payload()
    payload["data"] = {"event_ref": "EVT-1"}
    response = client.post("/api/v1/internal/events", json=payload)
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "invalid_event_data"


def test_unsupported_event_is_accepted_and_ignored(client) -> None:
    payload = _event_payload("evt-api-unknown")
    payload["type"] = "member.renamed"
    response = client.post("/api/v1/internal/events", json=payload)
    assert response.status_code == 200
    assert response.json()["outcomes"][0]["status"] == "ignored"


def test_reminder_scan_endpoint(client, session_factory, wechat) -> None:
    seed_member(session_factory)
    grant_quota(session_factory, remaining=2, template_id=template_id_for("event_reminder"))
    add_reminder_source(
        session_factory,
        event_id="EVT-API-REM",
        starts_at=NOW + timedelta(hours=24, minutes=2),
    )

    response = client.post("/api/v1/internal/reminders/scan", json={"now": NOW.isoformat()})

    assert response.status_code == 200
    assert response.json()["outcomes"][0]["status"] == "sent"
    assert len(wechat.calls) == 1


def test_failed_send_is_queryable_with_reason(client, session_factory, wechat) -> None:
    seed_member(session_factory)
    grant_quota(session_factory, remaining=5, template_id=template_id_for("signup_result"))
    service = make_service(session_factory, wechat)
    from app.services.wechat import SendResult

    wechat.responses = [SendResult(43101, "user refuse")]
    service.dispatch(make_job("signup_result", dedupe_key="evt-api-failed"))

    response = client.get("/api/v1/subscribe-logs", params={"result": "failed"})

    assert response.status_code == 200
    body = response.json()
    assert body["count"] == 1
    assert body["items"][0]["errcode"] == 43101
    assert body["items"][0]["failure_reason"] == "user_refused_or_no_quota"
    assert body["items"][0]["retry_count"] == 0


def test_logs_can_be_filtered_by_member_and_scene(client, session_factory, wechat) -> None:
    seed_member(session_factory)
    grant_quota(session_factory, remaining=0, template_id=template_id_for("signup_result"))
    make_service(session_factory, wechat).dispatch(
        make_job("signup_result", dedupe_key="evt-api-skip")
    )

    by_scene = client.get("/api/v1/subscribe-logs", params={"scene": "signup_result"})
    by_other_scene = client.get("/api/v1/subscribe-logs", params={"scene": "post_review"})
    by_member = client.get("/api/v1/subscribe-logs", params={"member_id": str(MEMBER_ID)})

    assert by_scene.json()["count"] == 1
    assert by_other_scene.json()["count"] == 0
    assert by_member.json()["count"] == 1
    assert by_scene.json()["items"][0]["result"] == "skipped_no_quota"


def test_template_catalogue_lists_nine_scenes(client) -> None:
    response = client.get("/api/v1/templates")
    body = response.json()
    assert response.status_code == 200
    assert body["count"] == 9
    assert {item["scene"] for item in body["items"]} == {
        "signup_result",
        "review_result",
        "waitlist_result",
        "event_reminder",
        "survey_invite",
        "handoff_replied",
        "butler_reply",
        "post_review",
        "deactivation_progress",
    }
    assert all(item["configured"] for item in body["items"])
    assert all(item["fields"] for item in body["items"])


def test_internal_token_is_enforced(session_factory, settings, wechat, engine) -> None:
    protected = dataclasses.replace(settings, internal_api_token="unit-test-token")
    container = build_container(
        protected,
        wechat_client=wechat,
        clock=FixedClock(NOW),
        sleeper=lambda _delay: None,
        engine=engine,
    )
    app = create_app(protected, container)
    with TestClient(app) as test_client:
        denied = test_client.post("/api/v1/internal/events", json=_event_payload("evt-auth-1"))
        allowed = test_client.post(
            "/api/v1/internal/events",
            json=_event_payload("evt-auth-2"),
            headers={"X-Internal-Token": "unit-test-token"},
        )

    assert denied.status_code == 401
    assert allowed.status_code == 200
