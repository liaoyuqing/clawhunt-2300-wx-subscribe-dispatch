"""Subscription quota contract and the local PostgreSQL implementation.

The subscription authorisation domain (another work order) owns the real
quota. The dispatcher depends only on this small contract:

* consume() atomically takes one unit and returns False when none is left.
* reset() clears the remaining count for one template after errcode 43101.

Swapping in a client for that domain service only requires a new class with
the same two methods.
"""

from __future__ import annotations

import uuid
from typing import Protocol

from sqlalchemy import update
from sqlalchemy.orm import Session

from app.models import SubscribeQuota


class QuotaPort(Protocol):
    def consume(
        self, session: Session, *, org_id: uuid.UUID, member_id: uuid.UUID, template_id: str
    ) -> bool: ...

    def reset(
        self, session: Session, *, org_id: uuid.UUID, member_id: uuid.UUID, template_id: str
    ) -> None: ...

    def grant(
        self,
        session: Session,
        *,
        org_id: uuid.UUID,
        member_id: uuid.UUID,
        template_id: str,
        remaining: int,
    ) -> None: ...


class SqlQuotaStore:
    """Atomic decrement against subscribe_quotas."""

    def consume(
        self, session: Session, *, org_id: uuid.UUID, member_id: uuid.UUID, template_id: str
    ) -> bool:
        statement = (
            update(SubscribeQuota)
            .where(
                SubscribeQuota.org_id == org_id,
                SubscribeQuota.member_id == member_id,
                SubscribeQuota.template_id == template_id,
                SubscribeQuota.deleted_at.is_(None),
                SubscribeQuota.remaining > 0,
            )
            .values(remaining=SubscribeQuota.remaining - 1)
            .returning(SubscribeQuota.id)
        )
        return session.execute(statement).scalar_one_or_none() is not None

    def reset(
        self, session: Session, *, org_id: uuid.UUID, member_id: uuid.UUID, template_id: str
    ) -> None:
        session.execute(
            update(SubscribeQuota)
            .where(
                SubscribeQuota.org_id == org_id,
                SubscribeQuota.member_id == member_id,
                SubscribeQuota.template_id == template_id,
                SubscribeQuota.deleted_at.is_(None),
            )
            .values(remaining=0)
        )

    def grant(
        self,
        session: Session,
        *,
        org_id: uuid.UUID,
        member_id: uuid.UUID,
        template_id: str,
        remaining: int,
    ) -> None:
        row = session.execute(
            update(SubscribeQuota)
            .where(
                SubscribeQuota.org_id == org_id,
                SubscribeQuota.member_id == member_id,
                SubscribeQuota.template_id == template_id,
            )
            .values(remaining=remaining)
        )
        if row.rowcount == 0:
            session.add(
                SubscribeQuota(
                    org_id=org_id,
                    member_id=member_id,
                    template_id=template_id,
                    remaining=remaining,
                )
            )


def consume_quota(
    session: Session,
    *,
    org_id: uuid.UUID,
    member_id: uuid.UUID,
    template_id: str,
    store: QuotaPort | None = None,
) -> bool:
    """Domain function called by the dispatcher before every send."""

    return (store or SqlQuotaStore()).consume(
        session, org_id=org_id, member_id=member_id, template_id=template_id
    )
