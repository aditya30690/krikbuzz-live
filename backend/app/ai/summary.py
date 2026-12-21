"""AI innings summary with three grounded highlights (G2).

The three highlights are CHOSEN deterministically from the computed scorecard (top scorer,
best bowler, most expensive over); the LLM only rewrites them in broadcast style. Each
rewritten highlight must keep exactly the numbers and players of its own source highlight,
or the source sentence is used instead. Nothing the data doesn't support can get in.
"""

from __future__ import annotations

import json
import re

from app.ai.commentary import numbers
from app.ai.facts import Innings, ordinal
from app.ai.llm import LLM, AIUnavailable
from app.cricket.engine import overs_str, run_rate
from app.cricket.teams import TEAMS

_SURNAMES = {p.split()[-1].lower() for t in TEAMS for p in t["players"]}


def headline(i: Innings) -> str:
    return (
        f"{TEAMS[i.team]['name']} {i.runs}/{i.wkts} in {overs_str(i.legal)} overs "
        f"(run rate {run_rate(i.runs, i.legal)})"
    )


def highlights(i: Innings) -> list[str]:
    bt = max(i.bat.values(), key=lambda b: (b.runs, -b.balls))
    bw = max(i.bowl.values(), key=lambda b: (b.wkts, -b.runs, b.legal))
    o = max(i.overs, key=lambda k: (i.overs[k], -k))
    return [
        f"{bt.name} top-scored with {bt.runs} off {bt.balls} balls, hitting {bt.fours} fours "
        f"and {bt.sixes} sixes.",
        f"{bw.name} returned the best figures: {bw.wkts} for {bw.runs} in "
        f"{overs_str(bw.legal)} overs.",
        f"The {ordinal(o + 1)} over, bowled by {i.over_bowler[o]}, was the most expensive at "
        f"{i.overs[o]} runs.",
    ]


def _consistent(new: str, src: str) -> bool:
    nums_ok = numbers(new) == numbers(src)
    names = lambda s: {w for w in re.findall(r"[a-z]+", s.lower()) if w in _SURNAMES}  # noqa: E731
    return nums_ok and names(new) == names(src) and 0 < len(new) <= 220


SYSTEM = (
    "You are a TV cricket presenter. Rewrite each of the three highlight sentences into one "
    "lively broadcast sentence. Keep EVERY number and player name exactly as given, add no "
    "new numbers, names, records or claims. Write digits. Reply with JSON only: "
    '{"highlights": ["...", "...", "..."]}'
)


async def summarise(i: Innings, llm: LLM) -> dict:
    head, src = headline(i), highlights(i)
    out, source, model = list(src), "template", None
    if llm.enabled("summary"):
        try:
            reply = await llm.complete(
                "summary", SYSTEM, "\n".join(src), max_tokens=600, budget=20, json_mode=True
            )
            data = json.loads(reply.text[reply.text.find("{") : reply.text.rfind("}") + 1])
            new = data.get("highlights") if isinstance(data, dict) else None
            if isinstance(new, list) and len(new) == 3:
                kept = [
                    n if isinstance(n, str) and _consistent(n, s) else s
                    for n, s in zip(new, src, strict=True)
                ]
                if kept != src:
                    out, source, model = kept, "ai", reply.model
        except (AIUnavailable, ValueError):
            pass
    return {"headline": head, "highlights": out, "source": source, "model": model}
