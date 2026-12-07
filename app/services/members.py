"""Member channel directory.

Resolving a platform member to a Mini Program openid is owned by the member
domain. The port keeps the dispatcher independent; the bundled SQL adapter
reads member_channels and can be replaced by an API adapter.
"""

from __future__ import annotations

import uuid
from typing import Protocol

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import MemberChannel

WECHAT_MINIPROGRAM = "wechat_miniprogram"


class MemberDirectoryPort(Protocol):
    def openid_for(
        self, session: Session, *, org_id: uuid.UUID, member_id: uuid.UUID
    ) -> str | None: ...


class SqlMemberDirectory:
    def openid_for(
        self, session: Session, *, org_id: uuid.UUID, member_id: uuid.UUID
    ) -> str | None:
        statement = select(MemberChannel.external_id).where(
            MemberChannel.org_id == org_id,
            MemberChannel.member_id == member_id,
            MemberChannel.channel == WECHAT_MINIPROGRAM,
            MemberChannel.deleted_at.is_(None),
        )
        return session.execute(statement).scalar_one_or_none()
