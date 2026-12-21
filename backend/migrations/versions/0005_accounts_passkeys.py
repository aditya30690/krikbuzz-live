"""account settings, session revocation, password resets, passkeys (WebAuthn)

Revision ID: 0005
Revises: 0004
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # token_version is embedded in every JWT; bumping it revokes all existing sessions.
    op.add_column(
        "users", sa.Column("token_version", sa.Integer, nullable=False, server_default="0")
    )
    op.add_column("users", sa.Column("avatar", sa.Text))
    op.add_column("users", sa.Column("favorite_team", sa.String(3)))
    op.add_column(
        "users", sa.Column("prefs", JSONB, nullable=False, server_default=sa.text("'{}'::jsonb"))
    )
    op.create_check_constraint(
        "ck_users_avatar",
        "users",
        "avatar IS NULL OR (avatar LIKE 'data:image/%' AND length(avatar) <= 120000)",
    )
    op.create_check_constraint(
        "ck_users_team", "users", "favorite_team IS NULL OR favorite_team IN ('MON', 'THR')"
    )

    op.create_table(
        "password_resets",
        sa.Column("id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column(
            "user_id",
            UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("token_hash", sa.LargeBinary(32), nullable=False, unique=True),  # SHA-256 only
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True)),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
    )
    op.create_index("ix_password_resets_user", "password_resets", ["user_id"])

    op.create_table(
        "passkeys",
        sa.Column("id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column(
            "user_id",
            UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("credential_id", sa.LargeBinary, nullable=False, unique=True),
        sa.Column("public_key", sa.LargeBinary, nullable=False),
        sa.Column("sign_count", sa.BigInteger, nullable=False, server_default="0"),
        sa.Column("transports", JSONB, nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("name", sa.String(60), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column("last_used_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint("sign_count >= 0", name="ck_passkeys_count"),
    )
    op.create_index("ix_passkeys_user", "passkeys", ["user_id"])

    # Single-use WebAuthn challenges, shared by every API instance.
    op.create_table(
        "auth_challenges",
        sa.Column(
            "id", UUID(as_uuid=True), primary_key=True, server_default=sa.func.gen_random_uuid()
        ),
        sa.Column("user_id", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE")),
        sa.Column("kind", sa.String(10), nullable=False),
        sa.Column("challenge", sa.LargeBinary, nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("kind IN ('register', 'login')", name="ck_challenge_kind"),
    )
    op.create_index("ix_auth_challenges_expiry", "auth_challenges", ["expires_at"])


def downgrade() -> None:
    op.drop_table("auth_challenges")
    op.drop_table("passkeys")
    op.drop_table("password_resets")
    op.drop_constraint("ck_users_team", "users")
    op.drop_constraint("ck_users_avatar", "users")
    for c in ("prefs", "favorite_team", "avatar", "token_version"):
        op.drop_column("users", c)
