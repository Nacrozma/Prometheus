"""Cockpit telemetry: real readings from this computer and from Prometheus, each with its source, unit and
refresh interval.

Nothing here is estimated or decorative. A reading whose source does not exist on this computer (no battery, no
portable GPU counter) is reported as unavailable with the reason, never as a number. A source that fails while
running (psutil raising, a vanished data folder) becomes unavailable with the error text until it works again.

The sampler is pure Python and has no Qt dependency: the Cockpit page calls `sample()` from a timer while it is
visible and stops calling it while hidden, so nothing is polled in the background.
"""

from __future__ import annotations

import collections
import os
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Deque, Dict, List, Optional

HISTORY = 60          # samples kept per reading (the sparkline); bounded


@dataclass
class Reading:
    key: str
    label: str
    unit: str
    source: str                     # where the number comes from, in words
    interval_s: float               # how often it is refreshed
    value: Optional[float] = None   # None while unavailable or not yet sampled
    text: str = ""                  # the value as shown (with its unit added by the view)
    detail: str = ""                # second line: "of 16 GB", "last reply …"
    percent: Optional[float] = None # 0-100 for a bar, when the reading is a share of something
    available: bool = True
    reason: str = ""                # why it is unavailable
    warn: bool = False
    sampled_at: float = 0.0
    history: Deque[float] = field(default_factory=lambda: collections.deque(maxlen=HISTORY))

    def as_dict(self) -> Dict[str, Any]:
        return {"key": self.key, "label": self.label, "unit": self.unit, "source": self.source, "interval_s": self.interval_s,
                "value": self.value, "text": self.text, "detail": self.detail, "percent": self.percent,
                "available": self.available, "reason": self.reason, "warn": self.warn, "sampled_at": self.sampled_at,
                "history": list(self.history)}


def _gb(b: float) -> float:
    return b / 1e9


def _fmt(v: float, digits: int = 1) -> str:
    return f"{v:.{digits}f}"


class Telemetry:
    """Samples each reading at its own interval. `psutil_mod`, `router_fn` and `arm_fn` are injectable for tests."""

    def __init__(self, data_dir: str, router_fn: Optional[Callable[[], Any]] = None, arm_fn: Optional[Callable[[], Dict[str, Any]]] = None,
                 psutil_mod: Any = None, clock: Callable[[], float] = time.monotonic):
        self.data_dir = data_dir
        self.router_fn = router_fn
        self.arm_fn = arm_fn
        self.clock = clock
        if psutil_mod is None:
            try:
                import psutil as psutil_mod  # type: ignore[no-redef]
            except Exception:                 # psutil is a dependency, but never let its absence break the page
                psutil_mod = None
        self.ps = psutil_mod
        self._proc = None
        self._net_last: Optional[tuple] = None
        self.readings: Dict[str, Reading] = {}
        for r in (
            Reading("cpu", "Processor", "%", "psutil · all cores", 1.0),
            Reading("memory", "Memory", "GB", "psutil · system RAM", 2.0),
            Reading("process", "Prometheus", "MB", "this process, resident memory", 2.0),
            Reading("disk", "Data disk free", "GB", "drive of the data folder", 30.0),
            Reading("network", "Network", "MB/s", "psutil · all adapters, down / up", 1.0),
            Reading("provider", "Model provider", "", "the router: last provider and model used", 2.0),
            Reading("arm", "Arm controller", "", "Robot arm → Controller link", 1.0),
            Reading("battery", "Battery", "%", "psutil · battery sensor", 30.0),
            Reading("gpu", "Graphics processor", "", "no portable source", 3600.0),
        ):
            self.readings[r.key] = r
        if self.ps is None:
            for k in ("cpu", "memory", "process", "disk", "network", "battery"):
                self._unavailable(k, "psutil is not installed")
        g = self.readings["gpu"]
        g.available, g.text, g.reason = False, "not available", "no portable source on this system"
        self._next: Dict[str, float] = {k: 0.0 for k in self.readings}
        if self.ps is not None:
            try:
                self.ps.cpu_percent(interval=None)        # primes the counter; the first real value comes 1 s later
            except Exception:
                pass

    # ----- sampling -----
    def sample(self, force: bool = False) -> List[str]:
        """Refresh every reading whose interval has elapsed; returns the keys that changed."""
        now = self.clock()
        changed = []
        for key, r in self.readings.items():
            if not force and now < self._next[key]:
                continue
            self._next[key] = now + r.interval_s
            fn = getattr(self, f"_s_{key}", None)
            if fn is None:
                continue
            try:
                fn(r)
            except Exception as e:                       # a failing source is reported, not hidden
                self._unavailable(key, f"{type(e).__name__}: {e}"[:160])
            r.sampled_at = time.time()
            if r.available and r.value is not None:
                r.history.append(float(r.value))
            changed.append(key)
        return changed

    def snapshot(self) -> List[Dict[str, Any]]:
        return [r.as_dict() for r in self.readings.values()]

    def _unavailable(self, key: str, reason: str) -> None:
        r = self.readings[key]
        r.available, r.value, r.percent, r.reason, r.text, r.detail = False, None, None, reason, "not available", ""

    def _ok(self, r: Reading) -> None:
        r.available, r.reason = True, ""

    def _need_ps(self) -> None:
        if self.ps is None:
            raise RuntimeError("psutil is not installed")

    def _s_cpu(self, r: Reading) -> None:
        self._need_ps()
        v = float(self.ps.cpu_percent(interval=None))
        self._ok(r)
        r.value, r.percent, r.text, r.detail = v, v, _fmt(v, 0), ""
        r.warn = v >= 90

    def _s_memory(self, r: Reading) -> None:
        self._need_ps()
        vm = self.ps.virtual_memory()
        used = float(vm.total - vm.available)
        self._ok(r)
        r.value, r.percent = _gb(used), float(vm.percent)
        r.text, r.detail = _fmt(_gb(used)), f"of {_fmt(_gb(vm.total), 0)} GB"
        r.warn = vm.percent >= 90

    def _s_process(self, r: Reading) -> None:
        self._need_ps()
        if self._proc is None:
            self._proc = self.ps.Process(os.getpid())
        rss = float(self._proc.memory_info().rss)
        self._ok(r)
        r.value, r.text, r.detail, r.percent = rss / 1e6, _fmt(rss / 1e6, 0), "", None

    def _s_disk(self, r: Reading) -> None:
        self._need_ps()
        du = self.ps.disk_usage(self.data_dir)
        self._ok(r)
        r.value, r.text = _gb(du.free), _fmt(_gb(du.free), 0)
        r.percent = float(du.percent)                     # the bar shows how full the drive is
        r.detail = f"{100 - du.percent:.0f} % of {_fmt(_gb(du.total), 0)} GB free"
        r.warn = du.free < 2e9

    def _s_network(self, r: Reading) -> None:
        self._need_ps()
        c = self.ps.net_io_counters()
        now = self.clock()
        last, self._net_last = self._net_last, (now, float(c.bytes_recv), float(c.bytes_sent))
        if last is None or now <= last[0]:
            self._ok(r)
            r.value, r.text, r.detail = None, "…", "measuring (needs two samples)"
            return
        dt = now - last[0]
        down = max(0.0, (c.bytes_recv - last[1]) / dt / 1e6)
        up = max(0.0, (c.bytes_sent - last[2]) / dt / 1e6)
        self._ok(r)
        r.value, r.text, r.detail, r.percent = down, f"{_fmt(down)} ↓ {_fmt(up)} ↑", "", None

    def _s_battery(self, r: Reading) -> None:
        self._need_ps()
        fn = getattr(self.ps, "sensors_battery", None)
        b = fn() if fn else None
        if b is None:
            self._unavailable("battery", "no battery on this computer")
            r.text = "no battery"
            return
        self._ok(r)
        r.value, r.percent, r.text = float(b.percent), float(b.percent), _fmt(b.percent, 0)
        r.detail = "charging" if b.power_plugged else "on battery"
        r.warn = (not b.power_plugged) and b.percent < 15

    def _s_provider(self, r: Reading) -> None:
        router = self.router_fn() if self.router_fn else None
        if router is None:
            self._unavailable("provider", "no router")
            return
        self._ok(r)
        r.value = None
        if not getattr(router, "configured", False):
            r.text, r.detail, r.warn = "none", str(getattr(router, "error", "") or "no key and no Ollama found")[:90], True
            return
        used = getattr(router, "last_used_provider", None)
        model = getattr(router, "last_used_model", None) or getattr(router, "default_model", "")
        r.warn = False
        if used:
            r.text, r.detail = str(used), f"last used · {model}"
        else:
            r.text, r.detail = str(getattr(router, "provider", "") or "configured"), f"not used yet · {model}"

    def _s_arm(self, r: Reading) -> None:
        info = self.arm_fn() if self.arm_fn else None
        self._ok(r)
        r.value = None
        if not info or not info.get("connected"):
            r.text, r.detail, r.warn = "not connected", "", False
            return
        r.text = str(info.get("label", "connected"))
        r.detail = str(info.get("target", ""))
        r.warn = info.get("tone") in ("danger", "warn")
