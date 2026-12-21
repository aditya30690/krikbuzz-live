"""matches, match_state, games, balls with cricket integrity constraints

Revision ID: 0002
Revises: 0001
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def _ts(name: str, nullable: bool = False) -> sa.Column:
    return sa.Column(
        name,
        sa.DateTime(timezone=True),
        nullable=nullable,
        server_default=None if nullable else sa.func.now(),
    )


def upgrade() -> None:
    op.create_table(
        "matches",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("title", sa.String(120), nullable=False),
        _ts("created_at"),
        sa.CheckConstraint("id ~ '^[a-z0-9-]+$'", name="ck_matches_id_slug"),
    )
    op.create_table(
        "match_state",
        sa.Column("match_id", sa.String(32), sa.ForeignKey("matches.id"), primary_key=True),
        sa.Column("last_seq", sa.BigInteger, nullable=False, server_default="0"),
        sa.Column("game_no", sa.Integer, nullable=False),
        sa.Column("state", JSONB, nullable=False),
        sa.Column("leader", sa.String(80)),
        _ts("lease_until", nullable=True),
        _ts("updated_at"),
        sa.CheckConstraint("last_seq >= 0", name="ck_state_seq"),
        sa.CheckConstraint("game_no >= 1", name="ck_state_game"),
    )
    op.create_table(
        "games",
        sa.Column("match_id", sa.String(32), sa.ForeignKey("matches.id"), primary_key=True),
        sa.Column("game_no", sa.Integer, primary_key=True),
        sa.Column("batting_first", sa.SmallInteger, nullable=False),
        _ts("started_at"),
        _ts("ended_at", nullable=True),
        sa.Column("result", sa.String(120)),
        sa.CheckConstraint("batting_first IN (0, 1)", name="ck_games_bat_first"),
    )
    op.create_table(
        "balls",
        sa.Column("match_id", sa.String(32), sa.ForeignKey("matches.id"), primary_key=True),
        sa.Column("seq", sa.BigInteger, primary_key=True),
        sa.Column("game_no", sa.Integer, nullable=False),
        sa.Column("innings", sa.SmallInteger, nullable=False),
        sa.Column("batting_team", sa.SmallInteger, nullable=False),
        sa.Column("over", sa.SmallInteger, nullable=False),
        sa.Column("ball", sa.SmallInteger, nullable=False),
        sa.Column("legal", sa.Boolean, nullable=False),
        sa.Column("batter", sa.SmallInteger, nullable=False),
        sa.Column("non_striker", sa.SmallInteger, nullable=False),
        sa.Column("bowler", sa.SmallInteger, nullable=False),
        sa.Column("runs_bat", sa.SmallInteger, nullable=False),
        sa.Column("extra_type", sa.String(6)),
        sa.Column("extra_runs", sa.SmallInteger, nullable=False),
        sa.Column("boundary", sa.Boolean, nullable=False),
        sa.Column("wicket_kind", sa.String(8)),
        sa.Column("player_out", sa.SmallInteger),
        sa.Column("free_hit", sa.Boolean, nullable=False),
        sa.Column("score_runs", sa.SmallInteger, nullable=False),
        sa.Column("score_wkts", sa.SmallInteger, nullable=False),
        sa.Column("score_legal", sa.SmallInteger, nullable=False),
        sa.Column("marker", sa.String(12)),
        _ts("created_at"),
        sa.ForeignKeyConstraint(["match_id", "game_no"], ["games.match_id", "games.game_no"]),
        # Cricket integrity enforced by the database itself
        sa.CheckConstraint("seq >= 1", name="ck_balls_seq"),
        sa.CheckConstraint("innings IN (1, 2)", name="ck_balls_innings"),
        sa.CheckConstraint("over BETWEEN 0 AND 19 AND ball BETWEEN 1 AND 6", name="ck_balls_over"),
        sa.CheckConstraint("runs_bat IN (0, 1, 2, 3, 4, 6)", name="ck_balls_runs"),
        sa.CheckConstraint(
            "extra_type IS NULL OR extra_type IN ('wide', 'noball', 'bye', 'legbye')",
            name="ck_balls_extra_type",
        ),
        sa.CheckConstraint(
            "(extra_type IS NULL AND extra_runs = 0)"
            " OR (extra_type IS NOT NULL AND extra_runs >= 1)",
            name="ck_balls_extra_runs",
        ),
        sa.CheckConstraint(
            "legal = (extra_type IS NULL OR extra_type IN ('bye', 'legbye'))", name="ck_balls_legal"
        ),
        sa.CheckConstraint(
            "runs_bat = 0 OR extra_type IS NULL OR extra_type = 'noball'", name="ck_balls_bat_runs"
        ),
        sa.CheckConstraint(
            "wicket_kind IS NULL OR wicket_kind IN ('bowled','caught','lbw','stumped','run out')",
            name="ck_balls_wicket_kind",
        ),
        sa.CheckConstraint("(wicket_kind IS NULL) = (player_out IS NULL)", name="ck_balls_out"),
        sa.CheckConstraint(
            "NOT free_hit OR wicket_kind IS NULL OR wicket_kind = 'run out'",
            name="ck_balls_free_hit",
        ),
        sa.CheckConstraint(
            "score_wkts BETWEEN 0 AND 10 AND score_legal BETWEEN 0 AND 120 AND score_runs >= 0",
            name="ck_balls_score",
        ),
        sa.CheckConstraint(
            "marker IS NULL OR marker IN ('over_end', 'innings_end', 'match_end')",
            name="ck_balls_marker",
        ),
    )
    # Over-level queries (prediction settlement, over summaries, Ask the Match).
    op.create_index("ix_balls_over", "balls", ["match_id", "game_no", "innings", "over"])

    op.execute(
        "INSERT INTO matches (id, title) VALUES ('demo', 'Monsoon Mavericks vs Thar Falcons')"
    )


def downgrade() -> None:
    op.drop_index("ix_balls_over", table_name="balls")
    op.drop_table("balls")
    op.drop_table("games")
    op.drop_table("match_state")
    op.drop_table("matches")
