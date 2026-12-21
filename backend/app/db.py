"""Async database engine and session handling (SQLAlchemy 2 + asyncpg)."""

import re
import ssl
from collections.abc import AsyncIterator

from sqlalchemy import URL, event, make_url
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase

from app.config import Settings

_SCHEMA_RE = re.compile(r"^[a-z_][a-z0-9_]{0,62}$")


class Base(DeclarativeBase):
    pass


def safe_schema(name: str) -> str:
    """Schema names are interpolated into SET search_path, so allow identifiers only."""
    if not _SCHEMA_RE.match(name):
        raise ValueError(f"invalid schema name: {name!r}")
    return name


_LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1", "postgres"}


def normalise_db_url(raw: str) -> tuple[URL, dict]:
    """Accept provider URLs as pasted (postgres://, postgresql://, ?sslmode=...) and return an
    asyncpg URL plus connect args. Remote hosts always get TLS with certificate AND hostname
    verification; libpq-only query options that asyncpg rejects are removed."""
    url = make_url(raw)
    host = url.host or ""
    if "-pooler" in host or url.port == 6543:
        # Transaction-mode poolers share one server session between clients, which breaks
        # search_path, advisory locks (simulator leader, migrations) and prepared statements.
        raise RuntimeError(
            "DATABASE_URL points at a transaction pooler; use the direct/session endpoint"
        )
    if url.drivername in ("postgres", "postgresql", "postgresql+psycopg2", "postgresql+psycopg"):
        url = url.set(drivername="postgresql+asyncpg")
    query = dict(url.query)
    sslmode = query.pop("sslmode", None) or query.pop("ssl", None)
    for libpq_only in ("channel_binding", "options", "connect_timeout"):
        query.pop(libpq_only, None)
    url = url.set(query=query)

    connect_args: dict = {"timeout": 20}  # Neon cold starts can take several seconds
    if (url.host or "") not in _LOCAL_HOSTS or sslmode not in (None, "disable"):
        connect_args["ssl"] = ssl.create_default_context()  # verify-full
    return url, connect_args


def make_engine(settings: Settings) -> AsyncEngine:
    if not settings.database_url:
        raise RuntimeError("DATABASE_URL is not configured")
    schema = safe_schema(settings.database_schema)
    url, connect_args = normalise_db_url(settings.database_url)
    engine = create_async_engine(
        url,
        connect_args=connect_args,
        pool_size=settings.db_pool_size,
        max_overflow=settings.db_max_overflow,
        pool_pre_ping=True,  # survive pooler/idle disconnects
        pool_recycle=1800,
    )

    # Pin every new connection to our schema. The SET goes through the raw asyncpg connection
    # OUTSIDE any transaction, so it autocommits: a SET inside SQLAlchemy's implicit transaction
    # would be undone by a rollback, and startup parameters are dropped by Neon's proxy.
    # Models stay schema-agnostic, so tests run the same migrations in a throwaway schema.
    @event.listens_for(engine.sync_engine, "connect")
    def _pin_schema(dbapi_conn, _record):
        dbapi_conn.run_async(lambda conn: conn.execute(f"SET search_path TO {schema}"))

    return engine


def make_sessionmaker(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, expire_on_commit=False)


async def session_scope(maker: async_sessionmaker[AsyncSession]) -> AsyncIterator[AsyncSession]:
    async with maker() as session:
        yield session
