"""predictions and chat_messages

Revision ID: 0003
Revises: 0002
"""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "predictions",
        sa.Column("id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column(
            "user_id", sa.Uuid, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("match_id", sa.String(32), sa.ForeignKey("matches.id"), nullable=False),
        sa.Column("game_no", sa.Integer, nullable=False),
        sa.Column("innings", sa.SmallInteger, nullable=False),
        sa.Column("over", sa.SmallInteger, nullable=False),
        sa.Column("bucket", sa.String(5), nullable=False),
        sa.Column("status", sa.String(8), nullable=False, server_default="pending"),
        sa.Column("points", sa.SmallInteger),
        sa.Column("over_runs", sa.SmallInteger),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column("settled_at", sa.DateTime(timezone=True)),
        # One prediction per fan per over: the database decides, even under concurrency.
        sa.UniqueConstraint(
            "user_id", "match_id", "game_no", "innings", "over", name="uq_prediction_per_over"
        ),
        sa.CheckConstraint("bucket IN ('0-5', '6-10', '11+')", name="ck_pred_bucket"),
        sa.CheckConstraint("innings IN (1, 2) AND over BETWEEN 0 AND 19", name="ck_pred_over"),
        sa.CheckConstraint("status IN ('pending', 'settled', 'void')", name="ck_pred_status"),
        sa.CheckConstraint(
            "(status = 'settled') = (points IS NOT NULL AND settled_at IS NOT NULL)",
            name="ck_pred_settled",
        ),
        sa.CheckConstraint("points IS NULL OR points IN (0, 3, 10)", name="ck_pred_points"),
    )
    op.create_index(
        "ix_pred_over", "predictions", ["match_id", "game_no", "innings", "over", "status"]
    )
    op.create_index("ix_pred_leaderboard", "predictions", ["match_id", "user_id"])

    op.create_table(
        "chat_messages",
        sa.Column("id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("match_id", sa.String(32), sa.ForeignKey("matches.id"), nullable=False),
        sa.Column(
            "user_id", sa.Uuid, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("text", sa.String(280), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.CheckConstraint("length(btrim(text)) BETWEEN 1 AND 280", name="ck_chat_text"),
    )
    op.create_index("ix_chat_match_id", "chat_messages", ["match_id", "id"])


def downgrade() -> None:
    op.drop_table("chat_messages")
    op.drop_table("predictions")
