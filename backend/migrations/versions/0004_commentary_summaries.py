"""commentary (one line per ball) and innings_summaries

Revision ID: 0004
Revises: 0003
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "commentary",
        sa.Column("match_id", sa.String(32), primary_key=True),
        sa.Column("seq", sa.BigInteger, primary_key=True),
        sa.Column("text", sa.String(200), nullable=False),
        sa.Column("source", sa.String(8), nullable=False),
        sa.Column("model", sa.String(48)),
        sa.ForeignKeyConstraint(["match_id", "seq"], ["balls.match_id", "balls.seq"]),
        sa.CheckConstraint("source IN ('ai', 'template')", name="ck_commentary_source"),
        sa.CheckConstraint("(source = 'ai') = (model IS NOT NULL)", name="ck_commentary_model"),
    )
    op.create_table(
        "innings_summaries",
        sa.Column("match_id", sa.String(32), primary_key=True),
        sa.Column("game_no", sa.Integer, primary_key=True),
        sa.Column("innings", sa.SmallInteger, primary_key=True),
        sa.Column("headline", sa.String(160), nullable=False),
        sa.Column("highlights", JSONB, nullable=False),
        sa.Column("source", sa.String(8), nullable=False),
        sa.Column("model", sa.String(48)),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.ForeignKeyConstraint(["match_id", "game_no"], ["games.match_id", "games.game_no"]),
        sa.CheckConstraint("jsonb_array_length(highlights) = 3", name="ck_summary_three"),
        sa.CheckConstraint("source IN ('ai', 'template')", name="ck_summary_source"),
    )


def downgrade() -> None:
    op.drop_table("innings_summaries")
    op.drop_table("commentary")
