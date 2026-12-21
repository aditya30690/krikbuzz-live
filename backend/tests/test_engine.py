"""Pure scoring-engine tests: individual cricket rules plus invariants over many full games."""

import random

import pytest

from app.cricket.engine import (
    MAX_LEGAL,
    GameState,
    Outcome,
    apply,
    new_game,
    overs_str,
    play_delivery,
    required_rate,
    run_rate,
)

RNG = random.Random(1)


def st() -> GameState:
    return new_game(1, 0)


def play(s: GameState, **kw) -> dict:
    return apply(s, Outcome(**kw), RNG)


def dots(s: GameState, n: int) -> None:
    for _ in range(n):
        play(s)


# ---------------------------------------------------------------- basics
def test_overs_and_run_rate_helpers():
    assert overs_str(0) == "0.0" and overs_str(75) == "12.3" and overs_str(120) == "20.0"
    assert run_rate(0, 0) == 0.0 and run_rate(30, 18) == 10.0 and run_rate(10, 4) == 15.0


def test_zero_based_over_and_ball_labels():
    s = st()
    first = play(s, runs_bat=1)
    assert (first["over"], first["ball"]) == (0, 1)
    dots(s, 5)
    nxt = play(s)
    assert (nxt["over"], nxt["ball"]) == (1, 1)


def test_over_has_six_legal_balls_even_with_extras():
    s = st()
    play(s, extra_type="wide", extra_runs=1)
    play(s, extra_type="noball", extra_runs=1)
    dots(s, 5)
    assert s.legal == 5 and s.bowler is not None
    rec = play(s)
    assert rec["marker"] == "over_end" and s.legal == 6 and s.bowler is None


# ---------------------------------------------------------------- extras
def test_wide():
    s = st()
    bowler_runs_before = 0
    rec = play(s, extra_type="wide", extra_runs=1)
    assert not rec["legal"] and s.legal == 0 and s.runs == 1 and s.extras == 1
    assert s.bat[0][1] == 0  # not a ball faced
    assert s.bowl[str(rec["bowler"])][1] == bowler_runs_before + 1  # charged to bowler
    assert (rec["over"], rec["ball"]) == (0, 1)  # re-bowled: label stays 0.1


def test_wide_with_run_swaps_strike_and_wide_boundary_does_not():
    s = st()
    play(s, extra_type="wide", extra_runs=2)  # 1 penalty + 1 run
    assert (s.striker, s.non_striker) == (1, 0) and s.runs == 2
    play(s, extra_type="wide", extra_runs=5, boundary=True)
    assert (s.striker, s.non_striker) == (1, 0) and s.runs == 7


def test_no_ball_then_free_hit():
    s = st()
    rec = play(s, runs_bat=4, extra_type="noball", extra_runs=1, boundary=True)
    assert not rec["legal"] and s.runs == 5 and s.extras == 1
    assert s.bat[0][:3] == [4, 1, 1]  # batter credited 4, ball faced, a four
    assert s.bowl[str(rec["bowler"])][1] == 5  # bowler charged penalty + bat runs
    assert s.free_hit
    with pytest.raises(AssertionError):
        play(s, wicket_kind="bowled")  # not allowed on a free hit
    s.free_hit = True
    play(s, extra_type="wide", extra_runs=1)
    assert s.free_hit  # wide on a free hit keeps the free hit
    rec = play(s)
    assert rec["free_hit"] and not s.free_hit


def test_byes_and_leg_byes_not_charged_to_bowler():
    s = st()
    rec = play(s, extra_type="legbye", extra_runs=1)
    assert rec["legal"] and s.legal == 1 and s.runs == 1 and s.extras == 1
    assert s.bat[0][:2] == [0, 1]  # ball faced, no runs to batter
    assert s.bowl[str(rec["bowler"])][1] == 0
    assert (s.striker, s.non_striker) == (1, 0)
    play(s, extra_type="bye", extra_runs=4, boundary=True)
    assert s.runs == 5 and (s.striker, s.non_striker) == (1, 0)


# ---------------------------------------------------------------- strike & wickets
def test_strike_rotation():
    s = st()
    play(s, runs_bat=1)
    assert s.striker == 1
    play(s, runs_bat=2)
    assert s.striker == 1
    play(s, runs_bat=3)
    assert s.striker == 0
    play(s, runs_bat=4, boundary=True)
    assert s.striker == 0


def test_single_off_last_ball_keeps_strike_next_over():
    s = st()
    dots(s, 5)
    play(s, runs_bat=1)  # cross, then end-of-over swap: same batter faces again
    assert s.striker == 0


def test_wicket_brings_new_batter_and_credits_bowler():
    s = st()
    rec = play(s, wicket_kind="caught")
    assert rec["player_out"] == 0 and s.wkts == 1 and s.striker == 2 and s.next_in == 3
    assert s.bat[0][4] == "caught" and s.bowl[str(rec["bowler"])][2] == 1
    rec = play(s, wicket_kind="run out")
    assert s.bowl[str(rec["bowler"])][2] == 1  # run out not credited


def test_ten_wickets_end_innings_and_set_target():
    s = st()
    play(s, runs_bat=4, boundary=True)
    for _ in range(10):
        rec = play(s, wicket_kind="bowled")
    assert rec["marker"] == "innings_end"
    assert s.innings == 2 and s.target == 5 and s.runs == 0 and s.first["wkts"] == 10


def test_twenty_overs_end_innings_and_bowler_quota():
    s = st()
    for _ in range(MAX_LEGAL - 1):
        play(s)
    rec = play(s)
    assert rec["marker"] == "innings_end" and s.innings == 2


def test_chase_ends_as_soon_as_target_passed():
    s = st()
    s.innings, s.target = 2, 4
    play(s, runs_bat=2)
    rec = play(s, runs_bat=2)
    assert rec["marker"] == "match_end" and s.finished
    assert s.result.endswith("won by 10 wickets")
    with pytest.raises(ValueError):
        play(s)


def test_defending_team_wins_by_runs_and_tie():
    s = st()
    s.innings, s.target = 2, 10
    for _ in range(MAX_LEGAL):
        play(s)
    assert s.result.endswith("won by 9 runs")
    t = st()
    t.innings, t.target = 2, 2
    play(t, runs_bat=1)
    for _ in range(MAX_LEGAL - 1):
        play(t)
    assert t.result == "Match tied"


def test_required_rate():
    s = st()
    s.innings, s.target, s.runs, s.legal = 2, 181, 90, 60
    assert required_rate(s) == 9.1


# ---------------------------------------------------------------- invariants over full games
@pytest.mark.parametrize("seed", range(300))
def test_full_game_invariants(seed):
    rng = random.Random(seed)
    s = new_game(1, seed % 2)
    innings_records: dict[int, list[dict]] = {1: [], 2: []}
    snapshots = {}
    while not s.finished:
        inn = s.innings
        rec = play_delivery(s, rng)
        innings_records[inn].append(rec)
        if rec["marker"] in ("innings_end", "match_end"):
            snapshots[inn] = rec
    for recs in innings_records.values():
        last = recs[-1]
        legal = sum(r["legal"] for r in recs)
        total = sum(r["runs_bat"] + r["extra_runs"] for r in recs)
        assert last["score_legal"] == legal <= MAX_LEGAL
        assert last["score_runs"] == total
        assert last["score_wkts"] == sum(r["wicket_kind"] is not None for r in recs) <= 10
        # bowler quotas: <= 4 overs each, never consecutive overs
        over_bowler = {}
        for r in recs:
            assert over_bowler.setdefault(r["over"], r["bowler"]) == r["bowler"]
        counts = {}
        for o in sorted(over_bowler):
            counts[over_bowler[o]] = counts.get(over_bowler[o], 0) + 1
            if o - 1 in over_bowler:
                assert over_bowler[o] != over_bowler[o - 1]
        assert max(counts.values()) <= 4
        # free hits never produce non-run-out dismissals
        for r in recs:
            if r["free_hit"] and r["wicket_kind"]:
                assert r["wicket_kind"] == "run out"
    # result consistent with scores
    first, second = snapshots[1], snapshots[2]
    target = first["score_runs"] + 1
    if second["score_runs"] >= target:
        assert "wickets" in s.result
    elif second["score_runs"] == target - 1:
        assert s.result == "Match tied"
    else:
        assert s.result.endswith(f"won by {target - 1 - second['score_runs']} runs")
