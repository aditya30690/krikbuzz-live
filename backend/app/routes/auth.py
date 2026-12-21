"""POST /api/auth/signup, POST /api/auth/login, GET /api/auth/me."""

from fastapi import APIRouter, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.config import get_settings
from app.deps import DB, CurrentUser
from app.models import User
from app.schemas import AuthOut, LoginIn, SignupIn, UserOut
from app.security import create_access_token, hash_password, needs_rehash, verify_password

router = APIRouter(prefix="/api/auth", tags=["auth"])


def _auth_response(user: User) -> dict:
    s = get_settings()
    token = create_access_token(
        user.id, user.role, s.jwt_secret, s.jwt_ttl_minutes, user.token_version
    )
    return AuthOut(token=token, user=UserOut.model_validate(user)).model_dump(
        mode="json", by_alias=True
    )


@router.post("/signup", status_code=status.HTTP_201_CREATED)
async def signup(body: SignupIn, db: DB) -> dict:
    # The role is never taken from the request: every signup is a fan.
    user = User(
        email=body.email,
        name=body.name or body.email.split("@", 1)[0][:60],
        password_hash=await hash_password(body.password),
        role="fan",
    )
    db.add(user)
    try:
        await db.commit()
    except IntegrityError:
        # The unique constraint, not a prior SELECT, decides: safe under concurrent signups.
        await db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, detail="Email already registered") from None
    await db.refresh(user)
    return _auth_response(user)


@router.post("/login")
async def login(body: LoginIn, request: Request, db: DB) -> dict:
    # Brute-force guard per account, shared across instances (Redis when configured).
    wait = await request.app.state.limiter.hit(f"login:{body.email}", 10, 300)
    if wait is not None:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many login attempts; try again later",
            headers={"Retry-After": str(max(1, round(wait)))},
        )
    user = await db.scalar(select(User).where(User.email == body.email))
    if not await verify_password(user.password_hash if user else None, body.password):
        # Same message for unknown email and wrong password (no account enumeration).
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password")
    if needs_rehash(user.password_hash):
        user.password_hash = await hash_password(body.password)
        await db.commit()
    return _auth_response(user)


@router.get("/me")
async def me(user: CurrentUser) -> dict:
    return {"user": UserOut.model_validate(user).model_dump(mode="json", by_alias=True)}
