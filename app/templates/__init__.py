"""Template registry: scene definitions, WeChat type rules and rendering."""

from app.templates.registry import (
    SCENE_CODES,
    SCENES,
    RenderedMessage,
    SceneSpec,
    TemplateError,
    TemplateRegistry,
    format_value,
    template_id_for,
)

__all__ = [
    "SCENES",
    "SCENE_CODES",
    "RenderedMessage",
    "SceneSpec",
    "TemplateError",
    "TemplateRegistry",
    "format_value",
    "template_id_for",
]
