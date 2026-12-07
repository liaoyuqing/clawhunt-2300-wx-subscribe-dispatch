"""Unit tests for the template registry itself."""

from __future__ import annotations

import pytest

from app.templates.registry import (
    SCENE_CODES,
    SCENES,
    TemplateError,
    TemplateRegistry,
    template_id_for,
)
from tests.support import sample_context

TEMPLATE_ENV = {
    "signup_result": ("WX_TPL_SIGNUP_RESULT", "tpl-signup-result-0001"),
    "review_result": ("WX_TPL_REVIEW_RESULT", "tpl-review-result-0002"),
    "waitlist_result": ("WX_TPL_WAITLIST_RESULT", "tpl-waitlist-result-0003"),
    "event_reminder": ("WX_TPL_EVENT_REMINDER", "tpl-event-reminder-0004"),
    "survey_invite": ("WX_TPL_SURVEY_INVITE", "tpl-survey-invite-0005"),
    "handoff_replied": ("WX_TPL_HANDOFF_REPLIED", "tpl-handoff-replied-0006"),
    "butler_reply": ("WX_TPL_BUTLER_REPLY", "tpl-butler-reply-0007"),
    "post_review": ("WX_TPL_POST_REVIEW", "tpl-post-review-0008"),
    "deactivation_progress": ("WX_TPL_DEACTIVATION_PROGRESS", "tpl-deactivation-progress-0009"),
}


def test_registry_contains_exactly_nine_scenes() -> None:
    assert len(SCENES) == 9
    assert len(set(SCENE_CODES)) == 9
    assert SCENE_CODES == tuple(TEMPLATE_ENV)


def test_every_scene_has_a_unique_template_environment_variable() -> None:
    env_names = [scene.env_var for scene in SCENES]
    assert len(set(env_names)) == 9
    for scene, (env_var, _value) in TEMPLATE_ENV.items():
        assert dict((s.scene, s.env_var) for s in SCENES)[scene] == env_var


def test_template_id_is_read_from_environment() -> None:
    env = {"WX_TPL_SIGNUP_RESULT": "tpl-from-env"}
    assert template_id_for("signup_result", env) == "tpl-from-env"
    assert template_id_for("review_result", env) is None
    assert TemplateRegistry(env=env).template_id("signup_result") == "tpl-from-env"


def test_waitlist_variants_carry_distinct_phrases() -> None:
    registry = TemplateRegistry()
    promoted = registry.render("waitlist_result", sample_context("waitlist_result", "promoted"), "promoted")
    expired = registry.render("waitlist_result", sample_context("waitlist_result", "expired"), "expired")
    assert promoted.data["phrase2"] == "候补成功"
    assert expired.data["phrase2"] == "未能递补"
    assert promoted.data["phrase2"] != expired.data["phrase2"]


def test_event_reminder_variants_describe_the_window() -> None:
    registry = TemplateRegistry()
    soon = registry.render("event_reminder", sample_context("event_reminder", "2h"), "2h")
    day = registry.render("event_reminder", sample_context("event_reminder", "24h"), "24h")
    assert soon.data["thing3"] == "活动将在2小时后开始"
    assert day.data["thing3"] == "活动将在24小时后开始"


def test_variant_is_required_for_waitlist() -> None:
    with pytest.raises(TemplateError) as error:
        TemplateRegistry().render("waitlist_result", sample_context("waitlist_result"))
    assert error.value.code == "variant_required"


def test_unknown_variant_is_rejected() -> None:
    with pytest.raises(TemplateError) as error:
        TemplateRegistry().render(
            "event_reminder", sample_context("event_reminder", "2h"), "48h"
        )
    assert error.value.code == "unknown_variant:48h"


def test_literal_phrase_is_used_for_handoff_reply() -> None:
    rendered = TemplateRegistry().render(
        "handoff_replied", sample_context("handoff_replied")
    )
    assert rendered.data["phrase4"] == "已回复"


def test_invalid_choice_is_rejected_without_echoing_the_value() -> None:
    context = sample_context("signup_result")
    context["signup_status"] = "maybe"
    with pytest.raises(TemplateError) as error:
        TemplateRegistry().render("signup_result", context)
    assert error.value.code == "invalid_choice"


def test_invalid_page_is_rejected() -> None:
    context = sample_context("signup_result")
    context["event_ref"] = "bad page ref"
    with pytest.raises(TemplateError) as error:
        TemplateRegistry().render("signup_result", context)
    assert error.value.code == "invalid_page"


def test_unknown_scene_is_rejected() -> None:
    with pytest.raises(TemplateError) as error:
        TemplateRegistry().render("not_a_scene", {})
    assert error.value.code.startswith("unknown_scene")


def test_digest_is_stable_and_changes_with_payload() -> None:
    registry = TemplateRegistry()
    first = registry.render("signup_result", sample_context("signup_result"))
    second = registry.render("signup_result", sample_context("signup_result"))
    assert first.digest() == second.digest()
    assert len(first.digest()) == 64

    changed_context = sample_context("signup_result")
    changed_context["location"] = "另一个会场"
    changed = registry.render("signup_result", changed_context)
    assert changed.digest() != first.digest()


def test_page_points_at_the_scene_page() -> None:
    registry = TemplateRegistry()
    assert registry.render("signup_result", sample_context("signup_result")).page.startswith("pages/events/detail")
    assert registry.render("survey_invite", sample_context("survey_invite")).page.startswith("pages/surveys/fill")
    assert registry.render("butler_reply", sample_context("butler_reply")).page.startswith("pages/butler/thread")
    assert registry.render("post_review", sample_context("post_review")).page.startswith("pages/community/post")
    assert registry.render("deactivation_progress", sample_context("deactivation_progress")).page.startswith("pages/account/deactivation")
    assert registry.render("handoff_replied", sample_context("handoff_replied")).page.startswith("pages/support/ticket")
