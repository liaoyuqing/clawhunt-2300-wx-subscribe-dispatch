"""Unit tests for the WeChat keyword type rules."""

from __future__ import annotations

from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import pytest

from app.templates.types import (
    TemplateError,
    clip,
    format_date,
    format_value,
    normalise_text,
)

TZ = ZoneInfo("Asia/Shanghai")


def test_thing_is_truncated_to_twenty_characters() -> None:
    text = "这是一个超过二十个字符的活动名称用于验证截断规则是否按预期生效"
    result = format_value("thing", text, TZ)
    assert len(result) == 20
    assert result.endswith("…")
    assert len(result) <= 20


def test_thing_keeps_short_text_unchanged() -> None:
    assert format_value("thing", "会员空间", TZ) == "会员空间"


def test_phrase_is_truncated_to_five_characters() -> None:
    result = format_value("phrase", "报名结果待确认", TZ)
    assert len(result) == 5
    assert result.endswith("…")


def test_name_is_truncated_to_ten_characters() -> None:
    result = format_value("name", "这是一个很长的会员称呼示例文本", TZ)
    assert len(result) == 10


def test_whitespace_is_normalised() -> None:
    assert normalise_text("  会员\n 空间\t活动  ") == "会员 空间 活动"


def test_time_uses_chinese_date_and_24_hour_clock() -> None:
    moment = datetime(2026, 3, 5, 1, 30, tzinfo=timezone.utc)
    assert format_value("time", moment, TZ) == "2026年3月5日 09:30"


def test_time_accepts_iso_string_with_zone() -> None:
    assert format_value("time", "2026-12-14T01:30:00Z", TZ) == "2026年12月14日 09:30"


def test_date_uses_chinese_format() -> None:
    moment = datetime(2026, 12, 5, 16, 0, tzinfo=timezone.utc)
    assert format_date(moment, TZ) == "2026年12月6日"


def test_naive_datetime_is_rejected() -> None:
    with pytest.raises(TemplateError) as error:
        format_value("time", datetime(2026, 12, 5, 9, 0), TZ)
    assert error.value.code == "naive_datetime"


def test_number_rejects_non_digits() -> None:
    with pytest.raises(TemplateError) as error:
        format_value("number", "12a3", TZ)
    assert error.value.code == "invalid_number"


def test_number_rejects_more_than_32_digits() -> None:
    with pytest.raises(TemplateError) as error:
        format_value("number", "1" * 33, TZ)
    assert error.value.code == "number_too_long"


def test_character_string_accepts_ids_and_clips() -> None:
    assert format_value("character_string", "DEA-2026-0009", TZ) == "DEA-2026-0009"
    assert len(format_value("character_string", "A" * 40, TZ)) == 32


def test_character_string_rejects_spaces() -> None:
    with pytest.raises(TemplateError) as error:
        format_value("character_string", "订单 001", TZ)
    assert error.value.code == "invalid_character_string"


def test_empty_value_is_rejected() -> None:
    with pytest.raises(TemplateError) as error:
        format_value("thing", "   ", TZ)
    assert error.value.code == "empty_value"


def test_unknown_type_is_rejected() -> None:
    with pytest.raises(TemplateError) as error:
        format_value("amount", "100", TZ)
    assert error.value.code.startswith("unsupported_type")


def test_clip_keeps_boundary_untouched() -> None:
    text = "一" * 20
    assert clip(text, 20) == text
