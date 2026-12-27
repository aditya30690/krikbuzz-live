"""One line of commentary for EVERY delivery, without ever delaying the live score.

Look-ahead batching: the simulator is deterministic (RNG seeded by match and seq), so the
leader projects the next deliveries from the current state and asks the LLM for all of
their lines in ONE call, well before they are bowled. When a ball is bowled, its line is
looked up in memory (a fingerprint must match exactly) and stored in the same transaction
as the ball. ~575 calls/day instead of ~34,500.

Grounding: each AI line may only use numbers and player names present in that ball's data;
anything else is rejected and replaced by a deterministic template line, which is stored
and sent with source="template" so fans can see it is not AI.
"""

from __future__ import annotations

import asyncio
import copy
import json
import logging
import os
import random
import re
from types import SimpleNamespace

from app.ai.llm import LLM, AIUnavailable
from app.cricket.engine import GameState, new_game, play_delivery
from app.cricket.teams import TEAMS
from app.cricket.views import ball_json

log = logging.getLogger("krikbuzz.commentary")

# deliveries per LLM call (~5 minutes of play; ~288 calls/day; ~5.9K tokens < 8K TPM). A slow
# local model uses smaller batches (COMMENTARY_BATCH / COMMENTARY_LOW_WATER in the environment).
BATCH = int(os.environ.get("COMMENTARY_BATCH", "120"))
LOW_WATER = int(os.environ.get("COMMENTARY_LOW_WATER", "40"))  # refill below this many lines
# Plan no closer than this many balls ahead. A model slower than the cadence (CPU-only local
# model: ~4 s per line vs a ball every 2.5 s) must write for a ball it can still reach in time.
LEAD = int(os.environ.get("COMMENTARY_LEAD", "1"))
MAX_LEN = 160
# A CPU-capped local model writes ~2 tokens/s: a shorter line (<= 10 words, 90 chars) costs ~40%
# fewer output tokens, so more key deliveries get their AI line in time.
LOCAL_MAX_LEN = 90
# Spend the model only on key deliveries (FOUR, SIX, WICKET, end of an innings); every other ball
# gets its labelled template at once. For a CPU-only model on a burstable VM: writing a line for
# every ball kept the model busy around the clock, used up the VM's CPU credits and slowed every
# AI feature ~10x (27 Dec). With this, Ask, moderation and summaries get the CPU when fans need it.
KEY_ONLY = os.environ.get("COMMENTARY_KEY_ONLY", "").lower() in ("1", "true", "yes")


def key_delivery(b: dict) -> bool:
    return bool(
        b.get("event") in ("FOUR", "SIX", "WICKET")
        or b.get("wicket")
        or b.get("marker") in ("innings_end", "match_end")
    )


# ---------------------------------------------------------------- projection
def project(match_id: str, state: dict, last_seq: int, upto_seq: int) -> list[dict]:
    """Deliveries last_seq+1..upto_seq exactly as Simulator.bowl would produce them
    (assuming no admin-forced balls in between)."""
    # Deep copy: from_json is shallow, and playing deliveries mutated the snapshot's nested
    # dicts, so every later projection from the same snapshot started from a corrupted state and
    # its lines no longer matched the balls actually bowled (silently lost as templates).
    st = GameState.from_json(copy.deepcopy(state))
    out = []
    for seq in range(last_seq + 1, upto_seq + 1):
        if st.finished:
            st = new_game(st.game_no + 1, 1 - st.batting_first)
        rec = play_delivery(st, random.Random(f"{match_id}:{seq}"))  # noqa: S311
        result = rec.pop("result")
        b = ball_json(match_id, SimpleNamespace(seq=seq, created_at=None, **rec), ts_ms=0)
        if result:
            b["result"] = result
        out.append(b)
    return out


def fingerprint(b: dict) -> tuple:
    ex = b.get("extras") or {}
    wk = b.get("wicket") or {}
    return (
        b["seq"], b["game"], b["innings"], b["over"], b["ball"], b["batter"]["id"],
        b["bowler"]["id"], b["runsBat"], ex.get("type"), ex.get("runs"), wk.get("kind"),
        b["score"]["runs"], b["score"]["wickets"],
    )  # fmt: skip


# ---------------------------------------------------------------- ball facts
def _surname(p: dict | None) -> str:
    return p["name"].split()[-1] if p else ""


def outcome(b: dict) -> str:
    ex, wk = b.get("extras"), b.get("wicket")
    if wk:
        return f"WICKET {wk['kind']}, {wk['playerOut']['name']} out"
    if ex and ex["type"] == "wide":
        return f"wide, {ex['runs']} extra" + (" (to the boundary)" if b["boundary"] else "")
    if ex and ex["type"] == "noball":
        bat = f", {b['runsBat']} off the bat" if b["runsBat"] else ""
        return f"no-ball{bat}, free hit next"
    if ex:
        return f"{'leg-bye' if ex['type'] == 'legbye' else 'bye'}, {ex['runs']} run(s)"
    if b["event"] in ("FOUR", "SIX"):
        return b["event"]
    return "dot ball" if b["runs"] == 0 else f"{b['runs']} run(s)"


def ball_line(b: dict) -> str:
    tail = []
    if b.get("freeHit"):
        tail.append("this was a free hit")
    if b.get("marker") == "over_end":
        tail.append("end of over")
    if b.get("marker") in ("innings_end", "match_end"):
        tail.append(b.get("result") or "innings over")
    s = b["score"]
    return (
        f"{b['seq']}|{b['label']}|bowler {b['bowler']['name']}, batter {b['batter']['name']}"
        f"|{outcome(b)}"
        f"|{b['battingTeam']} {s['runs']}/{s['wickets']}" + (f"|{'; '.join(tail)}" if tail else "")
    )


_NUM = re.compile(r"\d+(?:\.\d+)?")
_WORDS = (
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen "
    "fifteen sixteen seventeen eighteen nineteen twenty"
).split()
_WORD_NUM = {w: str(i) for i, w in enumerate(_WORDS)} | {
    "fifty": "50", "half-century": "50", "century": "100", "hundred": "100", "double": "2",
    "triple": "3", "twice": "2", "thrice": "3",
}  # fmt: skip
_WORD_RE = re.compile(r"\b(" + "|".join(map(re.escape, _WORD_NUM)) + r")\b", re.I)


def numbers(text: str) -> set[str]:
    """Every number a text states, in digits or words ("three", "fifty", "century")."""
    return set(_NUM.findall(text)) | {_WORD_NUM[m.lower()] for m in _WORD_RE.findall(text)}


_ALL_PLAYERS = {p for t in TEAMS for p in t["players"]}


_BAT_VERBS = (
    "hits|hit|smashes|smash|scores|score|drives|pulls|cuts|flicks|sweeps|slogs|launches|"
    "clears|lofts|nudges|works|pushes|steers|guides|glances|punches|edges|runs|races|takes|"
    "picks|adds|blasts|hammers|whips|crashes|dabs|taps|defends|blocks|survives|departs|falls|"
    "unleashes|rockets|clubs|thumps|smacks|muscles|carves|moves|reaches"
)
_BOWL_VERBS = "bowls|bowled|delivers|concedes|strikes|beats|dismisses|removes|sends|spears"


def _acts(surname: str, verbs: str, low: str) -> bool:
    """Does `surname` (optionally followed by one word) directly precede one of `verbs`?"""
    return bool(re.search(rf"\b{re.escape(surname)}\b\W+(?:\w+\W+)?(?:{verbs})\b", low))


_W = {
    "four": re.compile(r"\b(four|boundary|boundaries)\b"),
    "six": re.compile(r"\b(six|sixes|maximum)\b"),
    "wicket": re.compile(r"\b(out(?! of)|wicket|bowled|caught|lbw|stumped|dismiss\w*|departs)\b"),
    "runs": re.compile(r"\b(single|singles|two|three|couple|double|\d+ runs?|scores?|adds?)\b"),
    "dot": re.compile(
        r"\b(dot|no run|nothing|beaten|defends?|blocks?|misses|leaves?)\b"
        r"|\bbeats? (?:the |\w+'?s? )?bat\b"
    ),
    # The data has no fielder or fielding position: "caught at slip" / "taken by X" is invented.
    "fielder": re.compile(r"\b(caught|taken|held) (at|by|in|on)\b"),
    "wide": re.compile(r"\bwides?\b"),
    "noball": re.compile(r"\bno[- ]ball|free hit\b"),
    "bye": re.compile(r"\b(leg[- ])?byes?\b"),
}


def consistent(line: str, b: dict) -> bool:
    """The line must describe THIS delivery's outcome: no four on a dot ball, no wicket that did
    not happen, the right kind of extra. (Small models confuse outcomes; this rejects them.)"""
    low = line.lower()
    has = {k: bool(r.search(low)) for k, r in _W.items()}
    ex, wk, ev = b.get("extras"), b.get("wicket"), b.get("event")
    if bool(wk) != has["wicket"] or has["fielder"]:
        return False
    if ex:
        kind = {"wide": "wide", "noball": "noball"}.get(ex["type"], "bye")
        if any(has[o] for o in ("wide", "noball", "bye") if o != kind):  # wrong kind of extra
            return False
        # A wicket off an extra (run out off a no-ball, stumped off a wide) may name just it.
        return (has[kind] or bool(wk)) and not (has["six"] and ev != "SIX")
    if has["wide"] or has["noball"] or has["bye"]:
        return False
    if ev == "FOUR":
        return has["four"] and not has["six"]
    if ev == "SIX":
        return has["six"] and not (has["four"] and "four" in low.split())
    if has["four"] or has["six"]:
        return False
    if b["runs"] == 0 and not wk:
        return not has["runs"]
    if b["runs"] > 0:
        return not has["dot"] and (b["runs"] == 1 or "single" not in low)
    return True


def grounded(line: str, b: dict) -> bool:
    """Numbers and player names in an AI line must come from this ball's data."""
    if not numbers(line) <= numbers(ball_line(b)):
        return False
    involved = {p["name"] for p in (b["batter"], b["bowler"], b.get("nonStriker")) if p}
    if b.get("wicket"):
        involved.add(b["wicket"]["playerOut"]["name"])
    low = line.lower()
    # Surnames are distinctive; first names like "Harsh" or "Dev" are ordinary words.
    for name in _ALL_PLAYERS - involved:
        if re.search(rf"\b{re.escape(name.lower().split()[-1])}\b", low):
            return False
    # Roles: the bowler never "hits"/"scores"; the batter never "bowls"/"concedes".
    bowler, batter = (b[k]["name"].lower().split()[-1] for k in ("bowler", "batter"))
    bowl_verbs = _BOWL_VERBS
    if (b.get("wicket") or {}).get("kind") == "bowled":  # "Mehta is bowled!" is passive
        bowl_verbs = bowl_verbs.replace("|bowled", "")
    if _acts(bowler, _BAT_VERBS, low) or _acts(batter, bowl_verbs, low):
        return False
    # The team total must never read as a player's own score ("Mehta moves to 31").
    total = str(b["score"]["runs"])
    for p in (b["batter"], b["bowler"], b.get("nonStriker")):
        for part in p["name"].lower().split() if p else ():
            if re.search(rf"\b{re.escape(part)}\b\W+(?:\w+\W+){{0,2}}{total}\b", low):
                return False
    return 0 < len(line) <= MAX_LEN and consistent(line, b)


# ---------------------------------------------------------------- templates (labelled)
_T = {
    "SIX": (
        "{bat} launches it for SIX!",
        "Huge hit from {bat}, that's six.",
        "{bat} clears the rope off {bowl}.",
    ),
    "FOUR": (
        "{bat} finds the boundary. FOUR.",
        "Cracking shot by {bat}, four runs.",
        "{bat} times it beautifully for four.",
    ),
    "WICKET": (
        "OUT! {out} departs, {kind}.",
        "{bowl} strikes! {out} is gone, {kind}.",
        "Wicket! {out} has to walk, {kind}.",
    ),
    "dot": ("Dot ball. {bowl} keeps {bat} quiet.", "{bat} defends, no run.", "Tight from {bowl}."),
    "runs": (
        "{bat} works it away for {runs}.",
        "{runs} to {bat}.",
        "{bat} takes {runs} off {bowl}.",
    ),
    "extra": ("{what} from {bowl}.", "{bowl} concedes {what}."),
}


def template(b: dict) -> str:
    rnd = random.Random(b["seq"])  # noqa: S311 - varied but reproducible wording
    ctx = {"bat": _surname(b["batter"]), "bowl": _surname(b["bowler"]), "runs": b["runs"]}
    if b.get("wicket"):
        key = "WICKET"
        ctx |= {"out": _surname(b["wicket"]["playerOut"]), "kind": b["wicket"]["kind"]}
    elif b.get("extras") and not b["runsBat"]:
        key, ctx["what"] = "extra", outcome(b).split(",")[0].capitalize()
    elif b["event"] in ("SIX", "FOUR"):
        key = b["event"]
    else:
        key = "dot" if b["runs"] == 0 else "runs"
    return rnd.choice(_T[key]).format(**ctx)


# ---------------------------------------------------------------- LLM batch
SYSTEM = (
    "You are a sharp, warm TV cricket commentator. For EACH input line write exactly one "
    "commentary sentence (max 18 words) about that delivery. The batter plays the shot and "
    "scores the runs; the bowler bowls, concedes runs and takes wickets. Never say the bowler "
    "hit or scored. The score on the line is the TEAM total, never a player's. Do not name "
    "fielders or field positions. Describe the batter's shot for runs and boundaries, the "
    "bowler for dots and wickets; mention the team score only at wickets, boundaries and over "
    "ends. Use ONLY facts on that line: "
    "never invent statistics, milestones, records, field positions with numbers, or any name "
    "or number not on that line. Prefer surnames. Vary the wording. Output one line per input "
    "line, formatted `<seq>|<sentence>`, nothing else."
)


def describe(b: dict) -> str:
    """One delivery in plain words (small local models misread the compact line format)."""
    s, ex, wk = b["score"], b.get("extras"), b.get("wicket")
    if wk:
        what = f"WICKET: {wk['playerOut']['name']} is out, {wk['kind']}"
    elif ex:
        what = outcome(b)
    elif b["event"] in ("FOUR", "SIX"):
        what = f"{b['event']} runs to {b['batter']['name']}, hit over or to the boundary"
    elif b["runs"] == 0:
        what = "dot ball, no run scored"
    else:
        what = f"{b['batter']['name']} takes {b['runs']} run{'s' if b['runs'] > 1 else ''}"
    return (
        f"Over {b['label']}. {b['bowler']['name']} bowls to {b['batter']['name']}. "
        f"Result: {what}. Team score now {b['battingTeam']} {s['runs']}/{s['wickets']}."
    )


# Small local models follow a JSON schema (enforced by the server's grammar) far better than a
# line format, so they get one key per delivery.
LOCAL_SYSTEM = (
    "You are a lively TV cricket commentator. Each input line is '<id>: <one delivery>'. For "
    "each delivery write ONE short, vivid sentence (max 10 words) that states exactly its Result. "
    "The batter hits and scores runs; the bowler bowls, beats the bat and takes wickets. Use only "
    "the names and numbers given; do not invent anything. Never say four, six or boundary unless "
    "the Result says so; never say out or wicket unless the Result says so. Reply as JSON "
    'mapping each id to its sentence, e.g. {"101": "Sharma beats the bat, a tidy dot ball.", '
    '"102": "Khan drives it through the covers for FOUR!"}'
)


def batch_schema(seqs) -> dict:
    keys = [str(s) for s in seqs]
    prop = {"type": "string", "minLength": 8, "maxLength": LOCAL_MAX_LEN}
    return {
        "type": "object",
        "properties": {k: prop for k in keys},
        "required": keys,
        "additionalProperties": False,
    }


def parse_batch(text: str, balls: dict[int, dict]) -> dict[int, str]:
    out = {}
    if text.lstrip().startswith("{"):  # JSON form from a local model: {"<seq>": "<sentence>"}
        try:
            data = json.loads(text)
        except ValueError:
            data = {}
        pairs = [f"{k}|{v}" for k, v in data.items()] if isinstance(data, dict) else []
        text = "\n".join(pairs)
    for raw in text.splitlines():
        seq_s, sep, sentence = raw.strip().strip("`").partition("|")
        if not sep or not seq_s.strip().isdigit():
            continue
        seq = int(seq_s)
        sentence = " ".join(sentence.split()).strip(" |")
        if seq in balls and grounded(sentence, balls[seq]):
            out[seq] = sentence
    return out


class CommentaryService:
    def __init__(self, llm: LLM, simulator) -> None:
        self.llm, self.sim = llm, simulator
        self.cache: dict[int, tuple[tuple, str, str]] = {}  # seq -> (fingerprint, text, model)
        self.stats = {"ai": 0, "template": 0, "batches": 0, "rejected_lines": 0}
        self._task: asyncio.Task | None = None
        self._backoff_until = 0.0

    # Called inside the delivery transaction: in-memory only, never blocks.
    def annotate(self, b: dict) -> tuple[str, str, str | None]:
        hit = self.cache.pop(b["seq"], None)
        if hit and hit[0] == fingerprint(b) and hit[1] is None:  # AI line was rejected
            self.stats["template"] += 1
            return template(b), "template", None
        if hit and hit[0] == fingerprint(b):
            self.stats["ai"] += 1
            return hit[1], "ai", hit[2]
        if hit:  # the future diverged (e.g. an admin-forced ball): drop stale lines
            self.cache = {s: v for s, v in self.cache.items() if s < b["seq"]}
        self.stats["template"] += 1
        return template(b), "template", None

    async def plan_once(self) -> int:
        """Fill the look-ahead window. Returns the number of AI lines cached."""
        snap = getattr(self.sim, "snapshot", None)
        if snap is None or not self.llm.enabled("commentary"):
            return 0
        state, last = snap
        for s in [s for s in self.cache if s <= last]:
            del self.cache[s]
        ahead = 0
        while (last + ahead + 1) in self.cache:
            ahead += 1
        if ahead >= LOW_WATER:
            return 0
        start = last + max(ahead + 1, LEAD)
        future = project(
            self.sim.match_id, state, last, start + (LOW_WATER if KEY_ONLY else BATCH) - 1
        )
        todo = {b["seq"]: b for b in future if b["seq"] >= start and b["seq"] not in self.cache}
        if KEY_ONLY:
            for seq in [q for q, b in todo.items() if not key_delivery(b)]:
                self.cache[seq] = (fingerprint(todo.pop(seq)), None, None)  # template, no call
            todo = dict(list(todo.items())[:BATCH])
            if not todo:
                return 0
        chain = getattr(self.llm, "chains", {}).get("commentary", [])
        local = next((m for m in chain if m.available()), None)
        local = local is not None and local.provider == "local"
        reply = await self.llm.complete(
            "commentary",
            LOCAL_SYSTEM if local else SYSTEM,
            "\n".join((f"{q}: {describe(b)}" if local else ball_line(b)) for q, b in todo.items()),
            max_tokens=40 * len(todo) if local else 6000,
            budget=30,
            json_mode=batch_schema(todo) if local else False,
        )
        lines = parse_batch(reply.text, todo)
        self.stats["batches"] += 1
        self.stats["rejected_lines"] += len(todo) - len(lines)
        for seq, b in todo.items():  # rejected: settle as a labelled template, do not retry
            if seq not in lines:
                self.cache[seq] = (fingerprint(b), None, None)
        for seq, text in lines.items():
            self.cache[seq] = (fingerprint(todo[seq]), text, reply.model)
        return len(lines)

    async def run(self) -> None:
        loop = asyncio.get_running_loop()
        delay = 2.0
        while True:
            await asyncio.sleep(delay)
            delay = 2.0
            if not self.sim.is_leader or loop.time() < self._backoff_until:
                continue
            if getattr(self.llm, "interactive", 0):  # a fan is waiting on Ask/moderation
                delay = 0.25
                continue
            try:
                calls = self.stats["batches"]
                await self.plan_once()
                if self.stats["batches"] > calls:  # still filling the window: go again soon
                    delay = 0.05
            except AIUnavailable as exc:
                log.warning("commentary batch unavailable (%s); templates meanwhile", exc)
                self._backoff_until = loop.time() + 20
            except Exception:
                log.exception("commentary planner error")
                self._backoff_until = loop.time() + 20

    def start(self) -> None:
        self._task = asyncio.create_task(self.run(), name="commentary")

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
