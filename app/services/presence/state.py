"""The Presence state engine.

Two parts, kept apart on purpose:

* `VoicePipeline` is the single authority for the voice pipeline's phase: whether the microphone is closed,
  in Private mode, monitoring for the wake word, capturing a request, or transcribing it. Every change comes
  from a named event sent by the code that saw it happen (the wake detector, the voice-activity detector, the
  transcriber, the hotkey, the person's own buttons). An event that does not apply to the current phase is
  refused and recorded with the reason; nothing moves by itself except the documented time-outs, which the
  owner of the pipeline calls explicitly through `expire`.
* `display_state` computes what the orb shows from that phase plus the conversation state the Cockpit already
  derives from the Companion (app/services/cockpit.py). It stores nothing.

The orb therefore never shows a state that no real event supports (CLAUDE.md section 9).
"""

from __future__ import annotations

import collections
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Deque, Dict, List, Optional, Tuple

# ------------------------------------------------------------------------------------------------ phases
OFF = "off"                    # microphone closed: no wake word, nothing captured
PRIVATE = "private"            # the person turned Private mode on: microphone closed until they turn it off
MONITORING = "monitoring"      # wake-word detection only: audio checked locally and dropped
WAKE = "wake"                  # the wake word was just heard; capture is opening
CAPTURING = "capturing"        # the person's request is being recorded
TRANSCRIBING = "transcribing"  # the recording is being turned into text on this computer
ERROR = "error"                # the voice pipeline failed (device lost, model missing); see `error`

PHASES = (OFF, PRIVATE, MONITORING, WAKE, CAPTURING, TRANSCRIBING, ERROR)
#: phases in which audio is being recorded for a request (the red microphone dot)
RECORDING = frozenset({WAKE, CAPTURING})
#: phases in which the microphone device is open at all
MIC_OPEN = frozenset({MONITORING, WAKE, CAPTURING})

# ------------------------------------------------------------------------------------------------ events
#: event -> {from phase: to phase}. "*" means any phase not listed separately. The rest are refused.
_IDLE = "<idle>"   # resolved at run time: MONITORING when the wake word is on, else OFF
TRANSITIONS: Dict[str, Dict[str, str]] = {
    # the wake detector fired (score above threshold, outside the cool-down)
    "wake_detected": {MONITORING: WAKE},
    # the capture stream started recording a request
    "capture_started": {WAKE: CAPTURING, MONITORING: CAPTURING, OFF: CAPTURING, CAPTURING: CAPTURING},
    # the global hotkey or a Talk button: start capturing, or (while capturing) end the turn now
    "talk_pressed": {OFF: CAPTURING, MONITORING: CAPTURING, WAKE: CAPTURING, CAPTURING: TRANSCRIBING,
                     ERROR: CAPTURING},
    # the voice-activity detector saw the end of the request
    "speech_ended": {CAPTURING: TRANSCRIBING},
    # the transcriber returned (text, possibly empty) or failed softly; the pipeline is ready again
    "transcript_ready": {TRANSCRIBING: _IDLE},
    # the person spoke over Prometheus's voice (barge-in): capture their words
    "barge_in": {MONITORING: CAPTURING, OFF: CAPTURING, CAPTURING: CAPTURING},
    # the person cancelled, or a capture timed out with no speech
    "cancel": {WAKE: _IDLE, CAPTURING: _IDLE, TRANSCRIBING: _IDLE, ERROR: _IDLE},
    # the voice pipeline failed
    "failed": {"*": ERROR},
    # Private mode: closes the microphone; only `private_off` leaves it
    "private_on": {"*": PRIVATE},
    "private_off": {PRIVATE: _IDLE},
    # the wake-word setting changed (or its model became available / unavailable)
    "wake_enabled": {OFF: MONITORING},
    "wake_disabled": {MONITORING: OFF},
}
EVENTS = tuple(TRANSITIONS)

#: time-outs the owner applies through `expire` (seconds in the phase)
TIMEOUTS = {WAKE: 3.0, CAPTURING: 30.0, TRANSCRIBING: 60.0}


@dataclass(frozen=True)
class Transition:
    event: str
    before: str
    after: str
    at: float                       # monotonic seconds
    detail: str = ""
    accepted: bool = True
    reason: str = ""                # why it was refused


@dataclass
class Snapshot:
    phase: str
    since: float
    interrupted: bool
    wake_enabled: bool
    error: str
    recording: bool
    mic_open: bool
    history: List[Transition] = field(default_factory=list)


class VoicePipeline:
    """Thread-safe phase machine. Listeners run outside the lock, in the thread that sent the event, so the Qt
    bridge must re-emit them as queued signals."""

    def __init__(self, wake_enabled: bool = False, clock: Callable[[], float] = time.monotonic,
                 history: int = 200):
        self._lock = threading.Lock()
        self._clock = clock
        self._wake = bool(wake_enabled)
        self._phase = MONITORING if self._wake else OFF
        self._since = clock()
        self._interrupted = False
        self._error = ""
        self._history: Deque[Transition] = collections.deque(maxlen=history)
        self._listeners: List[Callable[[Transition], None]] = []
        self.latency = LatencyLog()
        self._marks: Dict[str, float] = {}

    # ----- reading -----
    @property
    def phase(self) -> str:
        return self._phase

    def snapshot(self, history: int = 0) -> Snapshot:
        with self._lock:
            return Snapshot(self._phase, self._since, self._interrupted, self._wake, self._error,
                            self._phase in RECORDING, self._phase in MIC_OPEN,
                            list(self._history)[-history:] if history else [])

    def subscribe(self, fn: Callable[[Transition], None]) -> Callable[[], None]:
        with self._lock:
            self._listeners.append(fn)

        def unsubscribe() -> None:
            with self._lock:
                if fn in self._listeners:
                    self._listeners.remove(fn)
        return unsubscribe

    # ----- writing -----
    def send(self, event: str, detail: str = "") -> Transition:
        """Apply one event. Returns the transition, accepted or refused (refusals change nothing)."""
        if event not in TRANSITIONS:
            raise ValueError(f"unknown Presence event: {event!r}")
        with self._lock:
            now = self._clock()
            before = self._phase
            table = TRANSITIONS[event]
            target = table.get(before, table.get("*"))
            if target is None:
                t = Transition(event, before, before, now, detail, False, self._refusal(event, before))
                self._history.append(t)
                return t
            if event == "wake_enabled":
                self._wake = True
            elif event == "wake_disabled":
                self._wake = False
            if target == _IDLE:
                target = MONITORING if self._wake else OFF
            self._apply_flags(event, detail, target)
            self._measure(event, before, target, now)
            self._phase = target
            if target != before:
                self._since = now
            t = Transition(event, before, target, now, detail)
            self._history.append(t)
            listeners = list(self._listeners)
        for fn in listeners:
            try:
                fn(t)
            except Exception:   # a broken listener must not break the pipeline
                pass
        return t

    def set_wake(self, enabled: bool) -> Transition:
        """Turn wake-word monitoring on or off. Outside OFF/MONITORING only the preference is stored."""
        with self._lock:
            phase = self._phase
            if phase not in (OFF, MONITORING):
                self._wake = bool(enabled)
        if phase in (OFF, MONITORING):
            return self.send("wake_enabled" if enabled else "wake_disabled")
        return Transition("wake_enabled" if enabled else "wake_disabled", phase, phase, self._clock(),
                          "stored for later", True)

    def expire(self) -> Optional[Transition]:
        """Apply the time-out of the current phase if it has run out. The owner calls this from a timer."""
        with self._lock:
            limit = TIMEOUTS.get(self._phase)
            overdue = limit is not None and self._clock() - self._since >= limit
        return self.send("cancel", "timed out") if overdue else None

    # ----- internals (lock held) -----
    def _apply_flags(self, event: str, detail: str, target: str) -> None:
        if event == "barge_in":
            self._interrupted = True
        elif event in ("speech_ended", "cancel", "private_on", "failed", "talk_pressed") and target != CAPTURING:
            self._interrupted = False
        if event == "failed":
            self._error = detail or "The voice pipeline stopped."
        elif target != ERROR:
            self._error = ""

    def _measure(self, event: str, before: str, target: str, now: float) -> None:
        if event in ("wake_detected", "talk_pressed", "barge_in") and target in (WAKE, CAPTURING):
            self._marks["start"] = now
            self._marks["kind"] = {"wake_detected": 1.0, "talk_pressed": 2.0, "barge_in": 3.0}[event]
        if event == "capture_started" and "start" in self._marks:
            kind = {1.0: "wake_to_listening", 2.0: "hotkey_to_listening", 3.0: "barge_in_to_listening"}[self._marks["kind"]]
            self.latency.record(kind, (now - self._marks.pop("start")) * 1000.0)
        if event == "speech_ended":
            self._marks["speech_end"] = now
        if event == "transcript_ready" and "speech_end" in self._marks:
            self.latency.record("speech_end_to_text", (now - self._marks.pop("speech_end")) * 1000.0)

    def _refusal(self, event: str, phase: str) -> str:
        if phase == PRIVATE:
            return "Private mode is on: the microphone stays closed until you turn Private mode off."
        if phase == OFF and event == "wake_detected":
            return "The wake word is off."
        return f"'{event}' does not apply while {phase}."


# ------------------------------------------------------------------------------------------------ latency
class LatencyLog:
    """Bounded per-measurement samples (milliseconds) with median and 95th percentile. Thread-safe."""

    def __init__(self, keep: int = 500):
        self._lock = threading.Lock()
        self._samples: Dict[str, Deque[float]] = collections.defaultdict(lambda: collections.deque(maxlen=keep))

    def record(self, name: str, ms: float) -> None:
        if ms < 0 or ms != ms:      # negative or NaN: a clock bug, not a measurement
            return
        with self._lock:
            self._samples[name].append(float(ms))

    def summary(self) -> Dict[str, Dict[str, float]]:
        with self._lock:
            data = {k: sorted(v) for k, v in self._samples.items() if v}
        return {k: {"n": len(v), "median": percentile(v, 50), "p95": percentile(v, 95), "max": v[-1]}
                for k, v in data.items()}


def percentile(sorted_values: List[float], pct: float) -> float:
    """Linear-interpolated percentile of an already sorted list (pct in 0..100)."""
    if not sorted_values:
        return 0.0
    if len(sorted_values) == 1:
        return sorted_values[0]
    k = (len(sorted_values) - 1) * pct / 100.0
    lo = int(k)
    hi = min(lo + 1, len(sorted_values) - 1)
    return sorted_values[lo] + (sorted_values[hi] - sorted_values[lo]) * (k - lo)


# ------------------------------------------------------------------------------------------------ display
#: What the orb and overlay show: key -> (label, line, tone). Tones are the Cockpit's (pages/cockpit.py).
DISPLAY: Dict[str, Tuple[str, str, str]] = {
    "dormant": ("READY", "Ready", "accent"),
    "wake": ("HEARD YOU", "Yes?", "highlight"),
    "listening": ("LISTENING", "Listening", "highlight"),
    "transcribing": ("TRANSCRIBING", "Checking the words on this computer", "accent"),
    "thinking": ("THINKING", "Writing a reply", "amber"),
    "speaking": ("SPEAKING", "Speaking", "accent"),
    "interrupted": ("INTERRUPTED", "Stopped. Listening", "warn"),
    "working": ("WORKING", "Running a tool", "accent"),
    "approval": ("NEEDS YOUR OK", "One approval is waiting", "warn"),
    "error": ("SOMETHING FAILED", "Something went wrong", "err"),
    "offline": ("NO PROVIDER", "No model provider is set up", "neutral"),
    "private": ("PRIVATE", "Microphone off", "neutral"),
    "looking": ("LOOKING", "About to look at your screen (click the caption to cancel)", "warn"),
}
#: Cockpit state (app/services/cockpit.py STATES) -> display key
_FROM_COCKPIT = {"idle": "dormant", "success": "dormant", "listening": "listening", "thinking": "thinking",
                 "speaking": "speaking", "working": "working", "approval": "approval", "fault": "error",
                 "interrupted": "interrupted", "disconnected": "offline"}


def display_state(cockpit_state: str, phase: str, interrupted: bool = False,
                  approval_waiting: bool = False) -> str:
    """What the orb shows. Order: Private, then a waiting approval (it blocks everything), then the voice
    pipeline while it is doing something, then the conversation."""
    if phase == PRIVATE:
        return "private"
    if approval_waiting or cockpit_state == "approval":
        return "approval"
    if phase == WAKE:
        return "wake"
    if phase == CAPTURING:
        return "interrupted" if interrupted else "listening"
    if phase == TRANSCRIBING:
        return "transcribing"
    if phase == ERROR and cockpit_state not in ("thinking", "working", "speaking"):
        return "error"
    return _FROM_COCKPIT.get(cockpit_state, "dormant")


def describe(key: str, detail: str = "") -> Dict[str, Any]:
    label, line, tone = DISPLAY.get(key, DISPLAY["dormant"])
    return {"state": key, "label": label, "line": detail or line, "tone": tone}


def microphone(phase: str, device_open: bool = False) -> Dict[str, str]:
    """The microphone indicator: from the phase, and from whether the device is really open (it is open outside
    the listening phases only while a reply plays with "Interrupt by talking" on). Hiding the orb never changes it."""
    if phase == PRIVATE:
        return {"dot": "private", "text": "Private · microphone off"}
    if device_open and phase not in RECORDING and phase != MONITORING:
        return {"dot": "monitoring", "text": "Microphone open (talk over a reply to stop it) · checked on this computer, nothing kept"}
    if phase in RECORDING:
        return {"dot": "recording", "text": "Listening"}
    if phase == MONITORING:
        return {"dot": "monitoring", "text": "Wake word on · checked on this computer"}
    if phase == TRANSCRIBING:
        return {"dot": "closed", "text": "Microphone closed · transcribing"}
    return {"dot": "off", "text": "Microphone off"}
