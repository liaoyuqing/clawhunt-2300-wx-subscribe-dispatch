"""The offline scene sample export is complete, deterministic and stays offline."""

from __future__ import annotations

import importlib.util
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "export_scene_samples.py"
EXPECTED = {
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


def _load():
    spec = importlib.util.spec_from_file_location("export_scene_samples", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_scene_samples_are_complete_deterministic_and_offline():
    module = _load()
    first = module.build_samples()
    second = module.build_samples()

    assert first == second
    assert first["uses_database"] is False
    assert first["offline"] is True

    scenes = first["scenes"]
    assert len(scenes) == 9
    assert {item["scene"] for item in scenes} == EXPECTED

    for item in scenes:
        assert item["page"].startswith("pages/")
        assert item["template_id"].startswith("demo-template-")
        assert item["keywords"]
        for keyword in item["keywords"]:
            assert keyword["within_limit"] is True
            limit = keyword["limit"]
            if limit is not None:
                assert len(keyword["value"]) <= limit
