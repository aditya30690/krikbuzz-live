"""JSON views shared by REST and (Phase 4) WebSocket messages.

Ball message contract: {"type": "ball", "seq": <int, strictly increasing>, ...}.
`over` is zero-based: ball "12.3" has over=12, ball=3.
"""

from app.cricket.engine import GameState, overs_str, required_rate, run_rate
from app.cricket.teams import TEAMS


def _player(team: int, idx: int | None) -> dict | None:
    if idx is None:
        return None
    return {"id": idx, "name": TEAMS[team]["players"][idx]}


def _event(b) -> str | None:
    if b.wicket_kind:
        return "WICKET"
    if b.boundary and b.runs_bat == 6:
        return "SIX"
    if b.boundary and (b.runs_bat == 4 or b.extra_runs >= 5 or b.extra_type in ("bye", "legbye")):
        return "FOUR"
    return None


def ball_json(match_id: str, b, ts_ms: int | None = None, commentary=None) -> dict:
    """`b` is a Ball row (or any object with the same attributes); `commentary` an optional
    Commentary row."""
    bat_team, bowl_team = b.batting_team, 1 - b.batting_team
    out = {
        "type": "ball",
        "seq": b.seq,
        "matchId": match_id,
        "game": b.game_no,
        "innings": b.innings,
        "over": b.over,
        "ball": b.ball,
        "label": f"{b.over}.{b.ball}",
        "legal": b.legal,
        "battingTeam": TEAMS[bat_team]["short"],
        "batter": _player(bat_team, b.batter),
        "nonStriker": _player(bat_team, b.non_striker),
        "bowler": _player(bowl_team, b.bowler),
        "runs": b.runs_bat + b.extra_runs,
        "runsBat": b.runs_bat,
        "extras": {"type": b.extra_type, "runs": b.extra_runs} if b.extra_type else None,
        "boundary": b.boundary,
        "wicket": (
            {"kind": b.wicket_kind, "playerOut": _player(bat_team, b.player_out)}
            if b.wicket_kind
            else None
        ),
        "freeHit": b.free_hit,
        "event": _event(b),
        "marker": b.marker,
        "score": {
            "runs": b.score_runs,
            "wickets": b.score_wkts,
            "overs": overs_str(b.score_legal),
            "legalBalls": b.score_legal,
            "runRate": run_rate(b.score_runs, b.score_legal),
        },
    }
    if commentary is not None:
        out["commentary"] = {"text": commentary.text, "source": commentary.source}
    if ts_ms is not None:
        out["ts"] = ts_ms
    elif getattr(b, "created_at", None) is not None:
        out["ts"] = int(b.created_at.timestamp() * 1000)
    return out


def state_json(st: GameState) -> dict:
    """Live snapshot of the current game for match listings and initial page loads."""
    bt, ft = st.batting_team, st.bowling_team

    def batter(i: int) -> dict:
        r, balls, fours, sixes, _ = st.bat[i]
        sr = round(r * 100 / balls, 1) if balls else 0.0
        return {
            **_player(bt, i),
            "runs": r,
            "balls": balls,
            "fours": fours,
            "sixes": sixes,
            "strikeRate": sr,
        }

    bowler = None
    shown = st.bowler if st.bowler is not None else st.prev_bowler
    if shown is not None and str(shown) in st.bowl:
        lb, runs, wk, wd, nb = st.bowl[str(shown)]
        bowler = {**_player(ft, shown), "overs": overs_str(lb), "runs": runs, "wickets": wk}

    return {
        "game": st.game_no,
        "innings": st.innings,
        "status": "finished" if st.finished else "live",
        "result": st.result,
        "battingTeam": {"name": TEAMS[bt]["name"], "short": TEAMS[bt]["short"]},
        "bowlingTeam": {"name": TEAMS[ft]["name"], "short": TEAMS[ft]["short"]},
        "score": {
            "runs": st.runs,
            "wickets": st.wkts,
            "overs": overs_str(st.legal),
            "legalBalls": st.legal,
            "extras": st.extras,
            "runRate": run_rate(st.runs, st.legal),
        },
        "target": st.target,
        "requiredRate": required_rate(st),
        "firstInnings": (
            {
                "team": TEAMS[st.first["team"]]["short"],
                "runs": st.first["runs"],
                "wickets": st.first["wkts"],
                "overs": overs_str(st.first["legal"]),
            }
            if st.first
            else None
        ),
        "striker": None if st.finished else batter(st.striker),
        "nonStriker": None if st.finished else batter(st.non_striker),
        "bowler": bowler,
        "freeHit": st.free_hit,
    }


def balls_with_commentary(match_id: str):
    """SELECT (Ball, Commentary|None) for a match; callers add filters and ordering."""
    from sqlalchemy import and_, select

    from app.models import Ball, Commentary

    on = and_(Commentary.match_id == Ball.match_id, Commentary.seq == Ball.seq)
    return select(Ball, Commentary).outerjoin(Commentary, on).where(Ball.match_id == match_id)
