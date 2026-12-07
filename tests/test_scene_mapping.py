"""Acceptance criterion 1: one field mapping test per scene.

Every scene is rendered and every keyword is checked against the WeChat type
limit. Over long thing values must be truncated to at most 20 characters.
"""

from __future__ import annotations

import re

import pytest

from app.templates.registry import SCENES, TemplateRegistry
from tests.support import sample_context

TIME_PATTERN = re.compile(r"^[0-9]{4}年[0-9]{1,2}月[0-9]{1,2}日 [0-9]{2}:[0-9]{2}$")
DATE_PATTERN = re.compile(r"^[0-9]{4}年[0-9]{1,2}月[0-9]{1,2}日$")

LIMITS = {"thing": 20, "phrase": 5, "name": 10, "character_string": 32, "number": 32}


def _render(scene: str):
    spec = next(item for item in SCENES if item.scene == scene)
    variant = None
    if spec.variants:
        variant = next(iter(spec.variants))
    return spec, TemplateRegistry().render(scene, sample_context(scene, variant), variant)


@pytest.mark.parametrize("scene", [item.scene for item in SCENES])
def test_scene_fields_respect_wechat_type_rules(scene: str) -> None:
    spec, rendered = _render(scene)

    assert set(rendered.data) == {field.key for field in spec.fields}
    for field in spec.fields:
        value = rendered.data[field.key]
        assert value != ""
        if field.wtype == "thing":
            assert len(value) <= 20, (scene, field.key, value)
        elif field.wtype == "phrase":
            assert len(value) <= 5, (scene, field.key, value)
        elif field.wtype == "name":
            assert len(value) <= 10
        elif field.wtype == "time":
            assert TIME_PATTERN.match(value), (scene, field.key, value)
        elif field.wtype == "date":
            assert DATE_PATTERN.match(value)
        elif field.wtype == "character_string":
            assert re.match(r"^[0-9A-Za-z_.:-]{1,32}$", value), (scene, field.key, value)
        else:
            assert len(value) <= 32


@pytest.mark.parametrize("scene", [item.scene for item in SCENES])
def test_long_thing_values_are_truncated_to_twenty(scene: str) -> None:
    spec = next(item for item in SCENES if item.scene == scene)
    variant = next(iter(spec.variants)) if spec.variants else None
    context = sample_context(scene, variant)
    for field in spec.fields:
        if field.wtype == "thing" and field.source:
            context[field.source] = "超长活动名称" * 10
    rendered = TemplateRegistry().render(scene, context, variant)
    overrides = spec.variants.get(variant, {}) if variant else {}
    for field in spec.fields:
        if field.wtype == "thing":
            assert len(rendered.data[field.key]) <= 20
            if field.key not in overrides:
                assert rendered.data[field.key].endswith("…")


@pytest.mark.parametrize("scene", [item.scene for item in SCENES])
def test_scene_uses_its_own_template_id(scene: str) -> None:
    from app.templates.registry import template_id_for

    spec = next(item for item in SCENES if item.scene == scene)
    assert template_id_for(scene) is not None
    assert spec.env_var.startswith("WX_TPL_")
