"""Schema tests: the migration is the source of truth."""

from __future__ import annotations

from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import inspect, text

from app.models import Base

AUDIT_COLUMNS = {"id", "org_id", "site_id", "created_at", "created_by", "updated_at", "deleted_at"}


def test_database_is_at_the_head_revision(engine) -> None:
    with engine.connect() as connection:
        version = connection.execute(text("SELECT version_num FROM alembic_version")).scalar()
    assert version == "0001_subscribe_dispatch"


def test_models_match_the_migration(engine) -> None:
    with engine.connect() as connection:
        migration_context = MigrationContext.configure(connection, opts={"compare_type": True})
        diff = compare_metadata(migration_context, Base.metadata)
    assert diff == []


def test_every_business_table_has_the_audit_columns(engine) -> None:
    inspector = inspect(engine)
    for table in Base.metadata.sorted_tables:
        columns = {column["name"] for column in inspector.get_columns(table.name)}
        assert AUDIT_COLUMNS <= columns, table.name


def test_result_check_constraint_rejects_unknown_values(engine) -> None:
    import pytest
    from sqlalchemy.exc import IntegrityError

    with engine.begin() as connection:
        with pytest.raises(IntegrityError):
            connection.execute(
                text(
                    "INSERT INTO subscribe_send_logs "
                    "(id, org_id, member_id, scene, payload_digest, result) "
                    "VALUES (gen_random_uuid(), gen_random_uuid(), gen_random_uuid(), "
                    "'signup_result', repeat('a', 64), 'unknown')"
                )
            )
