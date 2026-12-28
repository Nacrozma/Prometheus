"""The desktop's link to the arm controller (P5). No Qt here: the Robot arm page drives it, tests drive it directly.

What the desktop may do: list ports (never opening one to look), connect, show the controller's real state, send
E-STOP and DISARM (always accepted), acknowledge a latched fault and arm deliberately, both with a named person and
recorded in the audit log. What it never does: send motion. There is no motion command in this module; the
simulation studio's sliders drive arm_sim, not this link.

Threading. A LinkWorker thread owns the ArmBridge: it runs queued operations and, between them, keeps the link
alive (heartbeat + status while armed, status alone otherwise; GET_STATUS does not feed the controller's watchdog).
E-STOP does not wait in the queue: estop_now() writes the frame from the calling thread at once (writes are
serialised per frame by a lock, so it cannot interleave with a worker frame), then the queued bookkeeping follows.
Dead man: the page calls ui_alive() on its timer; if the window stops doing that for UI_DEADMAN_S while armed
(a frozen interface cannot be used to stop the arm), the worker stops the heartbeats and latches a host fault, so
the controller's own watchdog latches a communication fault half a second later.

Simulated controller: target SIM_TARGET runs the Python model of the firmware in real time. Like a board, it outlives
a disconnect (a latched fault is still there on reconnect). It is labelled as a simulation everywhere it is shown;
nothing about it is evidence about hardware.
"""

from __future__ import annotations

import collections
import queue
import threading
import time
from concurrent.futures import Future
from typing import Any, Callable, Deque, Dict, List, Optional, Tuple

import arm_bridge as br

SIM_TARGET = "sim"
SIM_LABEL = "Simulated controller (firmware model, no hardware)"
UI_DEADMAN_S = 1.0
STEP_S = 0.05                     # worker period: keepalive at 20 Hz while armed (the watchdog is 0.5 s)


class RealtimeSimTransport:
    """The firmware model on the wall clock, so the desktop's real-time worker can drive it like a serial port.
    It has no advance(): ArmBridge therefore treats it as real (time.monotonic, time.sleep)."""

    is_simulation = True

    def __init__(self, firmware: Optional[br.FirmwareSim] = None, clock: Callable[[], float] = time.monotonic):
        self._clock = clock
        self._t0 = clock()
        self.firmware = firmware or br.FirmwareSim(now=0.0)
        self._lock = threading.Lock()

    def now(self) -> float:
        return self._clock() - self._t0

    def write(self, data: bytes) -> None:
        with self._lock:
            self.firmware.feed(data, self.now())

    def read(self) -> bytes:
        with self._lock:
            self.firmware.tick(self.now())
            return self.firmware.read()

    def reset_output_buffer(self) -> None:
        pass

    def close(self) -> None:
        pass


class LockedTransport:
    """Serialises whole-frame writes so estop_now() from the UI thread never interleaves with a worker frame."""

    def __init__(self, inner):
        self.inner = inner
        self._wlock = threading.Lock()
        self.is_simulation = bool(getattr(inner, "is_simulation", False))

    def write(self, data: bytes) -> None:
        with self._wlock:
            self.inner.write(data)

    def read(self) -> bytes:
        return self.inner.read()

    def reset_output_buffer(self) -> None:
        with self._wlock:
            getattr(self.inner, "reset_output_buffer", lambda: None)()

    def close(self) -> None:
        self.inner.close()


def list_targets() -> Tuple[List[Tuple[str, str]], str]:
    """[(target, label)] with the simulated controller last, and why real ports are unavailable ("" when listed)."""
    ports, why = br.list_serial_ports()
    out = [(dev, f"{dev} — {desc}" if desc else dev) for dev, desc in (ports or [])]
    out.append((SIM_TARGET, SIM_LABEL))
    return out, why


def _open(target: str):
    if target == SIM_TARGET:
        return RealtimeSimTransport()
    return br.SerialTransport(target)


class ArmLink:
    """One controller link: the operations the desktop offers, each audited. Synchronous; LinkWorker threads it."""

    def __init__(self, audit: Optional[Callable[[str, dict, str], None]] = None, opener: Callable[[str], Any] = _open,
                 clock: Callable[[], float] = time.monotonic):
        self._audit = audit or (lambda action, detail, outcome: None)
        self._open = opener
        self._clock = clock
        self.target = ""
        self.transport: Optional[LockedTransport] = None
        self.bridge: Optional[br.ArmBridge] = None
        self.last_error = ""
        self.last_ui = clock()
        self.deadman_tripped = False
        self.notes: Deque[dict] = collections.deque(maxlen=50)
        self._sim = None                                  # one simulated controller per link: it keeps its latches

    # ------------------------------------------------------------------ helpers
    def _note(self, text: str, tone: str = "neutral") -> None:
        self.notes.append({"wall": time.time(), "text": text, "tone": tone, "source": "desktop"})

    def _record(self, action: str, detail: dict, outcome: str) -> None:
        try:
            self._audit(f"desktop.arm_{action}", {"target": self.target, **detail}, outcome)
        except Exception as e:                           # an audit failure is shown, never swallowed silently
            self._note(f"Audit log write failed: {e}", "err")

    @staticmethod
    def _operator(operator: str) -> str:
        op = " ".join(str(operator or "").split())
        if not op:
            raise br.ArmSafetyError("type the name of the person responsible", "operator")
        return op[:80]

    @property
    def simulated(self) -> bool:
        return bool(self.transport and self.transport.is_simulation)

    # ------------------------------------------------------------------ operations
    def connect(self, target: str) -> dict:
        if self.bridge is not None:
            self.disconnect()
        self.target = target
        try:
            if target == SIM_TARGET:
                # like a real board, the simulated controller outlives the connection: reconnecting shows its latch
                self._sim = self._sim or self._open(target)
                inner = self._sim
            else:
                inner = self._open(target)
            self.transport = LockedTransport(inner)
            self.bridge = br.ArmBridge(self.transport)
            if target != SIM_TARGET:
                time.sleep(2.0)                          # most boards reset when the port opens; let it boot
            hello = self.bridge.connect()
        except (br.ArmSafetyError, OSError, ImportError, ValueError) as e:
            self.last_error = str(e)
            self._record("connect", {}, f"failed: {e}")
            self._note(f"Could not connect: {e}", "err")
            self._close()
            return {"ok": False, "message": str(e)}
        self.last_error = ""
        self.last_ui = self._clock()
        self.deadman_tripped = False
        self._record("connect", {"firmware_build": hello.get("firmware_build"), "reset_cause": hello.get("reset_cause")}, "success")
        self._note(f"Connected to {target if target != SIM_TARGET else 'the simulated controller'} "
                   f"(firmware build {hello.get('firmware_build')}). Connecting does not arm.", "ok")
        return {"ok": True, "hello": hello}

    def _close(self) -> None:
        try:
            if self.transport is not None:
                self.transport.close()
        except Exception:
            pass
        self.transport = None
        self.bridge = None

    def disconnect(self) -> dict:
        """Disarm first if armed (closing an armed link would leave the arm held until the watchdog latches)."""
        if self.bridge is not None and self.bridge.armed:
            try:
                self.bridge.disarm()
            except br.ArmSafetyError:
                pass
        self._record("disconnect", {}, "success")
        self._note("Disconnected. The controller keeps its own state; reconnecting never arms it.")
        self._close()
        return {"ok": True}

    def estop_now(self) -> dict:
        """Callable from any thread: the E-STOP frame goes out immediately (queued output dropped first)."""
        t = self.transport
        if t is None:
            return {"ok": False, "message": "No controller link: use the physical e-stop."}
        try:
            t.reset_output_buffer()
            t.write(br.encode_frame(br.CMD_ESTOP))
        except Exception as e:
            return {"ok": False, "message": f"E-STOP could not be sent ({e}): use the physical e-stop."}
        return {"ok": True}

    def estop(self) -> dict:
        if self.bridge is None:
            return {"ok": False, "message": "No controller link: use the physical e-stop."}
        try:
            self.bridge.estop()
        except br.ArmSafetyError as e:
            self._record("estop", {}, f"failed: {e}")
            return {"ok": False, "message": f"{e} Use the physical e-stop."}
        self._record("estop", {}, "success")
        self._note("E-STOP sent. A software stop holds the pose with servos powered; only the e-stop contact cuts power.", "err")
        return {"ok": True}

    def disarm(self) -> dict:
        if self.bridge is None:
            return {"ok": False, "message": "Not connected."}
        try:
            self.bridge.disarm()
        except br.ArmSafetyError as e:
            self._record("disarm", {}, f"failed: {e}")
            return {"ok": False, "message": str(e)}
        self._record("disarm", {}, "success")
        self._note("Disarmed. Servos hold the last pose; motion is refused.")
        return {"ok": True}

    def acknowledge(self, operator: str) -> dict:
        if self.bridge is None:
            return {"ok": False, "message": "Not connected."}
        try:
            op = self._operator(operator)
            self.bridge.ack_fault(operator=op)
        except br.ArmSafetyError as e:
            self._record("acknowledge_fault", {"operator": str(operator or "")[:80]}, f"refused: {e}")
            return {"ok": False, "message": str(e)}
        self.deadman_tripped = False
        self._record("acknowledge_fault", {"operator": op}, "success")
        self._note(f"Fault acknowledged by {op}. The arm is disarmed; arming is a separate, deliberate step.", "warn")
        return {"ok": True}

    def arm(self, operator: str, checklist: Dict[str, bool]) -> dict:
        if self.bridge is None:
            return {"ok": False, "message": "Not connected."}
        missing = [k for k, v in (checklist or {}).items() if not v]
        if not checklist or missing:
            msg = "Every check must be confirmed before arming: " + ", ".join(missing or ["checklist"])
            self._record("arm", {"operator": str(operator or "")[:80], "unconfirmed": missing or ["checklist"]}, f"refused: {msg}")
            return {"ok": False, "message": msg}
        try:
            op = self._operator(operator)
            self.last_ui = self._clock()
            self.bridge.arm(operator=op)
        except br.ArmSafetyError as e:
            self._record("arm", {"operator": str(operator or "")[:80], "checklist": sorted(checklist)}, f"refused: {e}")
            return {"ok": False, "message": str(e)}
        self._record("arm", {"operator": op, "checklist": sorted(checklist)}, "success")
        self._note(f"Armed by {op}. Holding the pose; the desktop sends no motion.", "warn")
        return {"ok": True}

    # ------------------------------------------------------------------ the worker's heartbeat
    def ui_alive(self) -> None:
        self.last_ui = self._clock()

    def step(self) -> None:
        b = self.bridge
        if b is None or b.link != "connected":
            return
        try:
            if b.armed:
                if self._clock() - self.last_ui > UI_DEADMAN_S:
                    self.deadman_tripped = True
                    b._fault(f"the desktop window stopped responding for over {UI_DEADMAN_S:.0f} s; heartbeats stopped")
                    self._record("deadman", {}, "heartbeats stopped")
                    self._note("The window stopped responding: heartbeats stopped, the controller will latch a watchdog fault.", "err")
                    return
                b.keepalive()
            else:
                b._write(br.encode_frame(br.CMD_GET_STATUS))
                b.poll()
        except br.ArmSafetyError as e:
            self._note(f"Link fault: {e}", "err")

    def snapshot(self) -> dict:
        b = self.bridge
        d = br.describe_state(b)
        st = (b.fw if b else None) or {}
        hello = (b.hello if b else None) or {}
        age = b.status_age() if b else None
        flags = st.get("flags", 0)
        return {
            **d,
            "target": self.target, "simulated": self.simulated, "connected": bool(b and b.link == "connected"),
            "host_armed": bool(b and b.armed), "host_fault": (b.host_fault if b else None) or "", "deadman": self.deadman_tripped,
            "firmware_build": hello.get("firmware_build"), "protocol": hello.get("protocol"), "session": b.session if b else 0,
            "reset_cause": hello.get("reset_cause"),
            "state_code": st.get("state"), "fault": br.FAULT_NAMES.get(st.get("last_fault", 0), "") if st else "",
            "loop_open": bool(flags & br.FLAG_LOOP_OPEN), "attached": bool(flags & br.FLAG_ATTACHED),
            "commanded_deg": list(st.get("angles_deg", ())) if st else [],
            "rejected": st.get("rejected"), "status_age_s": None if age is None else round(age, 3),
            "refusals": [dict(r) for r in list(b.refusals)[-5:]] if b else [],
            "events": [dict(e) for e in list(b.events)[-12:]] if b else [],
            "notes": list(self.notes)[-12:], "last_error": self.last_error,
            "activity": self.activity(),
            "taken_at": time.time(),
        }

    def activity(self, n: int = 24) -> List[dict]:
        """Desktop notes and host events (refusals included) on one wall-clock timeline, newest first."""
        rows = [dict(x) for x in self.notes]
        b = self.bridge
        if b is not None:
            offset = time.time() - b._now()                # host events carry the host clock; place them on the wall clock
            for e in b.events:
                tone = "warn" if e["event"] in ("refused", "host fault", "disarmed by fault") else "neutral"
                text = e["event"] + (f": {e['detail']}" if e.get("detail") else "")
                rows.append({"wall": e["t"] + offset, "text": text, "tone": tone, "source": "host"})
        rows.sort(key=lambda r: r["wall"], reverse=True)
        return rows[:n]


class LinkWorker:
    """Runs an ArmLink on its own thread. submit() returns a Future; snapshot() is safe from any thread."""

    def __init__(self, link: ArmLink, period: float = STEP_S):
        self.link = link
        self.period = period
        self._q: "queue.Queue[Tuple[str, tuple, dict, Future]]" = queue.Queue()
        self._snap: Dict[str, Any] = link.snapshot()
        self._snap_lock = threading.Lock()
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="arm-link", daemon=True)
        self._thread.start()

    def submit(self, op: str, *args, **kwargs) -> Future:
        fut: Future = Future()
        self._q.put((op, args, kwargs, fut))
        return fut

    def estop(self) -> dict:
        """Immediate frame from this thread, then the bookkeeping on the worker."""
        out = self.link.estop_now()
        self.submit("estop")
        return out

    def ui_alive(self) -> None:
        self.link.ui_alive()

    def snapshot(self) -> dict:
        with self._snap_lock:
            return dict(self._snap)

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                op, args, kwargs, fut = self._q.get(timeout=self.period)
            except queue.Empty:
                op = None
            if op is not None:
                try:
                    fut.set_result(getattr(self.link, op)(*args, **kwargs))
                except Exception as e:                    # reported to the caller, never lost
                    fut.set_result({"ok": False, "message": f"{type(e).__name__}: {e}"})
            try:
                self.link.step()
            except Exception as e:
                self.link._note(f"Link error: {e}", "err")
            snap = self.link.snapshot()
            with self._snap_lock:
                self._snap = snap

    def stop(self, timeout: float = 2.0) -> None:
        """Disconnect (disarming first) and end the thread."""
        if self.link.bridge is not None:
            self.submit("disconnect")
        deadline = time.monotonic() + timeout
        while not self._q.empty() and time.monotonic() < deadline:
            time.sleep(0.02)
        self._stop.set()
        self._thread.join(timeout)
