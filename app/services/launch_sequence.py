"""Stellar Genesis: the timeline and start-up checks of Prometheus's launch sequence.

Pure Python (no Qt), so the whole policy is unit-tested headless. The painter lives in `app/ui/launch.py`.

The story is told on one "concept" timeline (seconds), from a falling spark to the hand-off to Home:

    0.0  the stolen spark        5.6  ignition (flash and shockwave at 6.0)    9.6  "Created with love."
    1.3  nebula collapse         6.1  a sun is born, its orbits drawn in      12.0  hand-off to Home (13.4 end)
    3.6  protostar and jets      8.0  PROMETHEUS forms from embers

Three versions play that timeline differently:
* cinematic  - the whole story (13.4 s), on the first launch and once after a feature update;
* everyday   - the same story compressed to about 2.6 s by mapping real time onto a few key moments;
* reduced    - Reduce motion: a still frame of the newborn sun, then a fade (with the dedication on first launch).

Skipping jumps to the hand-off, so the sun always lands where Home shows it. Design: docs/redesign/
SOLAR_ENGINEERING_PROPOSAL.md section 9 and docs/RENAISSANCE_LAUNCH_ANIMATION.md.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any, List, Optional, Sequence, Tuple

CINEMATIC, EVERYDAY, REDUCED = "cinematic", "everyday", "reduced"
MODES = (CINEMATIC, EVERYDAY, REDUCED)

TOTAL = 13.4  # end of the cinematic story
HANDOFF = 12.0  # the sun starts flying to Home
STILL = 10.6  # the frame Reduce motion shows: sun, orbits, name and words all present
IGNITION = 6.0
PHASES: Tuple[Tuple[str, float], ...] = (
    ("The stolen spark", 0.0),
    ("Nebula collapse", 1.3),
    ("Protostar and jets", 3.6),
    ("Ignition", 5.6),
    ("A sun is born", 6.1),
    ("Identity", 8.0),
    ("Created with love.", 9.6),
    ("Hand-off to Home", HANDOFF),
)
# everyday: (concept start, concept end, real seconds) - the moments worth keeping, played back to back
SHORT_SEGMENTS: Tuple[Tuple[float, float, float], ...] = (
    (0.55, 1.4, 0.35),
    (5.62, 6.7, 0.8),
    (7.4, 8.0, 0.3),
    (8.7, 9.7, 0.45),
    (HANDOFF, TOTAL, 0.7),
)
REDUCED_FIRST = 4.4  # still frame long enough to read the dedication, then the fade
REDUCED_EVERYDAY = 1.6
REDUCED_FADE = 0.9
# when each boot-check line appears (real seconds): first line, gap between lines, time until its result
CHECK_TIMING = {CINEMATIC: (1.6, 0.9, 0.5), EVERYDAY: (0.15, 0.3, 0.2), REDUCED: (0.2, 0.35, 0.2)}


def clamp(x: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return lo if x < lo else hi if x > hi else x


def seg(t: float, a: float, b: float) -> float:
    """0 before a, 1 after b, linear in between."""
    return clamp((t - a) / (b - a))


def intro_key(version: str) -> str:
    """The part of the version that earns a new cinematic: major.minor (a patch release does not)."""
    parts = str(version or "").split(".")
    return ".".join(parts[:2]) if len(parts) >= 2 else str(version or "")


def choose_mode(enabled: bool, reduced_motion: bool, seen: str, version: str) -> Optional[str]:
    """Which version plays at this start, or None when the sequence is switched off."""
    if not enabled:
        return None
    if reduced_motion:
        return REDUCED
    return CINEMATIC if str(seen or "") != intro_key(version) else EVERYDAY


@dataclass
class GenesisTimeline:
    """Real time in, concept time and fades out. `first` shows the dedication (cinematic and first-launch reduced)."""

    mode: str = EVERYDAY
    first: bool = False
    t: float = 0.0  # real seconds since the sequence started

    def __post_init__(self) -> None:
        if self.mode not in MODES:
            raise ValueError(f"unknown launch mode: {self.mode!r}")
        if self.mode == CINEMATIC:
            self.first = True

    @property
    def total(self) -> float:
        if self.mode == CINEMATIC:
            return TOTAL
        if self.mode == EVERYDAY:
            return sum(d for _, _, d in SHORT_SEGMENTS)
        return REDUCED_FIRST if self.first else REDUCED_EVERYDAY

    def concept_time(self, t: Optional[float] = None) -> float:
        t = self.t if t is None else t
        if self.mode == CINEMATIC:
            return clamp(t, 0.0, TOTAL)
        if self.mode == REDUCED:
            return STILL
        acc = 0.0
        for a, b, d in SHORT_SEGMENTS:
            if t <= acc + d:
                return a + (b - a) * clamp((t - acc) / d)
            acc += d
        return SHORT_SEGMENTS[-1][1]

    @property
    def skip_target(self) -> float:
        """Real time a skip jumps to: the start of the hand-off (never backwards)."""
        if self.mode == CINEMATIC:
            return HANDOFF
        if self.mode == EVERYDAY:
            return self.total - SHORT_SEGMENTS[-1][2]
        return self.total - REDUCED_FADE

    def skip(self) -> None:
        self.t = max(self.t, self.skip_target)

    def tick(self, dt: float) -> bool:
        """Advance by dt real seconds; True once the sequence has finished."""
        self.t = min(self.total, self.t + max(0.0, dt))
        return self.finished

    @property
    def finished(self) -> bool:
        return self.t >= self.total - 1e-9

    @property
    def handoff(self) -> float:
        """0..1 progress of the sun's flight to Home (0 throughout Reduce motion: it does not move)."""
        return 0.0 if self.mode == REDUCED else seg(self.concept_time(), HANDOFF, TOTAL)

    @property
    def home_alpha(self) -> float:
        """How much of Home shows through (0: the scene covers it, 1: the scene has gone)."""
        if self.mode == REDUCED:
            return seg(self.t, self.total - REDUCED_FADE, self.total)
        return seg(self.concept_time(), HANDOFF + 0.5, TOTAL)

    @property
    def phase(self) -> str:
        if self.mode == REDUCED:
            return "Still frame, then fade"
        ct = self.concept_time()
        name = PHASES[0][0]
        for n, start in PHASES:
            if ct >= start:
                name = n
        return name

    def check_reveal(self, index: int) -> Tuple[bool, bool]:
        """(visible, result shown) for boot-check line `index` at the current real time."""
        first, gap, result = CHECK_TIMING[self.mode]
        at = first + index * gap
        return self.t >= at, self.t >= at + result


# ----- start-up checks -----
OK, WARN, FAIL = "ok", "warn", "fail"


@dataclass(frozen=True)
class BootCheck:
    label: str
    result: str
    level: str = OK


def gather_boot_checks(core: Any, settings: Any) -> List[BootCheck]:
    """Real start-up state, read from what is already loaded. Nothing here contacts a network service:
    the model line reports whether a provider is configured, not that it answered."""
    checks: List[BootCheck] = []

    def guard(fn, fallback: BootCheck) -> None:
        try:
            checks.append(fn())
        except Exception:
            checks.append(fallback)

    def data_folder() -> BootCheck:
        data = core.paths().get("data", "")
        ok = bool(data) and os.path.isdir(data) and os.access(data, os.W_OK)
        return BootCheck("State · data folder", "OK" if ok else "NOT WRITABLE", OK if ok else FAIL)

    def memory() -> BootCheck:
        n = int(core.memory_stats().get("facts", 0))
        return BootCheck(f"Memory · {n} fact{'s' if n != 1 else ''}", "OK")

    def lab() -> BootCheck:
        # counted by file name, as ExperimentStore.list() does, without opening every record at start-up
        root = os.path.join(core.p.ENG_DIR, "experiments")
        names = os.listdir(root) if os.path.isdir(root) else []
        n = sum(1 for f in names if f.startswith("EXP-") and f.endswith(".json"))
        return BootCheck(f"Engineering lab · {n} experiment{'s' if n != 1 else ''}", "OK")

    def safety() -> BootCheck:
        if settings.get("auto_approve"):
            return BootCheck("Safety gate · auto-approve on", "OPEN", WARN)
        return BootCheck("Safety gate · approvals on", "ARMED")

    def model() -> BootCheck:
        router = core.router
        if not getattr(router, "configured", False):
            return BootCheck("Model · no provider set up", "NOT SET UP", FAIL)
        order: Sequence[str] = core.router_status().get("current_priority_order") or []
        first = str(order[0]) if order else "provider"
        return BootCheck(f"Model · {first}", "CONFIGURED")

    guard(data_folder, BootCheck("State · data folder", "UNKNOWN", WARN))
    guard(memory, BootCheck("Memory", "UNREADABLE", WARN))
    guard(lab, BootCheck("Engineering lab", "UNREADABLE", WARN))
    guard(safety, BootCheck("Safety gate", "UNKNOWN", WARN))
    guard(model, BootCheck("Model", "UNKNOWN", WARN))
    return checks
