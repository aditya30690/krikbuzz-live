"""Test setup.

Database tests run against a REAL PostgreSQL (Supabase in development, a Postgres
service container in CI) inside a throwaway schema `test_<random>`, created with the
real Alembic migrations and dropped afterwards. Production tables are never touched.
If no DATABASE_URL is configured, database tests are skipped (and reported as such).
"""

import asyncio
import os
import secrets

import pytest

# Must happen before any `app` import so cached settings pick it up.
TEST_SCHEMA = f"test_{secrets.token_hex(4)}"
os.environ["DATABASE_SCHEMA"] = TEST_SCHEMA
os.environ["ADMIN_EMAIL"] = "admin@krikbuzz.test"
os.environ["ADMIN_PASSWORD"] = "admin-test-password-123"
os.environ["APP_ENV"] = "test"
os.environ["SIMULATOR_ENABLED"] = "false"  # tests drive the simulator explicitly
os.environ["GROQ_API_KEY"] = ""  # tests never call real AI providers
os.environ["GEMINI_API_KEY"] = ""
for _k in ("MISTRAL_API_KEY", "AZURE_OPENAI_KEY", "LOCAL_LLM_URL", "LOCAL_LLM_MODEL"):
    os.environ[_k] = ""
os.environ["VAPID_PUBLIC_KEY"] = ""  # tests never send real push messages
os.environ["VAPID_PRIVATE_KEY"] = ""
os.environ["VAPID_SUBJECT"] = ""

from app.config import get_settings  # noqa: E402

get_settings.cache_clear()
HAS_DB = bool(get_settings().database_url)


@pytest.fixture(scope="session")
def anyio_backend():
    return "asyncio"


async def _drop_schema() -> None:
    from sqlalchemy import text

    from app.db import make_engine

    engine = make_engine(get_settings())
    async with engine.begin() as conn:
        await conn.execute(text(f"DROP SCHEMA IF EXISTS {TEST_SCHEMA} CASCADE"))
    await engine.dispose()


@pytest.fixture(scope="session")
def migrated_db():
    if not HAS_DB:
        pytest.skip("DATABASE_URL not configured: database tests skipped")
    from alembic import command
    from alembic.config import Config

    cfg = Config(os.path.join(os.path.dirname(__file__), "..", "alembic.ini"))
    cfg.set_main_option(
        "script_location", os.path.join(os.path.dirname(__file__), "..", "migrations")
    )
    command.upgrade(cfg, "head")
    yield
    asyncio.run(_drop_schema())


@pytest.fixture(scope="session")
async def app(migrated_db):
    from fastapi import Depends

    from app.deps import require_admin
    from app.main import create_app

    application = create_app()

    # Test-only route to exercise the admin guard in isolation.
    async def _admin_only() -> dict:
        return {"ok": True}

    application.add_api_route(
        "/api/_test/admin", _admin_only, dependencies=[Depends(require_admin)]
    )
    async with application.router.lifespan_context(application):
        yield application


@pytest.fixture(scope="session")
async def client(app):
    import httpx

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


@pytest.fixture
def unique_email():
    return f"fan_{secrets.token_hex(5)}@example.test"
