"""Deciding whether a hands-free transcript is sent by itself.

Speech recognisers invent words on near-silence ("Thank you.", "you") and cut people off mid-sentence. A
transcript is sent automatically only if it looks like a complete request; otherwise it goes into the box for
the person to check, with the reason. Review-first mode always puts it in the box.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

#: what whisper typically writes for silence, breath or noise (compared case-insensitively, punctuation removed)
HALLUCINATIONS = frozenset({
    "you", "thank you", "thanks", "thanks for watching", "thank you for watching", "bye", "okay", "ok", "so",
    "uh", "um", "hmm", "mm", "oh", "the", "i", "a", "and", "subtitles by the amaraorg community",
})
#: a request ending on one of these was probably cut off
DANGLING = frozenset({"and", "but", "or", "so", "because", "the", "a", "an", "to", "of", "with", "for", "if",
                      "then", "that", "which", "my", "your", "is", "are"})
WAKE_WORDS = ("prometheus",)


@dataclass(frozen=True)
class Verdict:
    text: str               # cleaned text to use
    submit: bool            # send by itself (hands-free)
    reason: str = ""        # why it was not sent by itself


def _words(text: str):
    return re.findall(r"[a-z0-9']+", text.lower())


def strip_wake_word(text: str) -> str:
    """Remove a leading "Prometheus," (and "hey/ok Prometheus") that the capture may have kept."""
    return re.sub(r"^\s*(?:(?:hey|ok|okay)[,\s]+)?prometheus\b[\s,.:;!?-]*", "", text, flags=re.I).strip()


def assess(text: str, speech_s: float, hands_free: bool = True) -> Verdict:
    clean = " ".join(strip_wake_word(text or "").split())
    words = _words(clean)
    if not words:
        return Verdict("", False, "Nothing was understood.")
    if " ".join(words) in HALLUCINATIONS and speech_s < 1.5:
        return Verdict("", False, "That sounded like noise, not a request.")
    if not hands_free:
        return Verdict(clean, False, "Review first: check the words, then send.")
    if words[-1] in DANGLING and not clean.rstrip().endswith((".", "?", "!")):
        return Verdict(clean, False, "It sounded cut off, so it is in the box for you to finish.")
    if len(words) == 1 and len(words[0]) <= 2:
        return Verdict(clean, False, "Too short to send by itself.")
    return Verdict(clean, True)
