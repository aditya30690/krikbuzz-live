"""Over predictions: the open-window rule, settlement and the leaderboard.

Concurrency model
- Placing a prediction locks the match_state row FOR SHARE while it checks the window;
  every delivery locks the same row FOR UPDATE. So no prediction for over N can be stored
  once the first ball of over N has been committed, and none can slip in during settlement.
- Settlement runs inside the same transaction as the ball that ends the over, so a
  committed over is always settled exactly once (status 'pending' -> 'settled').
- UNIQUE(user, match, game, innings, over) enforces one prediction per fan per over.
"""

from __future__ import annotations

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.cricket.engine import BALLS_PER_OVER, GameState
from app.models import Ball

BUCKETS = ("0-5", "6-10", "11+")


def bucket_for(runs: int) -> str:
    return "0-5" if runs <= 5 else "6-10" if runs <= 10 else "11+"


def points_for(bucket: str, runs: int) -> int:
    """Correct bucket 10, adjacent bucket 3, otherwise 0."""
    diff = abs(BUCKETS.index(bucket) - BUCKETS.index(bucket_for(runs)))
    return 10 if diff == 0 else 3 if diff == 1 else 0


def target_game(st: GameState, innings: int, over: int) -> int | None:
    """Game the prediction applies to, or None if that over has already begun.

    An over has begun once its first delivery (legal or not) is bowled; the engine sets the
    bowler on that delivery and clears it when the over ends. After a game finishes, the
    next game starts on the next tick, so predictions then target the next game."""
    if st.finished:
        return st.game_no + 1
    if innings != st.innings:
        return st.game_no if innings > st.innings else None
    current = st.legal // BALLS_PER_OVER
    if over > current or (over == current and st.bowler is None):
        return st.game_no
    return None


_SETTLE = text(
    """
    UPDATE predictions
    SET status = 'settled', settled_at = now(), over_runs = :runs,
        points = CASE
            WHEN bucket = :bucket THEN 10
            WHEN abs((CASE bucket WHEN '0-5' THEN 0 WHEN '6-10' THEN 1 ELSE 2 END) - :idx) = 1
                THEN 3
            ELSE 0
        END
    WHERE match_id = :m AND game_no = :g AND innings = :i AND over = :o AND status = 'pending'
    """
)
_VOID_LATER = text(
    """
    UPDATE predictions SET status = 'void'
    WHERE match_id = :m AND game_no = :g AND innings = :i AND over > :o AND status = 'pending'
    """
)


async def settle_over(
    db: AsyncSession, match_id: str, game_no: int, innings: int, over: int, innings_over: bool
) -> dict:
    """Call inside the delivery transaction, after the over's last ball is flushed."""
    runs = await db.scalar(
        select(func.coalesce(func.sum(Ball.runs_bat + Ball.extra_runs), 0)).where(
            Ball.match_id == match_id,
            Ball.game_no == game_no,
            Ball.innings == innings,
            Ball.over == over,
        )
    )
    bucket = bucket_for(runs)
    params = {"m": match_id, "g": game_no, "i": innings, "o": over}
    res = await db.execute(
        _SETTLE, {**params, "runs": runs, "bucket": bucket, "idx": BUCKETS.index(bucket)}
    )
    if innings_over:  # overs that will never be bowled in this innings
        await db.execute(_VOID_LATER, params)
    return {
        "game": game_no,
        "innings": innings,
        "over": over,
        "runs": runs,
        "bucket": bucket,
        "settled": res.rowcount,
    }


_LEADERBOARD = text(
    """
    SELECT u.id AS user_id, u.name,
           COALESCE(SUM(p.points), 0) AS points,
           COUNT(*) FILTER (WHERE p.status = 'settled') AS settled,
           COUNT(*) FILTER (WHERE p.points = 10) AS exact,
           RANK() OVER (ORDER BY COALESCE(SUM(p.points), 0) DESC) AS rank
    FROM predictions p JOIN users u ON u.id = p.user_id
    WHERE p.match_id = :m AND p.status <> 'void'
    GROUP BY u.id, u.name
    ORDER BY points DESC, exact DESC, u.name
    LIMIT :lim
    """
)


async def leaderboard(db: AsyncSession, match_id: str, limit: int = 50) -> dict:
    rows = (await db.execute(_LEADERBOARD, {"m": match_id, "lim": limit})).all()
    players = await db.scalar(
        text(
            "SELECT COUNT(DISTINCT user_id) FROM predictions"
            " WHERE match_id = :m AND status <> 'void'"
        ),
        {"m": match_id},
    )
    return {
        "leaderboard": [
            {
                "rank": r.rank,
                "userId": str(r.user_id),
                "name": r.name,
                "points": int(r.points),
                "settled": r.settled,
                "exact": r.exact,
            }
            for r in rows
        ],
        "players": players or 0,
    }


def prediction_json(p) -> dict:
    return {
        "id": p.id,
        "matchId": p.match_id,
        "game": p.game_no,
        "innings": p.innings,
        "over": p.over,
        "bucket": p.bucket,
        "status": p.status,
        "points": p.points,
        "overRuns": p.over_runs,
        "createdAt": p.created_at.isoformat() if p.created_at else None,
    }
