"""users table with role and email constraints

Revision ID: 0001
Revises:
"""

import sqlalchemy as sa
from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.Uuid, primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("email", sa.String(254), nullable=False),
        sa.Column("name", sa.String(60), nullable=False),
        sa.Column("password_hash", sa.Text, nullable=False),
        sa.Column("role", sa.String(10), nullable=False, server_default="fan"),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.UniqueConstraint("email", name="uq_users_email"),
        # Defence in depth: the database itself rejects bad data, whatever the app does.
        sa.CheckConstraint("role IN ('fan', 'admin')", name="ck_users_role"),
        sa.CheckConstraint("email = lower(email)", name="ck_users_email_lower"),
        sa.CheckConstraint("length(btrim(name)) > 0", name="ck_users_name_not_blank"),
        sa.CheckConstraint("password_hash LIKE '$argon2id$%'", name="ck_users_argon2id"),
    )


def downgrade() -> None:
    op.drop_table("users")
