"""ORM models. The migrations in backend/migrations are the source of truth for the schema;
these classes mirror them for queries."""

import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    ForeignKey,
    Identity,
    Integer,
    LargeBinary,
    SmallInteger,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, server_default=func.gen_random_uuid())
    email: Mapped[str] = mapped_column(String(254), unique=True)
    name: Mapped[str] = mapped_column(String(60))
    password_hash: Mapped[str] = mapped_column(Text)
    role: Mapped[str] = mapped_column(String(10), server_default="fan")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    token_version: Mapped[int] = mapped_column(Integer, server_default="0")
    avatar: Mapped[str | None] = mapped_column(Text)
    favorite_team: Mapped[str | None] = mapped_column(String(3))
    prefs: Mapped[dict] = mapped_column(JSONB, server_default="{}")


class Match(Base):
    __tablename__ = "matches"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    title: Mapped[str] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class MatchState(Base):
    """One row per match: the serialisation point for every delivery (row lock) and the
    simulator leadership lease (leader + lease_until, checked inside that same lock)."""

    __tablename__ = "match_state"

    match_id: Mapped[str] = mapped_column(ForeignKey("matches.id"), primary_key=True)
    last_seq: Mapped[int] = mapped_column(BigInteger, server_default="0")
    game_no: Mapped[int] = mapped_column(Integer)
    state: Mapped[dict] = mapped_column(JSONB)
    leader: Mapped[str | None] = mapped_column(String(80))
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Game(Base):
    __tablename__ = "games"

    match_id: Mapped[str] = mapped_column(ForeignKey("matches.id"), primary_key=True)
    game_no: Mapped[int] = mapped_column(Integer, primary_key=True)
    batting_first: Mapped[int] = mapped_column(SmallInteger)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    result: Mapped[str | None] = mapped_column(String(120))


class Ball(Base):
    """One row per delivery. Player columns are batting/bowling-order indexes into the
    fictional rosters (compact: ~1.4M rows expected by the end of January)."""

    __tablename__ = "balls"

    match_id: Mapped[str] = mapped_column(ForeignKey("matches.id"), primary_key=True)
    seq: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    game_no: Mapped[int] = mapped_column(Integer)
    innings: Mapped[int] = mapped_column(SmallInteger)
    batting_team: Mapped[int] = mapped_column(SmallInteger)
    over: Mapped[int] = mapped_column(SmallInteger)
    ball: Mapped[int] = mapped_column(SmallInteger)
    legal: Mapped[bool] = mapped_column(Boolean)
    batter: Mapped[int] = mapped_column(SmallInteger)
    non_striker: Mapped[int] = mapped_column(SmallInteger)
    bowler: Mapped[int] = mapped_column(SmallInteger)
    runs_bat: Mapped[int] = mapped_column(SmallInteger)
    extra_type: Mapped[str | None] = mapped_column(String(6))
    extra_runs: Mapped[int] = mapped_column(SmallInteger)
    boundary: Mapped[bool] = mapped_column(Boolean)
    wicket_kind: Mapped[str | None] = mapped_column(String(8))
    player_out: Mapped[int | None] = mapped_column(SmallInteger)
    free_hit: Mapped[bool] = mapped_column(Boolean)
    score_runs: Mapped[int] = mapped_column(SmallInteger)
    score_wkts: Mapped[int] = mapped_column(SmallInteger)
    score_legal: Mapped[int] = mapped_column(SmallInteger)
    marker: Mapped[str | None] = mapped_column(String(12))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Prediction(Base):
    __tablename__ = "predictions"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    match_id: Mapped[str] = mapped_column(ForeignKey("matches.id"))
    game_no: Mapped[int] = mapped_column(Integer)
    innings: Mapped[int] = mapped_column(SmallInteger)
    over: Mapped[int] = mapped_column(SmallInteger)
    bucket: Mapped[str] = mapped_column(String(5))
    status: Mapped[str] = mapped_column(String(8), server_default="pending")
    points: Mapped[int | None] = mapped_column(SmallInteger)
    over_runs: Mapped[int | None] = mapped_column(SmallInteger)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    settled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ChatMessage(Base):
    __tablename__ = "chat_messages"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    match_id: Mapped[str] = mapped_column(ForeignKey("matches.id"))
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    text: Mapped[str] = mapped_column(String(280))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Commentary(Base):
    __tablename__ = "commentary"

    match_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    seq: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    text: Mapped[str] = mapped_column(String(200))
    source: Mapped[str] = mapped_column(String(8))
    model: Mapped[str | None] = mapped_column(String(48))


class InningsSummary(Base):
    __tablename__ = "innings_summaries"

    match_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    game_no: Mapped[int] = mapped_column(Integer, primary_key=True)
    innings: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    headline: Mapped[str] = mapped_column(String(160))
    highlights: Mapped[list] = mapped_column(JSONB)
    source: Mapped[str] = mapped_column(String(8))
    model: Mapped[str | None] = mapped_column(String(48))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class PasswordReset(Base):
    __tablename__ = "password_resets"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    token_hash: Mapped[bytes] = mapped_column(LargeBinary(32), unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Passkey(Base):
    __tablename__ = "passkeys"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    credential_id: Mapped[bytes] = mapped_column(LargeBinary, unique=True)
    public_key: Mapped[bytes] = mapped_column(LargeBinary)
    sign_count: Mapped[int] = mapped_column(BigInteger, server_default="0")
    transports: Mapped[list] = mapped_column(JSONB, server_default="[]")
    name: Mapped[str] = mapped_column(String(60))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AuthChallenge(Base):
    __tablename__ = "auth_challenges"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, server_default=func.gen_random_uuid())
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(10))
    challenge: Mapped[bytes] = mapped_column(LargeBinary)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class PushSubscription(Base):
    __tablename__ = "push_subscriptions"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    endpoint: Mapped[str] = mapped_column(Text, unique=True)
    p256dh: Mapped[str] = mapped_column(String(120))
    auth: Mapped[str] = mapped_column(String(40))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    last_success_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    failures: Mapped[int] = mapped_column(SmallInteger, server_default="0")
