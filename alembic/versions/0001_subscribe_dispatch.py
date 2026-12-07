"""subscription message dispatch tables

Revision ID: 0001_subscribe_dispatch
Revises:
Create Date: 2026-12-07
"""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0001_subscribe_dispatch"
down_revision = None
branch_labels = None
depends_on = None


def _audit_columns() -> list[sa.Column]:
    return [
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("org_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("site_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
    ]


def upgrade() -> None:
    op.create_table(
        "subscribe_send_logs",
        *_audit_columns(),
        sa.Column("member_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("scene", sa.String(length=32), nullable=False),
        sa.Column("template_id", sa.String(length=64), nullable=True),
        sa.Column("event_id", sa.String(length=128), nullable=True),
        sa.Column("dedupe_key", sa.String(length=200), nullable=True),
        sa.Column("payload_digest", sa.String(length=64), nullable=False),
        sa.Column("payload_preview", sa.Text(), nullable=True),
        sa.Column("result", sa.String(length=24), nullable=False),
        sa.Column("errcode", sa.Integer(), nullable=True),
        sa.Column("retry_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("failure_reason", sa.String(length=64), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_subscribe_send_logs")),
        sa.CheckConstraint(
            "result IN ('sent', 'skipped_no_quota', 'failed')",
            name=op.f("ck_subscribe_send_logs_result_allowed"),
        ),
    )
    op.create_index(
        "ix_subscribe_send_logs_org_member",
        "subscribe_send_logs",
        ["org_id", "member_id", "created_at"],
    )
    op.create_index(
        "ix_subscribe_send_logs_org_scene_result",
        "subscribe_send_logs",
        ["org_id", "scene", "result"],
    )
    op.create_index(
        "ix_subscribe_send_logs_org_event",
        "subscribe_send_logs",
        ["org_id", "event_id"],
    )

    op.create_table(
        "subscribe_event_receipts",
        *_audit_columns(),
        sa.Column("dedupe_key", sa.String(length=200), nullable=False),
        sa.Column("scene", sa.String(length=32), nullable=False),
        sa.Column("event_id", sa.String(length=128), nullable=True),
        sa.Column("member_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("send_log_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_subscribe_event_receipts")),
        sa.UniqueConstraint(
            "org_id", "dedupe_key", name="uq_subscribe_event_receipts_org_dedupe"
        ),
        sa.CheckConstraint(
            "status IN ('dispatched', 'sent', 'skipped_no_quota', 'failed')",
            name=op.f("ck_subscribe_event_receipts_status_allowed"),
        ),
    )
    op.create_index(
        "ix_subscribe_event_receipts_org_event",
        "subscribe_event_receipts",
        ["org_id", "event_id"],
    )

    op.create_table(
        "subscribe_quotas",
        *_audit_columns(),
        sa.Column("member_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("template_id", sa.String(length=64), nullable=False),
        sa.Column("remaining", sa.Integer(), server_default="0", nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_subscribe_quotas")),
        sa.UniqueConstraint(
            "org_id",
            "member_id",
            "template_id",
            name="uq_subscribe_quotas_org_member_template",
        ),
        sa.CheckConstraint("remaining >= 0", name=op.f("ck_subscribe_quotas_remaining_non_negative")),
    )

    op.create_table(
        "member_channels",
        *_audit_columns(),
        sa.Column("member_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("channel", sa.String(length=32), nullable=False),
        sa.Column("external_id", sa.String(length=128), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_member_channels")),
        sa.UniqueConstraint(
            "org_id",
            "member_id",
            "channel",
            name="uq_member_channels_org_member_channel",
        ),
        sa.CheckConstraint(
            "channel IN ('wechat_miniprogram')",
            name=op.f("ck_member_channels_channel_allowed"),
        ),
    )

    op.create_table(
        "event_reminder_sources",
        *_audit_columns(),
        sa.Column("event_id", sa.String(length=64), nullable=False),
        sa.Column("member_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("location", sa.String(length=200), server_default="", nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_event_reminder_sources")),
        sa.UniqueConstraint(
            "org_id",
            "event_id",
            "member_id",
            name="uq_event_reminder_sources_org_event_member",
        ),
    )
    op.create_index(
        "ix_event_reminder_sources_starts_at",
        "event_reminder_sources",
        ["starts_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_event_reminder_sources_starts_at", table_name="event_reminder_sources")
    op.drop_table("event_reminder_sources")
    op.drop_table("member_channels")
    op.drop_table("subscribe_quotas")
    op.drop_index("ix_subscribe_event_receipts_org_event", table_name="subscribe_event_receipts")
    op.drop_table("subscribe_event_receipts")
    op.drop_index("ix_subscribe_send_logs_org_event", table_name="subscribe_send_logs")
    op.drop_index("ix_subscribe_send_logs_org_scene_result", table_name="subscribe_send_logs")
    op.drop_index("ix_subscribe_send_logs_org_member", table_name="subscribe_send_logs")
    op.drop_table("subscribe_send_logs")
