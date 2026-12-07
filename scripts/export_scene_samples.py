"""Export deterministic payload samples for the nine subscription scenes.

This script is intentionally offline: it imports the template registry and the
keyword formatting rules only, never opens a database or Redis connection, and
uses fixed inputs so the output is byte for byte reproducible.

Run from the repository root:

    python scripts/export_scene_samples.py

Output: docs/evidence/scene-samples.json
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from app.templates.registry import SCENES, TemplateRegistry  # noqa: E402
from app.templates.types import CHAR_LIMITS  # noqa: E402

# Demo template ids: the registry only reads them through the environment, so
# the samples stay independent from any real WeChat account.
DEMO_ENV = {spec.env_var: f"demo-template-{spec.scene}" for spec in SCENES}

# Fixed, entirely fictional inputs. The first title is longer than 20
# characters on purpose, to show the thing truncation rule.
CONTEXTS: dict[str, tuple[str | None, dict[str, object]]] = {
    "signup_result": (
        None,
        {
            "event_ref": "EV-2026-0918",
            "event_title": "2026 秋季产品设计与增长闭门交流会（上海站）",
            "signup_status": "confirmed",
            "starts_at": "2026-09-18T19:30:00+08:00",
            "location": "上海 · 静安设计中心 3F",
        },
    ),
    "review_result": (
        None,
        {
            "event_ref": "EV-2026-0918",
            "event_title": "2026 秋季产品设计与增长闭门交流会（上海站）",
            "decision": "approved",
            "note": "材料齐全，已通过审核",
            "reviewed_at": "2026-09-10T14:05:00+08:00",
        },
    ),
    "waitlist_result": (
        "promoted",
        {
            "event_ref": "EV-2026-0918",
            "event_title": "2026 秋季闭门交流会",
            "starts_at": "2026-09-18T19:30:00+08:00",
        },
    ),
    "event_reminder": (
        "24h",
        {
            "event_ref": "EV-2026-0918",
            "event_title": "2026 秋季闭门交流会",
            "starts_at": "2026-09-18T19:30:00+08:00",
            "location": "上海 · 静安设计中心 3F",
        },
    ),
    "survey_invite": (
        None,
        {
            "survey_ref": "SV-2026-082",
            "survey_title": "闭门会现场体验问卷",
            "event_title": "2026 秋季闭门交流会",
            "closes_at": "2026-09-25T23:59:00+08:00",
            "instruction": "约 3 分钟，匿名填写",
        },
    ),
    "handoff_replied": (
        None,
        {
            "ticket_ref": "TK-2026-0451",
            "subject": "关于活动签到时间的咨询",
            "reply_excerpt": "签到将于 18:30 开放，请携带报名凭证",
            "replied_at": "2026-09-15T10:20:00+08:00",
        },
    ),
    "butler_reply": (
        None,
        {
            "thread_ref": "BT-2026-0117",
            "service_title": "行程与接送安排",
            "reply_excerpt": "已为您预留 18:00 的接送车辆",
            "replied_at": "2026-09-16T09:10:00+08:00",
        },
    ),
    "post_review": (
        None,
        {
            "post_ref": "PS-2026-0338",
            "post_title": "第一次参加闭门会的三个收获",
            "decision": "rejected",
            "reason": "含未公开的活动信息，请调整后重试",
            "reviewed_at": "2026-09-12T16:40:00+08:00",
        },
    ),
    "deactivation_progress": (
        None,
        {
            "request_ref": "DA-2026-0009",
            "stage": "reviewing",
            "note": "预计 2 个工作日内完成",
            "updated_at": "2026-09-20T11:00:00+08:00",
        },
    ),
}

EVENTS: dict[str, str] = {
    "signup_result": "signup.created",
    "review_result": "signup.reviewed",
    "waitlist_result": "signup.promoted / waitlist.expired",
    "event_reminder": "event starts in 24h / 2h (scheduler window)",
    "survey_invite": "survey.opened",
    "handoff_replied": "support.replied",
    "butler_reply": "butler.reply_ready",
    "post_review": "post.rejected",
    "deactivation_progress": "deactivation.progress",
}


def build_samples() -> dict[str, object]:
    registry = TemplateRegistry(env=DEMO_ENV)
    samples: list[dict[str, object]] = []
    for spec in SCENES:
        variant, context = CONTEXTS[spec.scene]
        message = registry.render(spec.scene, context, variant)
        keywords = []
        for field in spec.fields:
            value = message.data[field.key]
            limit = CHAR_LIMITS.get(field.wtype)
            keywords.append(
                {
                    "key": field.key,
                    "type": field.wtype,
                    "label": field.label,
                    "value": value,
                    "limit": limit,
                    "within_limit": limit is None or len(value) <= limit,
                }
            )
        samples.append(
            {
                "scene": spec.scene,
                "label": spec.label,
                "event": EVENTS[spec.scene],
                "variant": message.variant,
                "env_var": spec.env_var,
                "template_id": message.template_id,
                "page": message.page,
                "keywords": keywords,
            }
        )
    return {
        "source": "scripts/export_scene_samples.py",
        "offline": True,
        "uses_database": False,
        "timezone": "Asia/Shanghai",
        "note": "Demo template ids and fictional data; no PG or Redis connection is opened.",
        "scenes": samples,
    }


def main() -> int:
    payload = build_samples()
    out = REPO_ROOT / "docs" / "evidence" / "scene-samples.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=False) + "\n", encoding="utf-8")
    print(f"wrote {out.relative_to(REPO_ROOT)} with {len(payload['scenes'])} scene samples")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
