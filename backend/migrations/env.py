"""Alembic environment: async engine, dedicated schema, and a cluster-wide advisory lock so
two API instances starting together never run migrations concurrently."""

import asyncio

from alembic import context
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from app.config import Settings
from app.db import make_engine, safe_schema

MIGRATION_LOCK_ID = 727_001  # arbitrary constant shared by all instances

settings = Settings()
schema = safe_schema(settings.database_schema)


def _run(sync_conn) -> None:
    context.configure(
        connection=sync_conn,
        version_table_schema=schema,
        transaction_per_migration=True,
    )
    with context.begin_transaction():
        context.run_migrations()


async def _migrate() -> None:
    engine = make_engine(settings)  # sets search_path to our schema on connect
    try:
        async with engine.connect() as conn:
            conn: AsyncConnection
            await conn.execute(text("SELECT pg_advisory_lock(:k)"), {"k": MIGRATION_LOCK_ID})
            await conn.execute(text(f"CREATE SCHEMA IF NOT EXISTS {schema}"))
            # Re-resolve search_path now that the schema exists (committed, so it persists).
            await conn.execute(text(f"SET search_path TO {schema}"))
            await conn.commit()
            try:
                await conn.run_sync(_run)
                await conn.commit()
            finally:
                await conn.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": MIGRATION_LOCK_ID})
                await conn.commit()
    finally:
        await engine.dispose()


if context.is_offline_mode():
    raise SystemExit("Offline SQL generation is not supported; run against a database.")
asyncio.run(_migrate())
