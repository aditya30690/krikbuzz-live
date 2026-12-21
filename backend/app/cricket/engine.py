"""Pure T20 scoring engine and delivery sampler (no I/O, fully deterministic given an RNG).

Rules implemented:
- 20 overs of 6 legal balls; innings ends at 10 wickets, 120 legal balls, or target reached.
- Wide: 1 penalty (+ runs run / boundary); not legal, not a ball faced; charged to bowler.
- No-ball: 1 penalty + runs off the bat, not a legal ball, IS a ball faced, charged to bowler;
  the next delivery is a free hit (only run-out possible); a wide on a free hit keeps the free hit.
- Byes / leg-byes: legal ball faced, runs to extras, NOT charged to the bowler.
- Odd runs actually run swap strike; strike swaps at the end of every over.
- Wickets: bowled/caught/lbw/stumped credited to the bowler; run out is not.
  The new batter takes the dismissed batter's end (on strike after a caught, per 2022 Laws).
- Bowlers: max 4 overs, never two overs in a row.
"""

from __future__ import annotations

import random
from dataclasses import asdict, dataclass, field

from app.cricket.teams import BOWLER_POSITIONS, TEAMS

OVERS = 20
BALLS_PER_OVER = 6
MAX_LEGAL = OVERS * BALLS_PER_OVER
MAX_BOWLER_OVERS = 4
EXTRA_TYPES = ("wide", "noball", "bye", "legbye")
CREDITED_WICKETS = ("bowled", "caught", "lbw", "stumped")
WICKET_KINDS = (*CREDITED_WICKETS, "run out")
FORCEABLE = (
    "dot",
    "single",
    "two",
    "three",
    "four",
    "six",
    "wicket",
    "wide",
    "noball",
    "bye",
    "legbye",
)


@dataclass
class Outcome:
    runs_bat: int = 0
    extra_type: str | None = None
    extra_runs: int = 0  # wide/noball: penalty + runs run; bye/legbye: runs
    wicket_kind: str | None = None
    boundary: bool = False  # runs reached the rope (no running, no strike change)

    def validate(self, free_hit: bool) -> None:
        assert self.extra_type in (None, *EXTRA_TYPES)
        assert 0 <= self.runs_bat <= 6 and self.runs_bat != 5
        if self.extra_type in ("wide", "bye", "legbye"):
            assert self.runs_bat == 0
        if self.extra_type in ("wide", "noball"):
            assert self.extra_runs >= 1
        if self.extra_type in ("bye", "legbye"):
            assert self.extra_runs >= 1
        if self.extra_type is None:
            assert self.extra_runs == 0
        if self.wicket_kind:
            assert self.wicket_kind in WICKET_KINDS
            if free_hit or self.extra_type in ("wide", "noball"):
                assert self.wicket_kind == "run out", "only run out on a free hit / no-ball / wide"


@dataclass
class GameState:
    game_no: int
    batting_first: int  # team index 0/1
    innings: int = 1
    target: int | None = None
    runs: int = 0
    wkts: int = 0
    legal: int = 0
    extras: int = 0
    striker: int = 0
    non_striker: int = 1
    next_in: int = 2
    bowler: int | None = None
    prev_bowler: int | None = None
    free_hit: bool = False
    # per batter (batting order index): [runs, balls, fours, sixes, out_kind or None]
    bat: list[list] = field(default_factory=lambda: [[0, 0, 0, 0, None] for _ in range(11)])
    # per bowler position (str key for JSON): [legal_balls, runs, wkts, wides, noballs]
    bowl: dict[str, list[int]] = field(default_factory=dict)
    first: dict | None = None  # first-innings totals once complete
    result: str | None = None
    finished: bool = False

    # ---- derived ----
    @property
    def batting_team(self) -> int:
        return self.batting_first if self.innings == 1 else 1 - self.batting_first

    @property
    def bowling_team(self) -> int:
        return 1 - self.batting_team

    def to_json(self) -> dict:
        return asdict(self)

    @classmethod
    def from_json(cls, d: dict) -> GameState:
        return cls(**d)


def new_game(game_no: int, batting_first: int) -> GameState:
    return GameState(game_no=game_no, batting_first=batting_first)


def overs_str(legal: int) -> str:
    return f"{legal // BALLS_PER_OVER}.{legal % BALLS_PER_OVER}"


def run_rate(runs: int, legal: int) -> float:
    return round(runs * BALLS_PER_OVER / legal, 2) if legal else 0.0


def required_rate(st: GameState) -> float | None:
    if st.innings != 2 or st.target is None or st.finished:
        return None
    left = MAX_LEGAL - st.legal
    need = st.target - st.runs
    return round(need * BALLS_PER_OVER / left, 2) if left > 0 else None


# ---------------------------------------------------------------- bowler choice
def _choose_bowler(st: GameState, rng: random.Random) -> int:
    def overs(p: int) -> int:
        return st.bowl.get(str(p), [0])[0] // BALLS_PER_OVER

    eligible = [p for p in BOWLER_POSITIONS if p != st.prev_bowler and overs(p) < MAX_BOWLER_OVERS]
    # Least-used first keeps the 5x4 quota always satisfiable; random tie-break for variety.
    least = min(overs(p) for p in eligible)
    return rng.choice([p for p in eligible if overs(p) == least])


# ---------------------------------------------------------------- sampler
_WICKET_WEIGHTS = (("caught", 55), ("bowled", 20), ("lbw", 13), ("run out", 7), ("stumped", 5))


def _pick(rng: random.Random, weights: dict[str, float]) -> str:
    keys = list(weights)
    return rng.choices(keys, weights=[max(weights[k], 0.01) for k in keys])[0]


def _bat_weights(st: GameState) -> dict[str, float]:
    over = st.legal // BALLS_PER_OVER
    w = {"0": 34.0, "1": 36.0, "2": 8.0, "3": 1.0, "4": 11.0, "6": 5.0, "W": 5.0}
    if over < 6:  # powerplay: field up
        w["4"] += 3
        w["0"] += 2
        w["1"] -= 5
    elif over >= 16:  # death overs
        w["6"] += 4
        w["W"] += 2
        w["1"] -= 3
        w["0"] -= 3
    pos = st.striker
    if pos >= 8:  # tail-enders
        w["W"] *= 2.2
        w["4"] *= 0.6
        w["6"] *= 0.5
    elif pos >= 6:
        w["W"] *= 1.3
    rrr = required_rate(st)
    if rrr is not None and rrr > 10:
        w["6"] *= 1.4
        w["W"] *= 1.3
    return w


def sample_outcome(st: GameState, rng: random.Random, forced: str | None = None) -> Outcome:
    if forced is not None:
        return _forced(st, rng, forced)
    r = rng.random()
    if r < 0.035:
        ran = rng.choices((0, 1, 4), weights=(95, 3, 2))[0]
        return Outcome(extra_type="wide", extra_runs=1 + ran, boundary=ran == 4)
    if r < 0.043:
        bat = _pick(rng, {k: v for k, v in _bat_weights(st).items() if k != "W"})
        return Outcome(runs_bat=int(bat), extra_type="noball", extra_runs=1, boundary=bat in "46")
    if r < 0.051:
        runs = rng.choices((1, 4), weights=(80, 20))[0]
        return Outcome(extra_type="legbye", extra_runs=runs, boundary=runs == 4)
    if r < 0.057:
        runs = rng.choices((1, 4), weights=(85, 15))[0]
        return Outcome(extra_type="bye", extra_runs=runs, boundary=runs == 4)

    pick = _pick(rng, _bat_weights(st))
    if pick == "W":
        kind = rng.choices(
            [k for k, _ in _WICKET_WEIGHTS], weights=[w for _, w in _WICKET_WEIGHTS]
        )[0]
        if st.free_hit and kind != "run out":
            return Outcome()  # free hit: the "dismissal" does not count
        return Outcome(wicket_kind=kind)
    runs = int(pick)
    return Outcome(runs_bat=runs, boundary=runs in (4, 6))


def _forced(st: GameState, rng: random.Random, forced: str) -> Outcome:
    simple = {"dot": 0, "single": 1, "two": 2, "three": 3, "four": 4, "six": 6}
    if forced in simple:
        runs = simple[forced]
        return Outcome(runs_bat=runs, boundary=runs in (4, 6))
    if forced == "wicket":
        kind = "run out" if st.free_hit else rng.choice(CREDITED_WICKETS)
        return Outcome(wicket_kind=kind)
    if forced == "wide":
        return Outcome(extra_type="wide", extra_runs=1)
    if forced == "noball":
        return Outcome(extra_type="noball", extra_runs=1)
    if forced in ("bye", "legbye"):
        return Outcome(extra_type=forced, extra_runs=1)
    raise ValueError(f"unknown forced outcome: {forced}")


# ---------------------------------------------------------------- apply
def apply(st: GameState, o: Outcome, rng: random.Random) -> dict:
    """Apply one delivery to `st` (mutated) and return the delivery record."""
    if st.finished:
        raise ValueError("game already finished")
    o.validate(st.free_hit)
    if st.bowler is None:
        st.bowler = _choose_bowler(st, rng)

    legal = o.extra_type not in ("wide", "noball")
    total = o.runs_bat + o.extra_runs
    striker, non_striker, bowler = st.striker, st.non_striker, st.bowler
    over_idx, ball_no = st.legal // BALLS_PER_OVER, st.legal % BALLS_PER_OVER + 1
    was_free_hit = st.free_hit

    # team
    st.runs += total
    st.extras += o.extra_runs
    # batter
    b = st.bat[striker]
    if o.extra_type != "wide":
        b[1] += 1
    b[0] += o.runs_bat
    if o.boundary and o.runs_bat == 4:
        b[2] += 1
    if o.boundary and o.runs_bat == 6:
        b[3] += 1
    # bowler: [legal_balls, runs, wkts, wides, noballs]
    bw = st.bowl.setdefault(str(bowler), [0, 0, 0, 0, 0])
    if legal:
        bw[0] += 1
        st.legal += 1
    bw[1] += o.runs_bat + (o.extra_runs if o.extra_type in ("wide", "noball") else 0)
    if o.extra_type == "wide":
        bw[3] += 1
    elif o.extra_type == "noball":
        bw[4] += 1

    # wicket
    player_out = None
    if o.wicket_kind:
        player_out = striker
        st.bat[striker][4] = o.wicket_kind
        st.wkts += 1
        if o.wicket_kind in CREDITED_WICKETS:
            bw[2] += 1
        if st.wkts < 10:
            st.striker = st.next_in
            st.next_in += 1

    # strike rotation for runs actually run (not boundaries, not penalty runs)
    if not o.boundary:
        if o.extra_type == "wide":
            ran = o.extra_runs - 1
        elif o.extra_type in ("bye", "legbye"):
            ran = o.extra_runs
        else:
            ran = o.runs_bat
        if ran % 2 == 1:
            st.striker, st.non_striker = st.non_striker, st.striker

    st.free_hit = o.extra_type == "noball" or (was_free_hit and o.extra_type == "wide")

    marker = None
    over_done = legal and st.legal % BALLS_PER_OVER == 0
    if over_done:
        st.striker, st.non_striker = st.non_striker, st.striker
        st.prev_bowler, st.bowler = bowler, None
        marker = "over_end"

    innings_done = (
        st.wkts == 10
        or st.legal == MAX_LEGAL
        or (st.innings == 2 and st.target is not None and st.runs >= st.target)
    )
    record = {
        "game_no": st.game_no,
        "innings": st.innings,
        "batting_team": st.batting_team,
        "over": over_idx,
        "ball": ball_no,
        "legal": legal,
        "batter": striker,
        "non_striker": non_striker,
        "bowler": bowler,
        "runs_bat": o.runs_bat,
        "extra_type": o.extra_type,
        "extra_runs": o.extra_runs,
        "boundary": o.boundary,
        "wicket_kind": o.wicket_kind,
        "player_out": player_out,
        "free_hit": was_free_hit,
        "score_runs": st.runs,
        "score_wkts": st.wkts,
        "score_legal": st.legal,
        "marker": marker,
        "result": None,
    }
    if innings_done:
        record["marker"] = _end_innings(st)
        record["result"] = st.result
    return record


def _end_innings(st: GameState) -> str:
    if st.innings == 1:
        st.first = {"team": st.batting_team, "runs": st.runs, "wkts": st.wkts, "legal": st.legal}
        st.target = st.runs + 1
        fresh = new_game(st.game_no, st.batting_first)
        fresh.innings, fresh.target, fresh.first = 2, st.target, st.first
        st.__dict__.update(fresh.__dict__)
        return "innings_end"
    chasing, defending = TEAMS[st.batting_team]["name"], TEAMS[st.bowling_team]["name"]
    if st.runs >= st.target:
        st.result = f"{chasing} won by {10 - st.wkts} wickets"
    elif st.runs == st.target - 1:
        st.result = "Match tied"
    else:
        st.result = f"{defending} won by {st.target - 1 - st.runs} runs"
    st.finished = True
    return "match_end"


def play_delivery(st: GameState, rng: random.Random, forced: str | None = None) -> dict:
    return apply(st, sample_outcome(st, rng, forced), rng)
