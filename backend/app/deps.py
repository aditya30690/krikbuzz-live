"""Shared FastAPI dependencies: database session, current user, admin guard."""

import uuid
from collections.abc import AsyncIterator
from typing import Annotated

import jwt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.models import User
from app.security import decode_access_token

_bearer = HTTPBearer(auto_error=False)

_UNAUTHORISED = HTTPException(
    status.HTTP_401_UNAUTHORIZED,
    detail="Not authenticated",
    headers={"WWW-Authenticate": "Bearer"},
)


async def get_db(request: Request) -> AsyncIterator[AsyncSession]:
    maker = getattr(request.app.state, "sessionmaker", None)
    if maker is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, detail="Database not configured")
    async with maker() as session:
        yield session


DB = Annotated[AsyncSession, Depends(get_db)]


async def get_current_user(
    db: DB,
    creds: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> User:
    if creds is None or creds.scheme.lower() != "bearer":
        raise _UNAUTHORISED
    try:
        claims = decode_access_token(creds.credentials, get_settings().jwt_secret)
        user_id = uuid.UUID(claims["sub"])
    except (jwt.PyJWTError, ValueError):
        raise _UNAUTHORISED from None
    # The role is always read from the database, never trusted from the token,
    # so a demoted or deleted account loses access immediately.
    user = await db.get(User, user_id)
    if user is None or claims.get("ver", 0) != user.token_version:
        raise _UNAUTHORISED  # deleted account, or a session revoked by a password change
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


async def require_admin(user: CurrentUser) -> User:
    if user.role != "admin":
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail="Admin role required")
    return user


AdminUser = Annotated[User, Depends(require_admin)]
