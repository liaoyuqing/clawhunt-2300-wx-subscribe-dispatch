"""Code level template registry for the nine subscription message scenes.

Template ids are never stored here: each scene names the environment variable
that holds its id (for example WX_TPL_SIGNUP_RESULT), and the dispatcher
resolves the id from the process environment at send time.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from dataclasses import dataclass, field
from typing import Any, Mapping
from zoneinfo import ZoneInfo

from app.templates.types import TemplateError, format_value

PAGE_PATTERN = re.compile(r"^pages/[A-Za-z0-9_/.-]+(\?[A-Za-z0-9_=&%.-]+)?$")


@dataclass(frozen=True, slots=True)
class FieldSpec:
    key: str
    wtype: str
    label: str
    source: str | None = None
    choices: Mapping[str, str] | None = None
    literal: str | None = None


@dataclass(frozen=True, slots=True)
class SceneSpec:
    scene: str
    label: str
    env_var: str
    page_template: str
    fields: tuple[FieldSpec, ...]
    variants: Mapping[str, Mapping[str, str]] = field(default_factory=dict)
    variant_required: bool = False


@dataclass(frozen=True, slots=True)
class RenderedMessage:
    scene: str
    variant: str | None
    env_var: str
    template_id: str | None
    page: str
    data: Mapping[str, str]

    def digest(self) -> str:
        canonical = json.dumps(
            {
                "scene": self.scene,
                "variant": self.variant,
                "template_id": self.template_id,
                "page": self.page,
                "data": dict(self.data),
            },
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


# -- the nine scenes -------------------------------------------------------

SIGNUP_RESULT = SceneSpec(
    scene="signup_result",
    label="报名结果",
    env_var="WX_TPL_SIGNUP_RESULT",
    page_template="pages/events/detail?event_id={event_ref}",
    fields=(
        FieldSpec(key="thing1", wtype="thing", label="活动名称", source="event_title"),
        FieldSpec(
            key="phrase2",
            wtype="phrase",
            label="报名结果",
            source="signup_status",
            choices={"confirmed": "报名成功", "declined": "报名失败"},
        ),
        FieldSpec(key="time3", wtype="time", label="活动时间", source="starts_at"),
        FieldSpec(key="thing4", wtype="thing", label="活动地点", source="location"),
    ),
)

REVIEW_RESULT = SceneSpec(
    scene="review_result",
    label="闭门会审核结果",
    env_var="WX_TPL_REVIEW_RESULT",
    page_template="pages/events/detail?event_id={event_ref}",
    fields=(
        FieldSpec(key="thing1", wtype="thing", label="活动名称", source="event_title"),
        FieldSpec(
            key="phrase2",
            wtype="phrase",
            label="审核结果",
            source="decision",
            choices={"approved": "审核通过", "rejected": "未通过"},
        ),
        FieldSpec(key="thing3", wtype="thing", label="审核说明", source="note"),
        FieldSpec(key="time4", wtype="time", label="通知时间", source="reviewed_at"),
    ),
)

WAITLIST_RESULT = SceneSpec(
    scene="waitlist_result",
    label="候补结果",
    env_var="WX_TPL_WAITLIST_RESULT",
    page_template="pages/events/detail?event_id={event_ref}",
    fields=(
        FieldSpec(key="thing1", wtype="thing", label="活动名称", source="event_title"),
        FieldSpec(key="phrase2", wtype="phrase", label="候补结果", source="waitlist_status"),
        FieldSpec(key="thing3", wtype="thing", label="后续安排", source="follow_up"),
        FieldSpec(key="time4", wtype="time", label="活动时间", source="starts_at"),
    ),
    variants={
        "promoted": {"phrase2": "候补成功", "thing3": "名额已释放，请及时确认"},
        "expired": {"phrase2": "未能递补", "thing3": "名额已满，欢迎关注后续活动"},
    },
    variant_required=True,
)

EVENT_REMINDER = SceneSpec(
    scene="event_reminder",
    label="活动开始提醒",
    env_var="WX_TPL_EVENT_REMINDER",
    page_template="pages/events/detail?event_id={event_ref}",
    fields=(
        FieldSpec(key="thing1", wtype="thing", label="活动名称", source="event_title"),
        FieldSpec(key="time2", wtype="time", label="开始时间", source="starts_at"),
        FieldSpec(key="thing3", wtype="thing", label="提醒说明", source="reminder_text"),
        FieldSpec(key="thing4", wtype="thing", label="活动地点", source="location"),
    ),
    variants={
        "24h": {"thing3": "活动将在24小时后开始"},
        "2h": {"thing3": "活动将在2小时后开始"},
    },
    variant_required=True,
)

SURVEY_INVITE = SceneSpec(
    scene="survey_invite",
    label="问卷邀请",
    env_var="WX_TPL_SURVEY_INVITE",
    page_template="pages/surveys/fill?survey_id={survey_ref}",
    fields=(
        FieldSpec(key="thing1", wtype="thing", label="问卷名称", source="survey_title"),
        FieldSpec(key="thing2", wtype="thing", label="所属活动", source="event_title"),
        FieldSpec(key="time3", wtype="time", label="截止时间", source="closes_at"),
        FieldSpec(key="thing4", wtype="thing", label="填写说明", source="instruction"),
    ),
)

HANDOFF_REPLIED = SceneSpec(
    scene="handoff_replied",
    label="人工回复",
    env_var="WX_TPL_HANDOFF_REPLIED",
    page_template="pages/support/ticket?ticket_id={ticket_ref}",
    fields=(
        FieldSpec(key="thing1", wtype="thing", label="咨询主题", source="subject"),
        FieldSpec(key="thing2", wtype="thing", label="回复摘要", source="reply_excerpt"),
        FieldSpec(key="time3", wtype="time", label="回复时间", source="replied_at"),
        FieldSpec(key="phrase4", wtype="phrase", label="处理状态", literal="已回复"),
    ),
)

BUTLER_REPLY = SceneSpec(
    scene="butler_reply",
    label="管家回复",
    env_var="WX_TPL_BUTLER_REPLY",
    page_template="pages/butler/thread?thread_id={thread_ref}",
    fields=(
        FieldSpec(key="thing1", wtype="thing", label="服务事项", source="service_title"),
        FieldSpec(key="thing2", wtype="thing", label="管家回复", source="reply_excerpt"),
        FieldSpec(key="time3", wtype="time", label="回复时间", source="replied_at"),
    ),
)

POST_REVIEW = SceneSpec(
    scene="post_review",
    label="动态审核结果",
    env_var="WX_TPL_POST_REVIEW",
    page_template="pages/community/post?post_id={post_ref}",
    fields=(
        FieldSpec(key="thing1", wtype="thing", label="动态标题", source="post_title"),
        FieldSpec(
            key="phrase2",
            wtype="phrase",
            label="审核结果",
            source="decision",
            choices={"approved": "已通过", "rejected": "未通过"},
        ),
        FieldSpec(key="thing3", wtype="thing", label="处理说明", source="reason"),
        FieldSpec(key="time4", wtype="time", label="审核时间", source="reviewed_at"),
    ),
)

DEACTIVATION_PROGRESS = SceneSpec(
    scene="deactivation_progress",
    label="注销进度",
    env_var="WX_TPL_DEACTIVATION_PROGRESS",
    page_template="pages/account/deactivation?request_id={request_ref}",
    fields=(
        FieldSpec(
            key="character_string1",
            wtype="character_string",
            label="申请单号",
            source="request_ref",
        ),
        FieldSpec(
            key="phrase2",
            wtype="phrase",
            label="当前进度",
            source="stage",
            choices={
                "submitted": "已提交",
                "reviewing": "审核中",
                "completed": "已完成",
            },
        ),
        FieldSpec(key="thing3", wtype="thing", label="进度说明", source="note"),
        FieldSpec(key="time4", wtype="time", label="更新时间", source="updated_at"),
    ),
)

SCENES: tuple[SceneSpec, ...] = (
    SIGNUP_RESULT,
    REVIEW_RESULT,
    WAITLIST_RESULT,
    EVENT_REMINDER,
    SURVEY_INVITE,
    HANDOFF_REPLIED,
    BUTLER_REPLY,
    POST_REVIEW,
    DEACTIVATION_PROGRESS,
)

SCENE_CODES: tuple[str, ...] = tuple(scene.scene for scene in SCENES)
SCENE_BY_CODE: dict[str, SceneSpec] = {scene.scene: scene for scene in SCENES}


def template_id_for(scene: str, env: Mapping[str, str] | None = None) -> str | None:
    """Resolve the WeChat template id for a scene from the environment."""

    source = os.environ if env is None else env
    spec = SCENE_BY_CODE.get(scene)
    if spec is None:
        raise KeyError(scene)
    value = (source.get(spec.env_var) or "").strip()
    return value or None


class TemplateRegistry:
    """Renders a scene into the payload accepted by subscribeMessage.send."""

    def __init__(
        self,
        scenes: tuple[SceneSpec, ...] = SCENES,
        env: Mapping[str, str] | None = None,
        timezone: ZoneInfo | None = None,
    ) -> None:
        self._scenes = {scene.scene: scene for scene in scenes}
        self._env = env
        self._tz = timezone or ZoneInfo("Asia/Shanghai")

    @property
    def scenes(self) -> tuple[SceneSpec, ...]:
        return tuple(self._scenes.values())

    def get(self, scene: str) -> SceneSpec:
        try:
            return self._scenes[scene]
        except KeyError as exc:
            raise TemplateError(f"unknown_scene:{scene}") from exc

    def template_id(self, scene: str) -> str | None:
        source = os.environ if self._env is None else self._env
        spec = self.get(scene)
        value = (source.get(spec.env_var) or "").strip()
        return value or None

    def render(
        self,
        scene: str,
        context: Mapping[str, Any],
        variant: str | None = None,
    ) -> RenderedMessage:
        spec = self.get(scene)

        if spec.variants:
            if variant is None and spec.variant_required:
                raise TemplateError("variant_required")
            if variant is not None and variant not in spec.variants:
                raise TemplateError(f"unknown_variant:{variant}")
        elif variant is not None:
            raise TemplateError(f"unexpected_variant:{variant}")

        overrides = spec.variants.get(variant, {}) if variant else {}

        data: dict[str, str] = {}
        for spec_field in spec.fields:
            try:
                raw: Any
                if spec_field.key in overrides:
                    raw = overrides[spec_field.key]
                elif spec_field.literal is not None:
                    raw = spec_field.literal
                elif spec_field.choices is not None:
                    key = context.get(spec_field.source or "")
                    if key not in spec_field.choices:
                        raise TemplateError("invalid_choice", spec_field.key)
                    raw = spec_field.choices[key]
                else:
                    if spec_field.source is None:
                        raise TemplateError("missing_source", spec_field.key)
                    if spec_field.source not in context:
                        raise TemplateError("missing_source", spec_field.key)
                    raw = context[spec_field.source]
                data[spec_field.key] = format_value(spec_field.wtype, raw, self._tz)
            except TemplateError as exc:
                raise TemplateError(exc.code, exc.field or spec_field.key) from exc

        try:
            page = spec.page_template.format(**context)
        except KeyError as exc:
            raise TemplateError(f"missing_page_value:{exc.args[0]}") from exc
        if not PAGE_PATTERN.match(page) or len(page) > 128:
            raise TemplateError("invalid_page")

        return RenderedMessage(
            scene=scene,
            variant=variant,
            env_var=spec.env_var,
            template_id=self.template_id(scene),
            page=page,
            data=data,
        )