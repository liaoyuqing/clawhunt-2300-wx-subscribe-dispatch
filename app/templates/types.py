"""WeChat subscription message keyword type rules.

Reference rules implemented here (WeChat subscription message documentation):

* thing    up to 20 characters
* phrase   up to 5 characters (Chinese)
* name     up to 10 characters
* time     24 hour clock, rendered as "YYYY年M月D日 HH:mm"
* date     rendered as "YYYY年M月D日"
* number   up to 32 digits
* character_string up to 32 digits / letters / symbols

Every value is normalised first (newlines and repeated spaces collapse to one
space) and then clipped to the type limit. Clipping keeps the limit inclusive:
the ellipsis is counted inside the limit.
"""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

ELLIPSIS = "…"

CHAR_LIMITS: dict[str, int] = {
    "thing": 20,
    "phrase": 5,
    "name": 10,
    "character_string": 32,
}

CHARACTER_STRING_PATTERN = re.compile(r"^[0-9A-Za-z_.:-]+$")


class TemplateError(ValueError):
    """Raised when a context value cannot be rendered for a template field."""

    def __init__(self, code: str, field: str | None = None) -> None:
        self.code = code
        self.field = field
        super().__init__(f"{code}" + (f" (field={field})" if field else ""))


def normalise_text(value: Any) -> str:
    text = str(value)
    return " ".join(text.split())


def clip(text: str, limit: int) -> str:
    """Clip to at most limit characters, counting the ellipsis inside."""

    if len(text) <= limit:
        return text
    return text[: limit - 1] + ELLIPSIS


def as_datetime(value: Any) -> datetime:
    if isinstance(value, datetime):
        moment = value
    elif isinstance(value, str):
        raw = value.strip().replace("Z", "+00:00")
        try:
            moment = datetime.fromisoformat(raw)
        except ValueError as exc:  # pragma: no cover - defensive
            raise TemplateError("invalid_datetime") from exc
    else:
        raise TemplateError("invalid_datetime")
    if moment.tzinfo is None:
        raise TemplateError("naive_datetime")
    return moment


def format_time(value: Any, tz: ZoneInfo) -> str:
    local = as_datetime(value).astimezone(tz)
    return f"{local.year}年{local.month}月{local.day}日 {local.hour:02d}:{local.minute:02d}"


def format_date(value: Any, tz: ZoneInfo) -> str:
    local = as_datetime(value).astimezone(tz)
    return f"{local.year}年{local.month}月{local.day}日"


def format_number(value: Any) -> str:
    text = str(value).strip()
    if not text.isdigit():
        raise TemplateError("invalid_number")
    if len(text) > 32:
        raise TemplateError("number_too_long")
    return text


def format_character_string(value: Any) -> str:
    text = normalise_text(value)
    if not CHARACTER_STRING_PATTERN.match(text):
        raise TemplateError("invalid_character_string")
    return clip(text, CHAR_LIMITS["character_string"])


def format_value(wtype: str, value: Any, tz: ZoneInfo) -> str:
    """Render one WeChat keyword value according to its declared type."""

    if wtype == "time":
        return format_time(value, tz)
    if wtype == "date":
        return format_date(value, tz)
    if wtype == "number":
        return format_number(value)
    if wtype == "character_string":
        return format_character_string(value)

    limit = CHAR_LIMITS.get(wtype)
    if limit is None:
        raise TemplateError(f"unsupported_type:{wtype}")

    text = normalise_text(value)
    if not text:
        raise TemplateError("empty_value")
    return clip(text, limit)
