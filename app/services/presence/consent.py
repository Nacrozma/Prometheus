"""Conversational approvals (Presence Phase J): answering the one waiting approval card in words.

This is not a second approval system. The card, the worker's gate and the audit log stay the authority; this only
reads a typed or spoken reply and says what it means for THAT card:

* bound to the exact action: a reply applies to the pending card only, identified by its id and by a hash of the
  tool and its exact arguments; when the card goes, the binding goes with it;
* single use: once a card is answered (or expired, or stopped), any later "yes" does nothing (no replay);
* expires: a card waits TTL_S at most, then counts as denied;
* stale replies are rejected: speech whose recording began before the card appeared cannot answer it;
* ambiguous replies are rejected and the question asked again (both yes and no, hedges, conditions, edits);
* never blanket: "always", "yes to all", "don't ask again" approve nothing; only this one action can be approved;
* tiers: a moderate or low card accepts a plain yes; a high card needs an explicit "approve" or "confirm"; a
  critical card is never approved by words (it needs the on-screen code).
"""

from __future__ import annotations

import hashlib
import json
import re
import secrets
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Optional

TTL_S = 180.0

_YES = ("yes", "yeah", "yep", "yup", "sure", "ok", "okay", "go ahead", "do it", "proceed", "approve", "approved",
        "confirm", "confirmed", "allow", "allowed", "affirmative", "go for it", "please do", "sounds good")
_STRONG_YES = ("approve", "approved", "confirm", "confirmed")
_NO = ("no", "nope", "nah", "don't", "do not", "dont", "stop", "cancel", "deny", "denied", "reject", "never mind",
       "nevermind", "not now", "wait", "hold on", "abort", "negative")
_BLANKET = ("always", "all of them", "yes to all", "to all", "every time", "everything", "from now on", "don't ask",
            "dont ask", "do not ask", "stop asking", "never ask", "anything you want", "whatever you want", "auto approve",
            "auto-approve", "for good", "forever")
_HEDGE = ("maybe", "perhaps", "i guess", "not sure", "probably", "i think", "hmm", "um", "uh", "possibly", "kind of",
          "sort of", "unless", "if you", "but", "except", "instead", "only if", "change", "rather", "first", "after",
          "later", "?")
_WAKE = re.compile(r"^\s*(hey\s+)?prometheus[\s,.:;!-]*", re.I)


def bind(tool: str, args: Any) -> str:
    """A hash of the exact action: the tool and its arguments in a canonical form."""
    try:
        canon = json.dumps(args, sort_keys=True, ensure_ascii=False, separators=(",", ":"), default=str)
    except Exception:
        canon = str(args)
    return hashlib.sha256(f"{tool}\x00{canon}".encode("utf-8", "replace")).hexdigest()


@dataclass
class Pending:
    tool: str
    binding: str
    tier: str
    title: str
    shown_at: float
    ttl_s: float = TTL_S
    id: str = field(default_factory=lambda: secrets.token_hex(8))
    code: str = field(default_factory=lambda: "".join(secrets.choice("ACDEFHJKMNPRTUVWXY347") for _ in range(4)))
    answered: str = ""                          # "", "approved", "denied", "expired"

    @property
    def expires_at(self) -> float:
        return self.shown_at + self.ttl_s

    def open(self, now: float) -> bool:
        return not self.answered and now < self.expires_at


@dataclass(frozen=True)
class Reply:
    kind: str                                   # yes | strong_yes | no | blanket | ambiguous | other
    words: str


def _has(text: str, phrases) -> bool:
    for p in phrases:
        if p == "?":
            if "?" in text:
                return True
        elif re.search(r"(?<![a-z'])" + re.escape(p) + r"(?![a-z'])", text):
            return True
    return False


def interpret(text: str) -> Reply:
    """What a short reply means, before any card is considered."""
    raw = " ".join(str(text or "").split())[:300]
    t = _WAKE.sub("", raw).lower().strip()
    words = re.findall(r"[a-z']+|\?", t)
    if not words:
        return Reply("other", raw)
    # "don't do it", "do not proceed", "never allow": a negated yes is a no, not a yes
    plain = re.sub(r"(?<![a-z'])(don't|dont|do not|never|not)\s+(" + "|".join(re.escape(y) for y in _YES) + r")(?![a-z'])", " ", t)
    yes, no = _has(plain, _YES), _has(t, _NO) or plain != t
    if _has(t, _BLANKET):
        return Reply("blanket", raw)
    if yes and no:
        return Reply("ambiguous", raw)
    if no:
        return Reply("no", raw) if len(words) <= 8 else Reply("ambiguous", raw)
    if yes:
        if _has(t, _HEDGE) or len(words) > 8:
            return Reply("ambiguous", raw)
        return Reply("strong_yes" if _has(t, _STRONG_YES) else "yes", raw)
    return Reply("other", raw)


@dataclass(frozen=True)
class Decision:
    action: str                                 # approve | deny | reask | refuse | pass
    sentence: str


def decide(p: Optional[Pending], reply_text: str, *, binding: str, by_voice: bool, heard_at: Optional[float] = None,
           now: Optional[float] = None) -> Decision:
    """What a reply does to the pending card. `binding` is the hash of the action the gate is waiting on now."""
    now = time.monotonic() if now is None else now
    r = interpret(reply_text)
    if p is None:
        return Decision("pass", "")
    if p.answered:
        return Decision("refuse", "That approval was already answered; nothing more happens.")
    if now >= p.expires_at:
        return Decision("deny", f"The approval for {p.title} expired; nothing was done.")
    if binding != p.binding:
        return Decision("refuse", "That reply does not match the action waiting for your OK, so nothing was approved.")
    if heard_at is not None and heard_at < p.shown_at:
        return Decision("reask", "I heard that before the question appeared, so it doesn't count. Answer again: yes or no?")
    if r.kind == "other":
        return Decision("reask", f"One approval is waiting ({p.title}). Answer it first: yes or no.")
    if r.kind == "no":
        return Decision("deny", "")
    if r.kind == "blanket":
        return Decision("reask", "I can only approve this one action, never everything. Yes or no for this one?")
    if r.kind == "ambiguous":
        return Decision("reask", "I couldn't tell if that was a yes or a no, so nothing ran. Say yes or no.")
    if p.tier == "critical":
        return Decision("refuse", f"This is a critical action: it can't be approved by {'voice' if by_voice else 'a typed reply'}. "
                                  f"Type the code {p.code} on the card to approve it, or say no.")
    if p.tier == "high" and r.kind != "strong_yes":
        return Decision("reask", f"This one is high risk ({p.title}). Say \u201capprove\u201d to go ahead, or no.")
    return Decision("approve", "")


def remaining_s(p: Pending, clock: Callable[[], float] = time.monotonic) -> float:
    return max(0.0, p.expires_at - clock())
