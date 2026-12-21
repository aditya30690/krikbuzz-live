"""Chat moderation, layer 1: a fast deterministic filter for unambiguous abuse.

It catches obfuscation (leetspeak, symbols, spacing, repeated letters) without the
"Scunthorpe problem": short terms must match a whole word; only long, unambiguous terms are
matched inside squashed text. Phase 6 adds an AI layer for context-dependent abuse
(harassment, threats, slurs in other spellings); this layer remains the fallback when the
AI is slow or unavailable.
"""

from __future__ import annotations

import re
import unicodedata

_LEET = str.maketrans(
    {"0": "o", "1": "i", "3": "e", "4": "a", "5": "s", "7": "t", "@": "a", "$": "s", "!": "i"}
)

# Whole-word terms (English + common Hinglish abuse). Kept short and unambiguous.
_WORDS = {
    "fuck",
    "fucker",
    "fucking",
    "fck",
    "fuk",
    "shit",
    "bitch",
    "bastard",
    "asshole",
    "cunt",
    "dick",
    "slut",
    "whore",
    "retard",
    "motherfucker",
    "wanker",
    "twat",
    "prick",
    "chutiya",
    "chutiye",
    "madarchod",
    "bhenchod",
    "behenchod",
    "gandu",
    "randi",
    "harami",
    "kamina",
    "bsdk",
    "bhosdike",
    "lavde",
    "lodu",
}
# Matched even inside squashed text such as "m.a.d.a.r.c.h.o.d" or "fuuuuck".
_SQUASHED = ("motherfuck", "madarchod", "bhenchod", "behenchod", "bhosdike", "chutiya", "fuck")
# Threat phrases (checked on the normalised sentence).
_THREATS = re.compile(r"\b(i will|i'll|gonna|going to) (kill|hurt|stab|shoot|find) (you|u)\b")


def _normalise(text: str) -> str:
    t = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    return t.translate(_LEET)


def _dedupe_runs(s: str) -> str:
    return re.sub(r"(.)\1{2,}", r"\1", s)  # "fuuuuck" -> "fuck"


def local_verdict(text: str) -> str | None:
    """Return a short reason if the message must be blocked, else None."""
    norm = _normalise(text)
    words = {_dedupe_runs(w) for w in re.findall(r"[a-z]+", norm)}
    if words & _WORDS:
        return "abusive language"
    squashed = _dedupe_runs(re.sub(r"[^a-z]", "", norm))
    if any(term in squashed for term in _SQUASHED):
        return "abusive language"
    if _THREATS.search(re.sub(r"\s+", " ", norm)):
        return "threatening language"
    return None
