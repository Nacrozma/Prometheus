"""Cockpit hand gestures (experimental, off by default).

One gesture only: an open hand held still for one second presses Interrupt. A gesture never sends, approves, arms
or runs anything: stopping is the only direction it can act in.

* Off until the person turns it on in Settings → Cockpit and agrees to the consent text (the setting
  `cockpit_gesture_consent` records that they did). While the camera runs the window shows CAMERA ON.
* Needs opencv-python (camera) and mediapipe (hand landmarks). Neither ships with Prometheus; without them
  `availability()` says so and the camera is never opened.
* Frames are processed in memory, one at a time, and dropped. Nothing is recorded, saved or sent.

`OpenPalmHold` is pure (21 MediaPipe-style landmarks in, events out) and is what the tests exercise.
`GestureCamera` wires a capture and a detector to it on a worker thread; both are injectable.
"""

from __future__ import annotations

import importlib.util
import math
import threading
import time
from typing import Any, Callable, List, Optional, Sequence, Tuple

HOLD_S = 1.0             # an open hand must be held this long
STILL = 0.12             # max wrist travel during the hold, as a share of the hand's size
REARM_S = 0.3            # the hand must stop being an open palm this long before the gesture can fire again
FINGERS = ((8, 6), (12, 10), (16, 14), (20, 18))   # (tip, PIP) for index, middle, ring, little finger
CONSENT_TEXT = (
    "The camera stays on while the Cockpit is open and gestures are on. A red CAMERA ON sign shows the whole time.",
    "Frames are read on this computer and thrown away. Nothing is recorded, saved or sent.",
    "One gesture: an open hand held still for one second presses Interrupt. Gestures never send, approve or run anything.",
    "Needs the opencv-python and mediapipe packages. Without them this stays off and says so.",
)


def availability() -> Tuple[bool, str]:
    missing = [name for mod, name in (("cv2", "opencv-python"), ("mediapipe", "mediapipe")) if importlib.util.find_spec(mod) is None]
    if missing:
        return False, f"Not available: {' and '.join(missing)} {'is' if len(missing) == 1 else 'are'} not installed."
    return True, "opencv-python and mediapipe are installed."


Point = Tuple[float, float]


def is_open_palm(lm: Sequence[Point]) -> bool:
    """All four fingers extended upward: each tip clearly above its middle joint (image y grows downward)."""
    if len(lm) != 21 or not all(len(p) >= 2 and all(math.isfinite(float(c)) for c in p[:2]) for p in lm):
        return False
    size = math.dist(lm[0][:2], lm[9][:2])
    if size < 1e-3:
        return False
    return all(lm[pip][1] - lm[tip][1] > 0.25 * size for tip, pip in FINGERS)


class OpenPalmHold:
    """Feed it landmarks (or None when no hand is seen) with a time; it returns "interrupt" once per hold."""

    def __init__(self, hold_s: float = HOLD_S, still: float = STILL, rearm_s: float = REARM_S):
        self.hold_s, self.still, self.rearm_s = hold_s, still, rearm_s
        self.since: Optional[float] = None
        self.anchor: Optional[Point] = None
        self.fired = False
        self.released_at: Optional[float] = None

    def update(self, lm: Optional[Sequence[Point]], t: float) -> Optional[str]:
        palm = lm is not None and is_open_palm(lm)
        if not palm:
            self.since, self.anchor = None, None
            if self.fired:
                self.released_at = self.released_at if self.released_at is not None else t
                if t - self.released_at >= self.rearm_s:
                    self.fired, self.released_at = False, None
            return None
        self.released_at = None
        if self.fired:
            return None                                   # still holding after firing: once per hold
        wrist = (float(lm[0][0]), float(lm[0][1]))
        size = math.dist(lm[0][:2], lm[9][:2])
        if self.since is None or self.anchor is None or math.dist(wrist, self.anchor) > self.still * size:
            self.since, self.anchor = t, wrist            # (re)start the hold where the hand is now
            return None
        if t - self.since >= self.hold_s:
            self.fired = True
            return "interrupt"
        return None


class GestureCamera:
    """Runs capture → detector → OpenPalmHold on a thread. `on_event(name, detail)` gets "camera_on",
    "camera_off", "interrupt" and "error". Call stop() to close the camera; it is also closed on any error."""

    def __init__(self, on_event: Callable[[str, str], None], capture_factory: Optional[Callable[[], Any]] = None,
                 detector_factory: Optional[Callable[[], Any]] = None, clock: Callable[[], float] = time.monotonic, fps: float = 15.0):
        self.on_event = on_event
        self.capture_factory = capture_factory or _cv2_capture
        self.detector_factory = detector_factory or _mediapipe_detector
        self.clock = clock
        self.period = 1.0 / fps
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self.running = False

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="cockpit-gestures", daemon=True)
        self._thread.start()

    def stop(self, wait: float = 2.0) -> None:
        self._stop.set()
        t = self._thread
        if t is not None and t is not threading.current_thread():
            t.join(wait)

    def _run(self) -> None:
        cap = det = None
        try:
            cap = self.capture_factory()
            det = self.detector_factory()
            self.running = True
            self.on_event("camera_on", "")
            hold = OpenPalmHold()
            while not self._stop.is_set():
                t0 = self.clock()
                ok, frame = cap.read()
                if not ok:
                    raise RuntimeError("the camera stopped giving frames")
                lm = det(frame)
                frame = None                              # dropped: nothing is kept
                if hold.update(lm, self.clock()) == "interrupt":
                    self.on_event("interrupt", "open hand held for one second")
                self._stop.wait(max(0.0, self.period - (self.clock() - t0)))
        except Exception as e:
            self.on_event("error", f"{type(e).__name__}: {e}"[:200])
        finally:
            for obj in (cap, det):
                for name in ("release", "close"):
                    fn = getattr(obj, name, None)
                    if callable(fn):
                        try:
                            fn()
                        except Exception:
                            pass
            self.running = False
            self.on_event("camera_off", "")


def _cv2_capture():                                        # pragma: no cover - needs a camera and opencv
    import cv2

    cap = cv2.VideoCapture(0)
    if not cap.isOpened():
        raise RuntimeError("no camera could be opened")
    return cap


def _mediapipe_detector():                                 # pragma: no cover - needs mediapipe
    import cv2
    import mediapipe as mp

    hands = mp.solutions.hands.Hands(max_num_hands=1, model_complexity=0, min_detection_confidence=0.6)

    def detect(frame) -> Optional[List[Point]]:
        res = hands.process(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
        if not res.multi_hand_landmarks:
            return None
        return [(p.x, p.y) for p in res.multi_hand_landmarks[0].landmark]

    detect.close = hands.close                             # type: ignore[attr-defined]
    return detect
