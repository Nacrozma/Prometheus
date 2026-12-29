"""The Cockpit's model: the event feed, the description of each state the reactor shows, the floating orb's
saved position, the spatial workspace layout, and the drop-zone reference. No Qt here, so every rule is tested
without a window.

States come only from real application events (the Companion's own state, an interrupt the person pressed, the
router having no provider). The feed lists what really happened in this session: messages sent, tools run and
their outcome, approvals asked and answered, speech, reminders, notifications and the arm controller link.
"""

from __future__ import annotations

import collections
import math
import os
import time
from typing import Any, Deque, Dict, Iterable, List, Optional, Tuple

from state_io import atomic_write_json, read_json_state

# ------------------------------------------------------------------------------------------------ states
#: Reactor states, as drawn in docs/redesign/prototypes/command-cockpit (the mockup). Each maps to the
#: solar avatar's own semantic state (app/ui/solar.py) plus the words and the ring colour the Cockpit shows.
#: key -> (solar state, name, line, hint, ring tone)
STATES: Dict[str, Tuple[str, str, str, str, str]] = {
    "idle": ("IDLE", "IDLE", "Ready", "Ask, command or talk. Nothing is running.", "accent"),
    "listening": ("LISTENING", "LISTENING", "Listening on this computer", "Speak, then pause. Your words go into the box, or are sent by themselves when hands-free is on (Settings → Presence).", "highlight"),
    "thinking": ("THINKING", "THINKING", "Writing a reply", "Interrupt stops the reply and the tool loop.", "accent"),
    "speaking": ("SPEAKING", "SPEAKING", "Speaking the reply", "The ring follows the real playback level. Interrupt stops the speech.", "accent"),
    "working": ("WORKING", "WORKING", "Running a tool", "Interrupt stops the tool loop; a tool that already finished is not undone.", "amber"),
    "approval": ("WORKING", "WORKING", "Running a tool", "One approval is waiting: nothing changes until you answer it.", "amber"),
    "fault": ("ERROR", "ERROR", "Something went wrong", "Nothing was changed. Retry, or pick another provider in Settings.", "err"),
    "interrupted": ("IDLE", "INTERRUPTED", "You stopped it", "The reply, the tool loop and the speech were stopped. Nothing is resumed by itself.", "highlight"),
    "disconnected": ("OFFLINE", "OFFLINE", "No model provider", "Add a key in Settings → Providers, or start Ollama.", "neutral"),
    "success": ("SUCCESS", "DONE", "Reply finished", "Ask, command or talk.", "accent"),
}
BUSY = {"thinking", "speaking", "working", "approval"}
#: Companion states (app/ui/pages/companion.py ORB_STATES) -> Cockpit states
FROM_COMPANION = {
    "IDLE": "idle", "LISTENING": "listening", "TRANSCRIBING": "listening", "THINKING": "thinking", "PLANNING": "thinking", "ADAPTING": "working",
    "WORKING": "working", "RESEARCHING": "working", "BUILDING": "working", "EXECUTING": "working", "RUNNING": "working",
    "SPEAKING": "speaking", "SUCCESS": "success", "WARNING": "approval", "PAUSED": "approval", "ERROR": "fault",
    "OFFLINE": "disconnected",
}


def cockpit_state(companion_state: str, configured: bool, interrupted: bool, busy: bool) -> str:
    """The state the reactor shows. `interrupted` is set by the Interrupt button and cleared by the next real
    event; it is shown only once nothing is running any more."""
    if not configured and not busy:
        return "disconnected"
    s = FROM_COMPANION.get(companion_state, "idle")
    if interrupted and s in ("idle", "success", "fault"):
        return "interrupted"
    return s


def describe(state: str, detail: str = "") -> Dict[str, Any]:
    solar, name, line, hint, tone = STATES.get(state, STATES["idle"])
    return {"state": state, "solar": solar, "name": name, "line": detail or line, "hint": hint, "tone": tone,
            "busy": state in BUSY, "interruptible": state in BUSY or state == "listening"}


# ------------------------------------------------------------------------------------------------ events
KINDS = {
    # kind -> (label, tone, filter group)
    "you": ("YOU", "highlight", "companion"),
    "companion": ("COMPANION", "accent", "companion"),
    "tool": ("TOOL", "ok", "tools"),
    "tool_failed": ("TOOL", "warn", "tools"),
    "tool_running": ("TOOL", "amber", "tools"),
    "approval": ("APPROVAL", "highlight", "approvals"),
    "approval_waiting": ("APPROVAL", "warn", "approvals"),
    "voice": ("VOICE", "highlight", "companion"),
    "reminder": ("REMINDER", "highlight", "system"),
    "system": ("SYSTEM", "neutral", "system"),
    "error": ("ERROR", "err", "system"),
    "arm": ("ARM", "neutral", "system"),
}
FILTERS = ("all", "tools", "approvals", "system")
MAX_EVENTS = 200


def clock_text(at: float) -> str:
    """HH:MM for a timestamp, or "--:--" for one the platform cannot convert (Windows refuses negative and very
    large values; an audit entry may carry either)."""
    try:
        return time.strftime("%H:%M", time.localtime(at))
    except (OSError, OverflowError, ValueError):
        return "--:--"


class EventFeed:
    """What happened in this session, newest first, bounded. Listeners are called with each new event."""

    def __init__(self, limit: int = MAX_EVENTS, clock=time.time):
        self.events: Deque[Dict[str, Any]] = collections.deque(maxlen=limit)
        self.listeners: List[Any] = []
        self.clock = clock

    def add(self, kind: str, text: str, detail: str = "", at: Optional[float] = None) -> Dict[str, Any]:
        """Record an event. `at` is when it really happened (audit entries from before the Cockpit opened);
        events are kept newest first, so an older `at` is placed in order rather than at the top."""
        if kind not in KINDS:
            kind = "system"
        text = " ".join(str(text).split())[:200]
        if not text:
            return {}
        label, tone, group = KINDS[kind]
        when = self.clock() if at is None else float(at)
        last = self.events[0] if self.events else None
        if at is None and last and last["kind"] == kind and last["text"] == text and when - last["at"] < 2.0:
            last["count"] += 1                         # the same thing twice in a row: counted, not repeated
            ev = last
        else:
            ev = {"kind": kind, "label": label, "tone": tone, "group": group, "text": text, "detail": str(detail)[:300],
                  "at": when, "time": clock_text(when), "count": 1}
            i = 0
            while i < len(self.events) and self.events[i]["at"] > when:
                i += 1
            if i >= self.events.maxlen:
                return ev                              # older than everything kept: not shown
            if len(self.events) == self.events.maxlen:
                self.events.pop()                      # a full deque cannot insert; the oldest goes
            self.events.insert(i, ev)
        for fn in list(self.listeners):
            try:
                fn(ev)
            except Exception:
                pass
        return ev

    def items(self, group: str = "all", limit: Optional[int] = None) -> List[Dict[str, Any]]:
        out = [e for e in self.events if group == "all" or e["group"] == group]
        return out[:limit] if limit else out


def tool_event(tool: str, status: str) -> Tuple[str, str]:
    """(kind, text) for a tool result reported by the Companion."""
    word = {"success": "done", "refused": "refused", "denied": "denied", "cancelled": "cancelled", "error": "failed",
            "execution_error": "failed"}.get(status, status or "done")
    return ("tool" if word == "done" else "tool_failed"), f"{tool} — {word}"


def notification_kind(source: str, tone: str) -> str:
    if source == "Reminders & tasks":
        return "reminder"
    if source == "Robot arm":
        return "arm"
    return "error" if tone == "err" else "system"


# ------------------------------------------------------------------------------------------------ drop zone
def reference_for(path: str) -> Dict[str, Any]:
    """What the drop zone shows for a dropped file: its name, size and kind from the file system's metadata.
    The file is never opened, read or run; only its path is offered to the command box."""
    p = os.path.abspath(path)
    try:
        st = os.stat(p)
    except OSError as e:
        return {"ok": False, "path": p, "name": os.path.basename(p), "message": f"cannot see it: {e.strerror or e}"}
    if os.path.isdir(p):
        return {"ok": True, "path": p, "name": os.path.basename(p.rstrip(os.sep)) or p, "size": None, "kind": "folder",
                "text": "folder", "note": "Referenced, not opened or run"}
    size = st.st_size
    text = f"{size / 1e6:.1f} MB" if size >= 1e6 else f"{size / 1e3:.0f} kB" if size >= 1e3 else f"{size} bytes"
    ext = os.path.splitext(p)[1].lower().lstrip(".") or "file"
    return {"ok": True, "path": p, "name": os.path.basename(p), "size": size, "kind": ext, "text": text,
            "note": "Referenced, not opened or run"}


def with_reference(text: str, path: str) -> str:
    """The message sent for a command with a referenced file: the text, then the path, said to be unopened.
    Only the path travels; reading the file is up to the tools and their approval cards."""
    text = text.strip()
    if not path:
        return text
    return f'{text}\n\n(Referenced file, not opened: "{path}")'



# ------------------------------------------------------------------------------------------------ floating orb
ORB_SIZE = 96


def restore_orb_position(saved: Any, screens: Iterable[Dict[str, Any]], size: int = ORB_SIZE) -> Tuple[int, int, str]:
    """Where the orb goes at start. `screens` are {"name", "x", "y", "w", "h", "primary"} (available geometry, in
    device-independent pixels). The saved position is relative to the screen it was on; if that screen is gone,
    or the position would put the orb off that screen, it goes to the bottom-right of the primary screen."""
    screens = list(screens)
    if not screens:
        return 0, 0, ""
    primary = next((s for s in screens if s.get("primary")), screens[0])
    margin = 24

    def default() -> Tuple[int, int, str]:
        return (int(primary["x"] + primary["w"] - size - margin), int(primary["y"] + primary["h"] - size - margin), primary["name"])

    if not isinstance(saved, dict):
        return default()
    scr = next((s for s in screens if s.get("name") == saved.get("screen")), None)
    try:
        dx, dy = int(saved["dx"]), int(saved["dy"])
    except (KeyError, TypeError, ValueError):
        return default()
    if scr is None or dx < 0 or dy < 0 or dx > scr["w"] - size or dy > scr["h"] - size:
        return default()
    return int(scr["x"] + dx), int(scr["y"] + dy), scr["name"]


def orb_position_record(x: int, y: int, screen: Dict[str, Any]) -> Dict[str, Any]:
    return {"screen": str(screen.get("name", "")), "dx": int(x - screen["x"]), "dy": int(y - screen["y"])}


# ------------------------------------------------------------------------------------------------ spatial
LAYOUT_FILE = "cockpit_spatial.json"
CLUSTERS = ("conversations", "projects", "reminders", "experiments", "memory")


class SpatialLayout:
    """Where each cluster sits on the spatial workspace, as fractions (0..1) of the view, kept in the data
    folder (atomic writes). Malformed or non-finite entries are ignored; positions are clamped to 0..1."""

    def __init__(self, data_dir: str):
        self.path = os.path.join(data_dir, LAYOUT_FILE)
        self.positions: Dict[str, Tuple[float, float]] = {}
        try:
            raw = read_json_state(self.path) if os.path.exists(self.path) else {}
        except Exception:
            raw = {}
        for k, v in (raw.get("positions", {}) if isinstance(raw, dict) else {}).items():
            if (isinstance(k, str) and isinstance(v, list) and len(v) == 2
                    and all(isinstance(n, (int, float)) and not isinstance(n, bool) and math.isfinite(n) for n in v)):
                self.positions[k] = (self._clamp(v[0]), self._clamp(v[1]))

    def _clamp(self, v: float) -> float:
        v = float(v)
        return max(0.0, min(1.0, v)) if math.isfinite(v) else 0.5

    def get(self, key: str) -> Optional[Tuple[float, float]]:
        return self.positions.get(key)

    def set(self, key: str, x: float, y: float) -> bool:
        self.positions[key] = (self._clamp(x), self._clamp(y))
        return atomic_write_json(self.path, {"version": 1, "positions": {k: list(v) for k, v in self.positions.items()}}, prefix="cockpit_")

    def reset(self) -> bool:
        self.positions.clear()
        return atomic_write_json(self.path, {"version": 1, "positions": {}}, prefix="cockpit_")


def spatial_items(core, conversations, limit: int = 3) -> List[Dict[str, Any]]:
    """The spatial workspace's clusters, read from the real stores (read only). A store that cannot be read
    gives a cluster with its error instead of items."""
    from eng import experiments as E
    from eng import projects as P

    out: List[Dict[str, Any]] = []

    def cluster(key: str, title: str, fn) -> None:
        try:
            count, items = fn()
            out.append({"key": key, "title": title, "count": count, "items": items[:limit], "error": ""})
        except Exception as e:
            out.append({"key": key, "title": title, "count": 0, "items": [], "error": f"{type(e).__name__}: {e}"[:160]})

    def convs():
        rows = conversations.list()
        return len(rows), [{"id": c["id"], "kind": "conversation", "text": c["title"], "meta": f"{c['messages']} messages · {str(c['updated'])[:10]}"} for c in rows]

    def projs():
        rows = P.ProjectStore(os.path.join(core.p.ENG_DIR, "projects")).list()["projects"]
        return len(rows), [{"id": r["id"], "kind": "project", "text": r.get("title") or r["id"], "meta": f"rev {r.get('rev')} · {r.get('status', '')}"} for r in rows]

    def rems():
        rows = [j for j in core.scheduled() if isinstance(j, dict)]
        return len(rows), [{"id": str(j.get("id", "")), "kind": "reminder", "text": str(j.get("text") or j.get("task") or "Reminder")[:80],
                            "meta": str(j.get("next_fire") or "").replace("T", " ")[:16] + (" · repeats" if j.get("recurrence_seconds") else "")} for j in rows]

    def exps():
        root = os.path.join(core.p.ENG_DIR, "experiments")
        rows = E.ExperimentStore(root).list() if os.path.isdir(root) else []
        return len(rows), [{"id": r["id"], "kind": "experiment", "text": r.get("title") or r.get("model") or r["id"],
                            "meta": f"{r.get('validation_status') or ''} · {str(r.get('created_at') or '')[11:16]}".strip(" ·")} for r in rows]

    def mem():
        st = core.memory_stats() or {}
        n = int((st.get("facts_by_status") or {}).get("active", st.get("facts", 0)) or 0)
        facts = core.facts(limit=limit) or []
        return n, [{"id": str(f.get("id", "")), "kind": "memory", "text": str(f.get("text") or f.get("content") or "")[:80], "meta": str(f.get("kind", "fact"))} for f in facts]

    cluster("conversations", "CONVERSATIONS", convs)
    cluster("projects", "ENGINEERING PROJECTS", projs)
    cluster("reminders", "REMINDERS", rems)
    cluster("experiments", "EXPERIMENTS", exps)
    cluster("memory", "MEMORY", mem)
    return out
