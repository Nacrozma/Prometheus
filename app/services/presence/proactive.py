"""Proactive notices (Presence Phase K): how a real event reaches the owner.

Decides, for one event, which channels it uses (the toast in the window, the system tray, the floating orb's
caption, a spoken line, or only the activity history) from its priority, quiet hours and whether the owner is in
front of Prometheus. It also merges duplicates, folds bursts into one tray message, and composes the morning brief
from real data. It never invents an event: the window calls `offer` only for things that happened (a reminder came
due, a reply finished or failed while you were away, an approval is waiting).

Storage stays in the window's existing activity history (`Notifications`), which this phase makes persistent.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Callable, Dict, List, Optional, Tuple

PRIORITIES = ("low", "normal", "urgent")
#: quiet hours presets: label -> (start minute, end minute) of the local day; the range may cross midnight
QUIET = {"off": None, "22-07": (22 * 60, 7 * 60), "23-08": (23 * 60, 8 * 60), "21-06": (21 * 60, 6 * 60),
         "00-08": (0, 8 * 60)}
QUIET_LABELS = (("off", "Off"), ("22-07", "22:00 to 07:00"), ("23-08", "23:00 to 08:00"), ("21-06", "21:00 to 06:00"),
                ("00-08", "00:00 to 08:00"))
#: notice categories the owner can quiet (they still go to the history); reminders are always delivered
CATEGORIES = (("replies", "Replies while you are away"), ("problems", "Failures"), ("approvals", "Approvals waiting"),
              ("engineering", "Engineering: tests, builds, experiments, milestones"))
BRIEF_TIMES = ("off", "07:00", "07:30", "08:00", "08:30", "09:00", "09:30", "10:00")
DEDUPE_S = 600.0        # the same event (same key) within 10 minutes is counted, not shown again
BURST_S = 120.0         # tray messages within 2 minutes fold into one


@dataclass(frozen=True)
class Notice:
    title: str
    body: str = ""
    priority: str = "normal"                    # low | normal | urgent
    tone: str = "info"
    source: str = ""                            # the section it opens
    key: str = ""                               # identity for dedupe; empty = never merged
    category: str = ""                          # replies | problems | approvals | engineering (reminders: always on)


@dataclass
class Delivery:
    notice: Notice
    history: bool = True
    toast: bool = False
    tray: bool = False
    caption: bool = False
    speak: bool = False
    held: bool = False                          # quiet hours: kept for later, shown in the brief
    merged: bool = False                        # a repeat of a recent event: only its count goes up
    tray_text: str = ""                         # the folded tray line when several arrive together


def minutes(t: time.struct_time) -> int:
    return t.tm_hour * 60 + t.tm_min


def in_range(m: int, rng: Optional[Tuple[int, int]]) -> bool:
    if not rng:
        return False
    a, b = rng
    return a <= m < b if a < b else (m >= a or m < b)


class Proactive:
    def __init__(self, settings, clock: Callable[[], float] = time.time,
                 local: Callable[[float], time.struct_time] = time.localtime):
        self.settings, self.clock, self.local = settings, clock, local
        self._seen: Dict[str, float] = {}
        self._tray_times: List[float] = []
        self.held: List[Notice] = []            # notices held during quiet hours, for the next brief

    # ----- policy -----
    def quiet_now(self, now: Optional[float] = None) -> bool:
        now = self.clock() if now is None else now
        return in_range(minutes(self.local(now)), QUIET.get(str(self.settings.get("presence_quiet") or "off")))

    def offer(self, n: Notice, away: bool, now: Optional[float] = None) -> Delivery:
        now = self.clock() if now is None else now
        pr = n.priority if n.priority in PRIORITIES else "normal"
        if n.key:
            last = self._seen.get(n.key)
            self._seen[n.key] = now
            if last is not None and now - last < DEDUPE_S:
                return Delivery(n, history=False, merged=True)
        for k in [k for k, t in self._seen.items() if now - t > DEDUPE_S]:
            del self._seen[k]
        d = Delivery(n)
        off = self.settings.get("presence_notice_off") or []
        if pr == "low" or (n.category and isinstance(off, list) and n.category in off):
            return d                            # history only (the bell's count)
        quiet = self.quiet_now(now)
        if quiet and pr != "urgent":
            d.held = True
            self.held.append(n)
            del self.held[:-50]
            return d
        d.toast = not away
        d.caption = away
        d.tray = away and bool(self.settings.get("show_notifications", True))
        d.speak = pr == "urgent" and not quiet and bool(self.settings.get("presence_notice_voice"))
        if d.tray:
            self._tray_times = [t for t in self._tray_times if now - t < BURST_S] + [now]
            if len(self._tray_times) > 1:       # a burst: one folded tray line instead of a stream of pop-ups
                d.tray_text = f"{len(self._tray_times)} updates in the last {int(BURST_S // 60)} minutes. Latest: {n.title}"
                d.tray = pr == "urgent" or len(self._tray_times) in (2, 5, 10)
        return d

    # ----- morning brief -----
    def brief_due(self, now: Optional[float] = None) -> bool:
        at = str(self.settings.get("presence_brief") or "off")
        if at not in BRIEF_TIMES or at == "off":
            return False
        now = self.clock() if now is None else now
        t = self.local(now)
        today = time.strftime("%Y-%m-%d", t)
        if str(self.settings.get("presence_brief_last") or "") == today:
            return False
        hh, mm = (int(x) for x in at.split(":"))
        return minutes(t) >= hh * 60 + mm and not self.quiet_now(now)

    def mark_brief(self, now: Optional[float] = None) -> None:
        now = self.clock() if now is None else now
        self.settings.set("presence_brief_last", time.strftime("%Y-%m-%d", self.local(now)))
        self.held.clear()

    def compose_brief(self, reminders: List[dict], changed_files: List[str], waiting: bool,
                      now: Optional[float] = None) -> Tuple[str, List[str]]:
        """The morning brief from real data only: today's reminders, what was held overnight, yesterday's work."""
        now = self.clock() if now is None else now
        today = time.strftime("%Y-%m-%d", self.local(now))
        todays = sorted((str(j.get("next_fire", ""))[11:16], str(j.get("text") or "reminder"))
                        for j in reminders if str(j.get("next_fire", "")).startswith(today))
        lines: List[str] = []
        if todays:
            lines.append(f"Today: {len(todays)} reminder{'s' if len(todays) != 1 else ''} — "
                         + "; ".join(f"{t} {text[:60]}" for t, text in todays[:5]) + (" …" if len(todays) > 5 else ""))
        else:
            lines.append("No reminders today.")
        if self.held:
            titles = list(dict.fromkeys(n.title for n in self.held))
            lines.append(f"While it was quiet: {len(self.held)} notice{'s' if len(self.held) != 1 else ''} — "
                         + "; ".join(t[:60] for t in titles[:4]) + (" …" if len(titles) > 4 else ""))
        if changed_files:
            lines.append(f"Changed in your workspace since yesterday: {', '.join(changed_files[:3])}"
                         + (f" and {len(changed_files) - 3} more" if len(changed_files) > 3 else ""))
        if waiting:
            lines.append("One approval is still waiting for you.")
        title = "Good morning" if self.local(now).tm_hour < 12 else "Your brief"
        return title, lines

