"""Last line of defence for message content.

The registry only maps whitelisted context keys, so message bodies are built
from controlled vocabularies. This guard still scans every rendered value
before the payload is sent or logged, because a free text field (an event
title, a reply excerpt) can accidentally carry a phone number, an email
address, a WeChat id or an amount. A violation fails the send instead of
leaking personal data.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Iterable, Mapping

PHONE_PATTERN = re.compile(r"(?<![0-9])1[3-9][0-9]{9}(?![0-9])")
PHONE_SEPARATED_PATTERN = re.compile(
    r"(?<![0-9])1[3-9][0-9][-\s][0-9]{4}[-\s][0-9]{4}(?![0-9])"
)
EMAIL_PATTERN = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
WECHAT_ID_PATTERN = re.compile(r"(微信号|wxid_[0-9A-Za-z_-]+|wechat\s*id)", re.IGNORECASE)
MONEY_PATTERN = re.compile(
    r"[¥￥]\s*[0-9]|[0-9]+(?:\.[0-9]{1,2})?\s*元|金额\s*[:：]?\s*[0-9]|"
    r"价格\s*[:：]?\s*[0-9]|费用\s*[:：]?\s*[0-9]"
)

RULES: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("phone", PHONE_PATTERN),
    ("phone", PHONE_SEPARATED_PATTERN),
    ("email", EMAIL_PATTERN),
    ("wechat_id", WECHAT_ID_PATTERN),
    ("money", MONEY_PATTERN),
)


@dataclass(frozen=True, slots=True)
class Violation:
    field: str
    policy: str


def scan_text(text: str) -> list[str]:
    return [policy for policy, pattern in RULES if pattern.search(text)]


def scan_values(values: Mapping[str, str]) -> list[Violation]:
    violations: list[Violation] = []
    for field_name, value in values.items():
        for policy in scan_text(str(value)):
            violations.append(Violation(field=field_name, policy=policy))
    return violations


def scan_message(data: Mapping[str, str], page: str) -> list[Violation]:
    return scan_values({**dict(data), "page": page})


def policies(violations: Iterable[Violation]) -> list[str]:
    seen: list[str] = []
    for violation in violations:
        if violation.policy not in seen:
            seen.append(violation.policy)
    return seen
