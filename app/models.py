"""SQLAlchemy models for the subscription message registry.

All business tables carry the platform wide audit columns: id (UUID), org_id,
site_id, created_at, created_by, updated_at and deleted_at (soft delete).
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Index,
    Integer,
    MetaData,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

NAMING_CONVENTION = {
    "ix": "ix_%(table_name)s_%(column_0_N_name)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


class BusinessEntityMixin:
    """Shared audit columns required by the platform conventions."""

    id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    org_id: Mapped[uuid.UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    site_id: Mapped[uuid.UUID | None] = mapped_column(PGUUID(as_uuid=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), nullable=True
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )
    deleted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class SubscribeSendLog(BusinessEntityMixin, Base):
    """One row per dispatch attempt batch (sent / skipped_no_quota / failed)."""

    __tablename__ = "subscribe_send_logs"

    member_id: Mapped[uuid.UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    scene: Mapped[str] = mapped_column(String(32), nullable=False)
    template_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    event_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    dedupe_key: Mapped[str | None] = mapped_column(String(200), nullable=True)
    payload_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    payload_preview: Mapped[str | None] = mapped_column(Text, nullable=True)
    result: Mapped[str] = mapped_column(String(24), nullable=False)
    errcode: Mapped[int | None] = mapped_column(Integer, nullable=True)
    retry_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    failure_reason: Mapped[str | None] = mapped_column(String(64), nullable=True)

    __table_args__ = (
        CheckConstraint(
            "result IN ('sent', 'skipped_no_quota', 'failed')",
            name="result_allowed",
        ),
        Index("ix_subscribe_send_logs_org_member", "org_id", "member_id", "created_at"),
        Index("ix_subscribe_send_logs_org_scene_result", "org_id", "scene", "result"),
        Index("ix_subscribe_send_logs_org_event", "org_id", "event_id"),
    )


class SubscribeEventReceipt(BusinessEntityMixin, Base):
    """Idempotency receipt: the unique key makes a domain event process once."""

    __tablename__ = "subscribe_event_receipts"

    dedupe_key: Mapped[str] = mapped_column(String(200), nullable=False)
    scene: Mapped[str] = mapped_column(String(32), nullable=False)
    event_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    member_id: Mapped[uuid.UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False)
    send_log_id: Mapped[uuid.UUID | None] = mapped_column(PGUUID(as_uuid=True), nullable=True)

    __table_args__ = (
        UniqueConstraint(
            "org_id", "dedupe_key", name="uq_subscribe_event_receipts_org_dedupe"
        ),
        CheckConstraint(
            "status IN ('dispatched', 'sent', 'skipped_no_quota', 'failed')",
            name="status_allowed",
        ),
        Index("ix_subscribe_event_receipts_org_event", "org_id", "event_id"),
    )


class SubscribeQuota(BusinessEntityMixin, Base):
    """Remaining subscription quota per member and template.

    This table is the local implementation of the subscription authorisation
    domain. It can be replaced by a call into that domain service; the only
    contract the dispatcher relies on is consume() returning False when no
    quota is left and reset() clearing the remaining count.
    """

    __tablename__ = "subscribe_quotas"

    member_id: Mapped[uuid.UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    template_id: Mapped[str] = mapped_column(String(64), nullable=False)
    remaining: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")

    __table_args__ = (
        UniqueConstraint(
            "org_id", "member_id", "template_id", name="uq_subscribe_quotas_org_member_template"
        ),
        CheckConstraint("remaining >= 0", name="remaining_non_negative"),
    )


class MemberChannel(BusinessEntityMixin, Base):
    """External channel identity (for the Mini Program: the openid)."""

    __tablename__ = "member_channels"

    member_id: Mapped[uuid.UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    channel: Mapped[str] = mapped_column(String(32), nullable=False)
    external_id: Mapped[str] = mapped_column(String(128), nullable=False)

    __table_args__ = (
        UniqueConstraint(
            "org_id", "member_id", "channel", name="uq_member_channels_org_member_channel"
        ),
        CheckConstraint("channel IN ('wechat_miniprogram')", name="channel_allowed"),
    )


class EventReminderSource(BusinessEntityMixin, Base):
    """Read model consumed by the ten minute reminder scanner.

    One row per event and registered member. The event/registration domain
    (another work order) owns the write side; this table is the integration
    seam and can be replaced by a database view or an API adapter.
    """

    __tablename__ = "event_reminder_sources"

    event_id: Mapped[str] = mapped_column(String(64), nullable=False)
    member_id: Mapped[uuid.UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    location: Mapped[str] = mapped_column(String(200), nullable=False, server_default="")

    __table_args__ = (
        UniqueConstraint(
            "org_id", "event_id", "member_id", name="uq_event_reminder_sources_org_event_member"
        ),
        Index("ix_event_reminder_sources_starts_at", "starts_at"),
    )
