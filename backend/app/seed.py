"""Creates or repairs the admin account from ADMIN_EMAIL / ADMIN_PASSWORD at startup.

Admins can only come from server configuration, never from the signup endpoint.
Safe when both API instances start at once: INSERT ... ON CONFLICT DO NOTHING.
"""

import logging

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.config import Settings
from app.models import User
from app.security import hash_password, verify_password

log = logging.getLogger("krikbuzz.seed")


async def ensure_admin(maker: async_sessionmaker[AsyncSession], settings: Settings) -> None:
    email = settings.admin_email.strip().lower()
    if not email or not settings.admin_password:
        log.info("ADMIN_EMAIL/ADMIN_PASSWORD not set; no admin account seeded")
        return
    if settings.app_env == "production" and len(settings.admin_password) < 12:
        raise ValueError("ADMIN_PASSWORD must be at least 12 characters in production")

    async with maker() as db:
        pw_hash = await hash_password(settings.admin_password)
        await db.execute(
            insert(User)
            .values(email=email, name="Match Admin", password_hash=pw_hash, role="admin")
            .on_conflict_do_nothing(index_elements=[User.email])
        )
        user = await db.scalar(select(User).where(User.email == email).with_for_update())
        if user.role != "admin":
            user.role = "admin"
        if not await verify_password(user.password_hash, settings.admin_password):
            user.password_hash = pw_hash  # password rotated via environment
        await db.commit()
