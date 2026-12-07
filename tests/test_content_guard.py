"""Acceptance criterion 5: no phone number, email address or amount in payloads."""

from __future__ import annotations

import re

import pytest

from app.services.content_guard import policies, scan_message, scan_text
from app.templates.registry import SCENES, TemplateRegistry
from tests.support import (
    grant_quota,
    logs,
    make_job,
    make_service,
    sample_context,
    seed_member,
)

PHONE = re.compile(r"(?<![0-9])1[3-9][0-9]{9}(?![0-9])")
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
MONEY = re.compile(r"[¥￥]\s*[0-9]|[0-9]+\s*元|金额")
WECHAT = re.compile(r"微信号|wxid_", re.IGNORECASE)


def _rendered(scene: str):
    spec = next(item for item in SCENES if item.scene == scene)
    variant = next(iter(spec.variants)) if spec.variants else None
    registry = TemplateRegistry()
    return spec, registry.render(scene, sample_context(scene, variant), variant)


def _first_thing_source(spec):
    for field in spec.fields:
        if field.wtype == "thing" and field.source:
            return field.source
    raise AssertionError("scene has no free text thing field")


@pytest.mark.parametrize("scene", [item.scene for item in SCENES])
def test_sample_payload_has_no_personal_or_financial_content(scene: str) -> None:
    _spec, rendered = _rendered(scene)
    values = [*rendered.data.values(), rendered.page]

    for value in values:
        assert not PHONE.search(value), (scene, value)
        assert not EMAIL.search(value), (scene, value)
        assert not MONEY.search(value), (scene, value)
        assert not WECHAT.search(value), (scene, value)

    assert scan_message(rendered.data, rendered.page) == []


@pytest.mark.parametrize("scene", [item.scene for item in SCENES])
def test_dirty_free_text_is_rejected_and_never_sent(scene: str, session_factory, wechat) -> None:
    spec, _rendered_payload = _rendered(scene)
    context = sample_context(scene, next(iter(spec.variants)) if spec.variants else None)
    context[_first_thing_source(spec)] = "联系 13800138000 或 a@b.com，费用 199 元"

    seed_member(session_factory)
    grant_quota(session_factory, remaining=3, template_id="tpl-signup-result-0001")

    service = make_service(session_factory, wechat)
    job = make_job(scene, dedupe_key=f"dirty:{scene}", variant=next(iter(spec.variants)) if spec.variants else None, context=context)
    outcome = service.dispatch(job)

    assert outcome.status == "failed"
    assert outcome.reason is not None and outcome.reason.startswith("content_policy:")
    assert {"phone", "email", "money"} & set(outcome.reason.split(":")[1].split(","))
    assert wechat.calls == []
    assert len(logs(session_factory)) == 1
    assert logs(session_factory)[0].result == "failed"


def test_guard_detects_each_policy() -> None:
    assert scan_text("电话 13800138000") == ["phone"]
    assert scan_text("电话 138-0013-8000") == ["phone"]
    assert scan_text("邮箱 member@example.com") == ["email"]
    assert scan_text("微信号: member_001") == ["wechat_id"]
    assert scan_text("费用 199 元") == ["money"]
    assert scan_text("报价 ￥1,299") == ["money"]


def test_guard_accepts_ordinary_event_text() -> None:
    assert scan_text("2026年12月14日 09:30 会员空间三层多功能厅") == []
    assert scan_text("产业资源对接会（第3期）") == []
    assert scan_text("名额已释放，请及时确认") == []


def test_policies_are_deduplicated() -> None:
    violations = scan_message({"thing1": "13800138000", "thing2": "13900139000"}, "pages/x")
    assert policies(violations) == ["phone"]
