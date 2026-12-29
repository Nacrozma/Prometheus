"""Spoken replies: what Prometheus says aloud, kept separate from what it writes.

The written answer is never changed: it lands in the conversation whole. This module only decides which of its
sentences are *spoken*, and adds a few short lines of its own:

* **Brief** (the default for requests made by voice): the opening of the answer, up to about 40 words or three
  sentences, then "The rest is on screen." when something was left out. A table, a list after the first sentence,
  code (already reduced to one announcement by `gui_markdown.SpeechFilter`) or a link-heavy line ends the spoken
  part, because they do not work aloud.
* **Acknowledgement**: when a voice request starts a tool before anything was said, one short line ("On it.") so the
  silence is explained. Never twice in one reply; the same line is not used twice in a row.
* **Failure**: a voice request that fails says so in one sentence; the details are on screen.

No model is asked for anything: the spoken text is derived locally from the real answer, so it cannot say something
the written answer does not. The owner's name is used only if they typed one in Settings → Presence ("Call me"), and
only in the first acknowledgement of a session.
"""

from __future__ import annotations

import re
from typing import List, Optional

#: presence_spoken setting: when replies are shortened for speaking
STYLES = ("voice", "always", "never")
STYLE_LABELS = {"voice": "For voice requests", "always": "Always", "never": "Never (read everything)"}

BUDGET_WORDS = 40
MAX_SENTENCES = 3
ON_SCREEN = "The rest is on screen."
CODE_ON_SCREEN = "The code is on screen."
FAILED = "That didn't work. The details are on screen."
ACKS = ("On it.", "Working on it.", "One moment.", "On it.")
#: gui_markdown.CODE_ANNOUNCEMENT, written for the terminal HUD; on the desktop the code is on screen
_CODE_ANNOUNCEMENTS = ("I've put the code in the console.",)
_LIST_RE = re.compile(r"^\s*([-*+•]|\d+[.)])\s+")
_TABLE_RE = re.compile(r"^\s*\|")
_WORD_RE = re.compile(r"\S+")
_NAME_RE = re.compile(r"[^\w .'-]", re.UNICODE)


def clean_name(name: object) -> str:
    """The "Call me" name, as it may be spoken: letters, spaces, apostrophes, dots and hyphens, 40 characters."""
    return re.sub(r"\s+", " ", _NAME_RE.sub("", str(name or ""))).strip()[:40]


def shortened(style: str, by_voice: bool) -> bool:
    style = style if style in STYLES else "voice"
    return style == "always" or (style == "voice" and by_voice)


class SessionVoice:
    """What persists across replies in one session: which acknowledgement was used last, whether the name was
    already said."""

    def __init__(self) -> None:
        self.ack_index = -1
        self.named = False

    def next_ack(self, name: str) -> str:
        self.ack_index = (self.ack_index + 1) % len(ACKS)
        line = ACKS[self.ack_index]
        if name and not self.named:
            self.named = True
            return f"{line[:-1]}, {name}."
        return line


class SpokenReply:
    """One reply's spoken track. Feed it the sentences the worker streams (already filtered for speech); it returns
    what to say for each, "" for nothing."""

    def __init__(self, style: str = "voice", by_voice: bool = False, name: str = "",
                 session: Optional[SessionVoice] = None, budget_words: int = BUDGET_WORDS,
                 max_sentences: int = MAX_SENTENCES) -> None:
        self.brief = shortened(style, by_voice)
        self.by_voice = by_voice
        self.name = clean_name(name)
        self.session = session or SessionVoice()
        self.budget_words = budget_words
        self.max_sentences = max_sentences
        self.words = 0
        self.sentences = 0
        self.cut = False          # something of the answer was not spoken
        self.code = False         # the answer had code (said once)
        self.said_anything = False
        self.acked = False
        self.failed = False
        self.silenced = False     # the person talked over it or pressed Talk: nothing more of this reply is said
        self.spoken: List[str] = []

    # ----- the answer -----
    def feed(self, sentence: str) -> str:
        text = (sentence or "").strip()
        if not text:
            return ""
        for ann in _CODE_ANNOUNCEMENTS:
            if ann in text:
                self.code = True
                text = text.replace(ann, CODE_ON_SCREEN if not self.brief else "").strip()
        if not self.brief:
            return self._say(text) if text else ""
        if self.cut or not text:
            if text:
                self.cut = True
            return ""
        n = len(_WORD_RE.findall(text))
        if self.sentences and (self.words + n > self.budget_words or self.sentences >= self.max_sentences
                               or _LIST_RE.match(text) or _TABLE_RE.match(text) or text.endswith(":")):
            self.cut = True
            return ""
        if not self.sentences and n > self.budget_words * 3 // 2:
            # one very long opening sentence: say its first clause only
            text = self._first_clause(text)
            self.cut = True
        self.words += n
        self.sentences += 1
        return self._say(text)

    def whole(self, text: str) -> List[str]:
        """For a reply that arrived in one piece (no streamed sentences): the lines to say, in order."""
        from gui_markdown import clean_for_speech

        out = []
        for s in re.split(r"(?<=[.!?])\s+", clean_for_speech(text or "")):
            said = self.feed(s)
            if said:
                out.append(said)
        return out

    def finish(self) -> str:
        """The closing line, once the reply is complete."""
        if self.failed:
            return ""
        if self.brief and (self.cut or self.code) and (self.said_anything or self.code):
            return self._say(CODE_ON_SCREEN if self.code and not self.cut else ON_SCREEN)
        return ""

    # ----- around the answer -----
    def ack(self) -> str:
        """A tool is starting. One short line, for a voice request that has not been answered aloud yet."""
        if not self.by_voice or self.acked or self.said_anything or self.failed:
            return ""
        self.acked = True
        return self._say(self.session.next_ack(self.name), counts=False)

    def fail(self) -> str:
        if not self.by_voice or self.failed:
            return ""
        self.failed = True
        return self._say(FAILED, counts=False)

    def silence(self) -> None:
        """Say nothing more for this reply (the written answer still completes)."""
        self.silenced = True

    # ----- helpers -----
    def _say(self, text: str, counts: bool = True) -> str:
        if self.silenced:
            return ""
        if counts:
            self.said_anything = True
        self.spoken.append(text)
        return text

    def _first_clause(self, text: str) -> str:
        words = _WORD_RE.findall(text)[: self.budget_words]
        clause = " ".join(words)
        m = re.search(r"^(.{20,}?)[,;:—–]\s", clause)
        if m:
            clause = m.group(1)
        return clause.rstrip(",;:—– ") + "."
