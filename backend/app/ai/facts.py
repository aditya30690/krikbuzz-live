"""Verified match facts, computed from the stored balls (the source of record).

Every AI answer and summary is built from these facts, each with an id (F1, F2, ...), so
an answer can be checked against exactly the facts it cites.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from sqlalchemy import select

from app.cricket.engine import BALLS_PER_OVER, GameState, overs_str, run_rate
from app.cricket.teams import TEAMS
from app.models import Ball, Game, MatchState


def ordinal(n: int) -> str:
    suffix = "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suffix}"


@dataclass
class Bat:
    name: str
    runs: int = 0
    balls: int = 0
    fours: int = 0
    sixes: int = 0
    out: str | None = None

    @property
    def sr(self) -> float:
        return round(self.runs * 100 / self.balls, 1) if self.balls else 0.0


@dataclass
class Bowl:
    name: str
    legal: int = 0
    runs: int = 0
    wkts: int = 0
    wides: int = 0
    noballs: int = 0

    @property
    def econ(self) -> float:
        return run_rate(self.runs, self.legal)


@dataclass
class Innings:
    no: int
    team: int
    runs: int = 0
    wkts: int = 0
    legal: int = 0
    bat: dict[int, Bat] = field(default_factory=dict)
    bowl: dict[int, Bowl] = field(default_factory=dict)
    extras: dict[str, int] = field(
        default_factory=lambda: {"wide": 0, "noball": 0, "bye": 0, "legbye": 0}
    )
    fours: int = 0
    sixes: int = 0
    fow: list[str] = field(default_factory=list)
    overs: dict[int, int] = field(default_factory=dict)  # over index -> runs
    over_bowler: dict[int, str] = field(default_factory=dict)
    last: list[str] = field(default_factory=list)
    partnership_runs: int = 0
    partnership_balls: int = 0
    complete: bool = False

    @property
    def short(self) -> str:
        return TEAMS[self.team]["short"]


def build_innings(rows: list[Ball]) -> dict[int, Innings]:
    inns: dict[int, Innings] = {}
    for b in rows:
        i = inns.setdefault(b.innings, Innings(b.innings, b.batting_team))
        bt, ft = TEAMS[b.batting_team]["players"], TEAMS[1 - b.batting_team]["players"]
        bat = i.bat.setdefault(b.batter, Bat(bt[b.batter]))
        i.bat.setdefault(b.non_striker, Bat(bt[b.non_striker]))
        bw = i.bowl.setdefault(b.bowler, Bowl(ft[b.bowler]))
        total = b.runs_bat + b.extra_runs
        i.runs, i.wkts, i.legal = b.score_runs, b.score_wkts, b.score_legal
        if b.extra_type != "wide":
            bat.balls += 1
        bat.runs += b.runs_bat
        if b.boundary and b.runs_bat == 4:
            bat.fours += 1
            i.fours += 1
        if b.boundary and b.runs_bat == 6:
            bat.sixes += 1
            i.sixes += 1
        if b.legal:
            bw.legal += 1
        if b.extra_type in ("wide", "noball"):
            bw.runs += total
            bw.wides += b.extra_type == "wide"
            bw.noballs += b.extra_type == "noball"
        else:
            bw.runs += b.runs_bat
        if b.extra_type:
            i.extras[b.extra_type] += b.extra_runs
        i.overs[b.over] = i.overs.get(b.over, 0) + total
        i.over_bowler[b.over] = bw.name
        i.partnership_runs += total
        i.partnership_balls += b.legal
        label = f"{b.over}.{b.ball}"
        if b.wicket_kind:
            out = i.bat.setdefault(b.player_out, Bat(bt[b.player_out]))
            out.out = b.wicket_kind
            if b.wicket_kind != "run out":
                bw.wkts += 1
            i.fow.append(
                f"{b.score_wkts}-{b.score_runs} ({out.name}, {overs_str(b.score_legal)} overs)"
            )
            i.partnership_runs = i.partnership_balls = 0
        what = (
            f"WICKET ({b.wicket_kind})"
            if b.wicket_kind
            else (
                b.extra_type
                or (
                    "SIX"
                    if b.boundary and b.runs_bat == 6
                    else "FOUR"
                    if b.boundary
                    else f"{total} run(s)"
                )
            )
        )
        i.last = (i.last + [f"{label} {what}"])[-6:]
        if b.marker in ("innings_end", "match_end"):
            i.complete = True
    return inns


@dataclass
class Facts:
    items: list[tuple[str, str]]  # (id, text)
    innings: dict[int, Innings]
    state: GameState
    previous_result: str | None

    def text(self) -> str:
        return "\n".join(f"{fid}: {t}" for fid, t in self.items)

    def by_id(self) -> dict[str, str]:
        return dict(self.items)


def facts_from(
    rows: list[Ball], st: GameState, previous_result: str | None, last_seq: int
) -> Facts:
    inns = build_innings(rows)
    items: list[str] = []
    a, b = TEAMS[0], TEAMS[1]
    items.append(
        f"Match: {a['name']} ({a['short']}) vs {b['name']} ({b['short']}), "
        f"game {st.game_no} of the always-live demo series, T20 (20 overs a side). Status: "
        + (f"finished, {st.result}." if st.finished else f"live, innings {st.innings}.")
    )
    if previous_result:
        items.append(f"Previous game result: {previous_result}.")
    for no in sorted(inns):
        i = inns[no]
        tag = f"Innings {no} ({i.short} batting{', complete' if i.complete else ''})"
        line = (
            f"{tag}: {i.short} {i.runs}/{i.wkts} in {overs_str(i.legal)} overs, "
            f"run rate {run_rate(i.runs, i.legal)}."
        )
        if no == 2 and st.target and not i.complete:
            need, left = st.target - i.runs, 120 - i.legal
            rr = round(need * BALLS_PER_OVER / left, 2) if left else None
            line += f" Target {st.target}: need {need} runs from {left} balls, required rate {rr}."
        elif no == 2 and st.target:
            line += f" Target was {st.target}."
        items.append(line)
        at_crease = set()
        if not i.complete and no == st.innings and not st.finished:
            at_crease = {st.striker, st.non_striker}
        for idx, bt in sorted(i.bat.items(), key=lambda kv: kv[0]):
            if bt.balls == 0 and bt.out is None and idx not in at_crease:
                continue
            status = (
                f"out ({bt.out})"
                if bt.out
                else ("not out, on strike" if idx == st.striker and idx in at_crease else "not out")
            )
            items.append(
                f"Innings {no} batting: {bt.name} ({i.short}) {bt.runs} runs off {bt.balls} balls, "
                f"{bt.fours} fours, {bt.sixes} sixes, strike rate {bt.sr}, {status}."
            )
        bowl_team = TEAMS[1 - i.team]["short"]
        for bw in i.bowl.values():
            items.append(
                f"Innings {no} bowling: {bw.name} ({bowl_team}) {overs_str(bw.legal)} overs, "
                f"{bw.wkts} wickets for {bw.runs} runs, economy {bw.econ}, {bw.wides} wides, "
                f"{bw.noballs} no-balls."
            )
        e = i.extras
        items.append(
            f"Innings {no} extras: {sum(e.values())} (wides {e['wide']}, no-balls {e['noball']}, "
            f"byes {e['bye']}, leg-byes {e['legbye']}). "
            f"Boundaries: {i.fours} fours, {i.sixes} sixes."
        )
        if i.fow:
            items.append(f"Innings {no} fall of wickets: {', '.join(i.fow)}.")
        if i.overs:
            best = max(i.overs, key=lambda o: (i.overs[o], -o))
            per = ", ".join(f"{ordinal(o + 1)}: {r}" for o, r in sorted(i.overs.items()))
            items.append(f"Innings {no} runs per over: {per}.")
            items.append(
                f"Innings {no} most expensive over: the {ordinal(best + 1)} over, bowled by "
                f"{i.over_bowler[best]}, {i.overs[best]} runs."
            )
        if not i.complete and no == st.innings and not st.finished:
            items.append(
                f"Current partnership: {i.partnership_runs} runs off {i.partnership_balls} balls."
            )
            if bw := st.bowler if st.bowler is not None else st.prev_bowler:
                items.append(f"Current or last bowler: {TEAMS[1 - i.team]['players'][bw]}.")
        if i.last:
            items.append(f"Innings {no} last deliveries (over.ball): {'; '.join(i.last)}.")
    items.append(f"Data is complete up to delivery sequence {last_seq}.")
    return Facts([(f"F{n}", t) for n, t in enumerate(items, 1)], inns, st, previous_result)


async def load_facts(db, match_id: str, game_no: int | None = None) -> Facts:
    state_row = await db.get(MatchState, match_id)
    st = GameState.from_json(state_row.state)
    g = game_no or st.game_no
    rows = list(
        (
            await db.scalars(
                select(Ball).where(Ball.match_id == match_id, Ball.game_no == g).order_by(Ball.seq)
            )
        ).all()
    )
    prev = await db.scalar(
        select(Game.result).where(Game.match_id == match_id, Game.game_no == g - 1)
    )
    return facts_from(rows, st, prev, state_row.last_seq)
