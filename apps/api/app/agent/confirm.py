"""Affirmative / negative detection used by the confirmation guard and the local planner."""
from __future__ import annotations

import re

_AFFIRMATIVE_RE = re.compile(
    r"^(yes|yeah|yep|yup|ya|y|sure|ok|okay|okey|confirm|confirmed|i confirm|place it|place the order|place my order|place order|"
    r"go ahead|go for it|do it|proceed|please proceed|sounds good|book it|order it|please do|absolutely|definitely|"
    r"yes please|yes place it|yes confirm|yes,? please|yes,? (?:go ahead|place it|confirm(?:ed)?|do it|proceed)|"
    r"haan|ha|han|theek hai|thik hai|kar do|order kar do)\b"
)
_NEGATION_RE = re.compile(r"\b(no|nope|nah|not yet|not now|wait|hold on|cancel|stop|don'?t|do not|never|nahi|nahin|mat)\b")
_CHANGE_RE = re.compile(r"\b(but|actually|instead|however|change|modify|swap|remove|add|make it)\b")


def _normalize(text: str) -> str:
    t = (text or "").lower().replace("\u2019", "'")
    t = re.sub(r"[^\w\s'?,!.\-]", " ", t)
    return " ".join(t.split()).strip()


def is_affirmative(text: str) -> bool:
    """True only for a clear confirmation. Negations or change requests are never a confirmation."""
    t = _normalize(text)
    if not t:
        return False
    if _NEGATION_RE.search(t):
        return False
    if _CHANGE_RE.search(t):
        return False
    return bool(_AFFIRMATIVE_RE.match(t))


def is_negative(text: str) -> bool:
    t = _normalize(text)
    return bool(re.match(r"^(no|nope|nah|not now|not yet|cancel|stop|wait|hold on|don'?t|do not|let me think|never ?mind|nahi|nahin)\b", t))
