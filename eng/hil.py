"""Hardware-in-the-loop (HIL) checks of the arm firmware's safety behaviour.

The same scenarios run against three targets, and each report says which one it came from:

    simulation model     arm_bridge.FirmwareSim (Python model) on a virtual clock
    firmware logic       the sketch itself compiled for this computer with a stubbed Arduino API
                         (eng.firmware_native; needs g++/clang++)
    bench                the real board over a serial port WITH THE SERVO SUPPLY DISCONNECTED: the firmware runs on
                         the microcontroller (USB power), no servo can move. Protocol, refusals, arming, faults and
                         watchdog timing are all observable without anything moving.

    python -m eng.hil --sim
    python -m eng.hil --native
    python -m eng.hil --port COM5 --servo-power-disconnected --operator "A. Person" --board "Uno R3" --json bench.json

This module never powers or moves anything, and it refuses a real port unless the operator states that the servo
supply is disconnected. Physical motion tests are separate, supervised steps in docs/hardware/ARM_BRINGUP.md.
A check that did not run (a manual step nobody answered) is reported as NOT RUN, never as a pass; a report is
`complete` only when every check ran.
"""
import argparse
import json
import os
import subprocess
import sys
import time
from dataclasses import asdict, dataclass, field
from typing import Callable, List, Optional

import arm_bridge as br

YAW = 0
EVIDENCE_SIM = "simulation model (Python model of the firmware)"
EVIDENCE_NATIVE = "firmware logic, host-compiled (stubbed Arduino API)"
EVIDENCE_BENCH = "bench HIL: firmware on the board, servo power disconnected"
PROCEDURE = "docs/hardware/ARM_BRINGUP.md section 9-11 and 16-18 (bench); scenario list in eng/hil.py"
IDENTITY_FIELDS = ("operator", "board", "board_revision", "servo_models", "power_supply", "serial_port", "notes")


@dataclass
class Check:
    name: str
    passed: Optional[bool]                    # None = not run
    expected: str
    measured: str
    detail: str = ""

    @property
    def status(self) -> str:
        return "NOT RUN" if self.passed is None else ("PASS" if self.passed else "FAIL")


@dataclass
class BenchReport:
    target: str
    evidence_class: str
    checks: List[Check] = field(default_factory=list)
    started: str = ""
    duration_s: float = 0.0
    identity: dict = field(default_factory=dict)

    @property
    def complete(self) -> bool:
        return bool(self.checks) and all(c.passed is not None for c in self.checks)

    @property
    def passed(self) -> bool:
        return self.complete and all(c.passed for c in self.checks)

    def counts(self) -> dict:
        return {s: sum(c.status == s for c in self.checks) for s in ("PASS", "FAIL", "NOT RUN")}

    def to_dict(self) -> dict:
        return {"target": self.target, "evidence_class": self.evidence_class, "passed": self.passed, "complete": self.complete,
                "counts": self.counts(), "started": self.started, "duration_s": round(self.duration_s, 3), "identity": self.identity,
                "procedure": PROCEDURE, "checks": [{**asdict(c), "status": c.status} for c in self.checks]}


def host_commit() -> str:
    """The host software revision: the git commit when run from a checkout, else the package version."""
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    try:
        r = subprocess.run(["git", "-C", root, "rev-parse", "--short=12", "HEAD"], capture_output=True, text=True, timeout=5)
        if r.returncode == 0 and r.stdout.strip():
            dirty = subprocess.run(["git", "-C", root, "status", "--porcelain"], capture_output=True, text=True, timeout=5).stdout.strip()
            return r.stdout.strip() + ("+uncommitted" if dirty else "")
    except (OSError, subprocess.SubprocessError):
        pass
    try:
        from app import __version__
        return f"Prometheus Desktop {__version__}"
    except Exception:
        return "unknown"


class _Probe:
    """Raw access next to the host, for frames a correct host would never send (stale, duplicate, foreign)."""

    def __init__(self, host: br.ArmBridge):
        self.h = host

    def motion(self, angles=None, session=None, seq=None) -> None:
        cmd = br.CMD_SET_ANGLES if angles is not None else br.CMD_HEARTBEAT
        if seq is None:
            self.h.seq += 1
            seq = self.h.seq
        self.h.transport.write(br.encode_frame(cmd, br.motion_payload(self.h.session if session is None else session, seq, angles)))

    def raw(self, frame: bytes) -> None:
        self.h.transport.write(frame)

    def last_refusal(self, cmd: int, since: int) -> Optional[dict]:
        self.h.poll()
        hits = [r for r in list(self.h.refusals)[since:] if r["cmd"] == cmd]
        return hits[-1] if hits else None


def _st(host: br.ArmBridge) -> Optional[dict]:
    try:
        return host.request_status()
    except br.ArmSafetyError:
        return None


def _fmt(st: Optional[dict]) -> str:
    if st is None:
        return "no reply"
    return f"state {st['state']} ({br.STATE_NAMES.get(st['state'], '?')}), fault {br.FAULT_NAMES.get(st['last_fault'], st['last_fault'])}"


def run_bench(transport, servo_power_disconnected: bool = False, ask: Optional[Callable[[str], bool]] = None,
              identity: Optional[dict] = None) -> BenchReport:
    """Run every scenario. `ask` answers manual steps (the hardware e-stop button); without it a real board's
    manual steps are NOT RUN. A simulated target presses its simulated button itself. A controller that breaks
    the sequence (refuses a step a correct firmware accepts) ends the run with a failing "bench aborted" check;
    the arm is e-stopped in every case."""
    sim = hasattr(transport, "advance")
    if not sim and not servo_power_disconnected:
        raise PermissionError("bench checks against a real board run only with the servo supply disconnected; "
                              "disconnect it and pass servo_power_disconnected=True (--servo-power-disconnected)")
    rep = BenchReport("", "")
    try:
        _run(transport, ask, identity, rep)
    except (br.ArmSafetyError, OSError, ValueError) as e:
        rep.checks.append(Check("bench aborted", False, "the full sequence completes", f"{type(e).__name__}: {e}"))
        try:
            br.ArmBridge(transport).estop()
        except Exception:
            pass
    return rep


def _run(transport, ask, identity, rep: BenchReport) -> None:
    sim = hasattr(transport, "advance")
    fw = getattr(transport, "firmware", None)
    native = sim and getattr(fw, "evidence_class", "") == EVIDENCE_NATIVE
    evidence = EVIDENCE_NATIVE if native else (EVIDENCE_SIM if sim else EVIDENCE_BENCH)
    host = br.ArmBridge(transport)
    p = _Probe(host)
    now, sleep = host._now, host._sleep
    rep.target = "firmware logic (compiled sketch)" if native else ("simulation model" if sim else "bench: firmware only, servo power disconnected")
    rep.evidence_class = evidence
    rep.started = time.strftime("%Y-%m-%dT%H:%M:%S")
    rep.identity = {**{k: "" for k in IDENTITY_FIELDS}, **(identity or {}), "host_software": host_commit(),
                    "configuration": {"limits_deg": br.LIMITS_DEG, "rest_deg": br.REST_DEG, "watchdog_s": br.WATCHDOG_S,
                                      "max_slew_dps": br.MAX_SLEW_DPS, "protocol": br.PROTOCOL_VERSION}}
    t0 = time.monotonic()
    add = rep.checks.append

    def probe_done():
        """A deliberate bad frame made the host latch its own fault (correctly). The bench, which sent it on
        purpose, clears that host flag again; the controller's state is untouched and re-read."""
        host.host_fault = None
        host.request_status()
        host.armed = host.fw is not None and host.fw["state"] == br.STATE_ARMED
        host.last_motion_at = now()

    def refusal_check(name, send, cmd, reason, extra_ok=lambda: True, expected=None):
        mark = len(host.refusals)
        send()
        sleep(0.03)
        r = p.last_refusal(cmd, mark)
        ok = r is not None and r["reason"] == reason and extra_ok()
        add(Check(name, ok, expected or f"REFUSED {br._REASON_NAMES[reason]}",
                  "no refusal" if r is None else f"REFUSED {r['reason_name']}: {r['text']}"))
        return ok

    # ------------------------------------------------------------------ 1. boot
    try:
        hello = host.connect()
    except br.ArmSafetyError as e:
        add(Check("controller answers HELLO (protocol 2)", False, f"protocol {br.PROTOCOL_VERSION}", str(e)))
        rep.duration_s = time.monotonic() - t0
        return
    rep.identity.update({"firmware_build": hello["firmware_build"], "protocol": hello["protocol"], "reset_cause": hello["reset_cause"]})
    st = host.fw
    add(Check("boots disarmed", st is not None and st["state"] == br.STATE_DISARMED, "state 3 (disarmed)", _fmt(st),
              "state 2: the hardware e-stop loop is open; state 4: brown-out/watchdog reset - inspect the supply" if st and st["state"] in (2, 4) else ""))
    if st is None:
        rep.duration_s = time.monotonic() - t0
        return
    add(Check("no servo output at boot", not st["flags"] & br.FLAG_ATTACHED, "servos not attached (no pulses) until the first arm",
              "attached" if st["flags"] & br.FLAG_ATTACHED else "not attached"))
    rest = st["angles_deg"]

    # ------------------------------------------------------------------ 2. refusals while disarmed
    refusal_check("motion refused while disarmed",
                  lambda: p.motion(tuple(min(hi, v + 10) if i == YAW else v for i, (v, (lo, hi)) in enumerate(zip(rest, br.LIMITS_DEG)))),
                  br.CMD_SET_ANGLES, br.R_NOT_ARMED, lambda: abs((_st(host) or {"angles_deg": [999]})["angles_deg"][YAW] - rest[YAW]) < 0.15)
    refusal_check("retired single-frame arm (protocol 1 CLEAR_ESTOP) refused", lambda: p.raw(br.encode_frame(br.CMD_CLEAR_ESTOP)),
                  br.CMD_CLEAR_ESTOP, br.R_OBSOLETE_COMMAND, lambda: (_st(host) or {}).get("state") == br.STATE_DISARMED)
    p.raw(br.encode_frame(br.CMD_ARM_CONFIRM, br.u16(host.session) + br.u16(0x1234))[:-1] + b"\x00")   # corrupted confirm
    p.raw(bytes([0x00, 0xA5, 0xFF, 0x13, 0x37, 0xA5, 0x02]))                                          # junk with stray start bytes
    sleep(0.05)
    st = _st(host)
    add(Check("corrupted frame rejected, parser resynchronises", st is not None and st["state"] == br.STATE_DISARMED,
              "still disarmed and answering", _fmt(st)))
    refusal_check("arm confirm without a challenge refused", lambda: p.raw(br.encode_frame(br.CMD_ARM_CONFIRM, br.u16(host.session) + br.u16(1))),
                  br.CMD_ARM_CONFIRM, br.R_NO_CHALLENGE)
    ch = host.request_arm()
    refusal_check("wrong challenge refused (and voided)", lambda: p.raw(br.encode_frame(br.CMD_ARM_CONFIRM, br.u16(host.session) + br.u16(ch ^ 0x5A5A))),
                  br.CMD_ARM_CONFIRM, br.R_BAD_CHALLENGE)
    refusal_check("the voided challenge cannot be reused", lambda: p.raw(br.encode_frame(br.CMD_ARM_CONFIRM, br.u16(host.session) + br.u16(ch))),
                  br.CMD_ARM_CONFIRM, br.R_NO_CHALLENGE)
    ch = host.request_arm()
    sleep(br.ARM_WINDOW_S + 0.3)
    refusal_check("expired challenge refused", lambda: p.raw(br.encode_frame(br.CMD_ARM_CONFIRM, br.u16(host.session) + br.u16(ch))),
                  br.CMD_ARM_CONFIRM, br.R_CHALLENGE_EXPIRED, lambda: (_st(host) or {}).get("state") == br.STATE_DISARMED)

    # ------------------------------------------------------------------ 3. the deliberate arm
    try:
        host.arm(operator=(identity or {}).get("operator") or "bench script")
        st = host.fw
        ok = st is not None and st["state"] == br.STATE_ARMED and not st["flags"] & br.FLAG_MOVING
        add(Check("deliberate arm (HELLO, challenge, confirm) arms and holds", ok, "state 0, not moving, servos attached",
                  _fmt(st) + ("" if st is None else f", flags 0x{st['flags']:02x}")))
    except br.ArmSafetyError as e:
        add(Check("deliberate arm (HELLO, challenge, confirm) arms and holds", False, "state 0", str(e)))
        host.estop()
        rep.duration_s = time.monotonic() - t0
        return

    # ------------------------------------------------------------------ 4. motion rules while armed
    host.keepalive()
    start = host.fw["angles_deg"]
    a0 = start[YAW]
    goal = min(br.LIMITS_DEG[YAW][1], a0 + 20.0)
    host.send_angles(tuple(goal if i == YAW else v for i, v in enumerate(start)))
    tA = now()
    sleep(0.1)
    s1 = host.keepalive()
    rate = (s1["angles_deg"][YAW] - a0) / max(1e-6, now() - tA) if s1 else float("nan")
    add(Check("slew limited", s1 is not None and 0 < rate <= br.MAX_SLEW_DPS * 1.15,
              f"0 < rate <= {br.MAX_SLEW_DPS:.0f} deg/s (+15% timing tolerance)", f"{rate:.1f} deg/s"))
    for _ in range(4):
        sleep(0.1)
        host.keepalive()
    held = host.fw["angles_deg"]
    bad = list(held)
    bad[4] = 150.0                                                           # gripper limit is 100
    refusal_check("out-of-range angle refused, never clamped", lambda: p.motion(tuple(bad)), br.CMD_SET_ANGLES, br.R_OUT_OF_RANGE,
                  lambda: abs((host.request_status() or {"angles_deg": [0] * 5})["angles_deg"][4] - held[4]) < 0.15)
    probe_done()
    seq_dup = host.seq + 1
    p.motion(tuple(held), seq=seq_dup)
    host.seq = seq_dup
    sleep(0.02)
    refusal_check("duplicate frame (same sequence number) refused", lambda: p.motion(tuple(held), seq=seq_dup), br.CMD_SET_ANGLES, br.R_STALE_SEQ)
    probe_done()
    refusal_check("out-of-order frame (older sequence number) refused", lambda: p.motion(tuple(held), seq=seq_dup - 1), br.CMD_SET_ANGLES, br.R_STALE_SEQ)
    probe_done()
    refusal_check("frame from another session refused", lambda: p.motion(tuple(held), session=host.session ^ 0x00FF), br.CMD_SET_ANGLES, br.R_WRONG_SESSION)
    probe_done()
    host.keepalive()
    sleep(0.02)
    mark = len(host.refusals)
    p.motion(tuple(held))
    p.motion(tuple(held))                                                    # back to back: < 10 ms apart
    sleep(0.03)
    r = p.last_refusal(br.CMD_SET_ANGLES, mark)
    add(Check("angle commands faster than one per 10 ms refused", r is not None and r["reason"] == br.R_RATE_LIMIT,
              "REFUSED rate_limit", "no refusal" if r is None else f"REFUSED {r['reason_name']}"))
    probe_done()
    st = host.fw
    add(Check("the refusals left it armed and holding", st is not None and st["state"] == br.STATE_ARMED and not st["flags"] & br.FLAG_MOVING,
              "state 0, not moving", _fmt(st)))
    for _ in range(3):
        sleep(0.05)
        host.keepalive()

    # ------------------------------------------------------------------ 5. communication loss latches
    st = host.fw
    a0 = st["angles_deg"][YAW]
    far = br.LIMITS_DEG[YAW][0] + 1.0 if a0 > 90 else br.LIMITS_DEG[YAW][1] - 1.0
    host.send_angles(tuple(far if i == YAW else v for i, v in enumerate(st["angles_deg"])))
    old_session, old_seq = host.session, host.seq
    delayed = br.encode_frame(br.CMD_SET_ANGLES, br.motion_payload(old_session, old_seq + 50, tuple(far if i == YAW else v for i, v in enumerate(st["angles_deg"]))))
    sleep(0.2)
    mid = _st(host)
    sleep(1.2)                                                               # the host goes silent (status polls do not feed the watchdog)
    late = _st(host)
    ok = late is not None and late["state"] == br.STATE_COMM_FAULT and late["last_fault"] == br.FAULT_WATCHDOG
    add(Check("watchdog latches a communication fault", ok, "state 1, fault: watchdog", _fmt(late)))
    if mid is not None and late is not None:
        travelled = abs(late["angles_deg"][YAW] - mid["angles_deg"][YAW])
        response = travelled / br.MAX_SLEW_DPS
        add(Check("motion stops after link loss", travelled < abs(far - mid["angles_deg"][YAW]) - 1.0 and response < br.WATCHDOG_S + 0.06 + (0.2 if not sim else 0),
                  f"stops within {br.WATCHDOG_S:.1f} s of the last frame (+60 ms; +200 ms for serial latency on a board)",
                  f"kept moving about {response * 1000:.0f} ms after the last status (from {travelled:.1f} deg at {br.MAX_SLEW_DPS:.0f} deg/s)"))
    sleep(1.0)
    still = _st(host)
    add(Check("the fault stays latched with nobody acting", still is not None and still["state"] == br.STATE_COMM_FAULT, "state 1 after another 1 s", _fmt(still)))

    # ------------------------------------------------------------------ 6. nothing brings motion back by itself
    mark = len(host.refusals)
    for _ in range(20):                                                      # repeated valid-looking frames of the old session
        p.motion(tuple(far if i == YAW else v for i, v in enumerate(late["angles_deg"] if late else rest)), session=old_session)
        sleep(0.02)
    p.raw(delayed)                                                           # a frame delayed from before the fault
    sleep(0.05)
    host.poll()
    refs = [r for r in list(host.refusals)[mark:] if r["cmd"] == br.CMD_SET_ANGLES]
    st = _st(host)
    ok = len(refs) == 21 and all(r["reason"] == br.R_NO_SESSION for r in refs) and st is not None and st["state"] == br.STATE_COMM_FAULT
    add(Check("valid, repeated and delayed frames after the fault do not resume", ok,
              "21 x REFUSED no_session; still state 1", f"{len(refs)} refusals ({sorted({r['reason_name'] for r in refs})}); {_fmt(st)}"))
    host.connect()                                                           # reconnect: a new session
    st = host.fw
    add(Check("reconnecting (new session) does not clear the fault", st is not None and st["state"] == br.STATE_COMM_FAULT, "state 1", _fmt(st)))
    refusal_check("old-session frame after reconnect refused", lambda: p.raw(delayed), br.CMD_SET_ANGLES, br.R_WRONG_SESSION)
    refusal_check("arming refused while the fault is latched", lambda: p.raw(br.encode_frame(br.CMD_ARM_REQUEST, br.u16(host.session))),
                  br.CMD_ARM_REQUEST, br.R_FAULT_LATCHED)
    host.host_fault = None
    try:
        host.ack_fault(operator=(identity or {}).get("operator") or "bench script")
        st = host.fw
        ok = st is not None and st["state"] == br.STATE_DISARMED and st["last_fault"] == br.FAULT_WATCHDOG
        add(Check("acknowledging leaves it disarmed (re-arm required)", ok, "state 3, last fault still shown", _fmt(st)))
    except br.ArmSafetyError as e:
        add(Check("acknowledging leaves it disarmed (re-arm required)", False, "state 3", str(e)))
    refusal_check("motion still refused after the acknowledgement", lambda: p.motion(tuple(rest)), br.CMD_SET_ANGLES, br.R_NOT_ARMED)
    before = host.request_status()
    try:
        host.arm(operator=(identity or {}).get("operator") or "bench script")
        for _ in range(5):
            sleep(0.1)
            host.keepalive()
        st = host.fw
        ok = (st is not None and before is not None and st["state"] == br.STATE_ARMED and not st["flags"] & br.FLAG_MOVING
              and abs(st["angles_deg"][YAW] - before["angles_deg"][YAW]) < 0.15)
        add(Check("re-arm resumes nothing (the pre-fault target is gone)", ok, "armed, holding the pose it had at the fault",
                  _fmt(st) + ("" if st is None or before is None else f", yaw {before['angles_deg'][YAW]:.1f} -> {st['angles_deg'][YAW]:.1f}")))
    except br.ArmSafetyError as e:
        add(Check("re-arm resumes nothing (the pre-fault target is gone)", False, "armed", str(e)))

    # ------------------------------------------------------------------ 7. a second host / restarted host while armed
    other = br.ArmBridge(transport)
    other.connect()
    st = _st(other)
    ok = st is not None and st["state"] == br.STATE_COMM_FAULT and st["last_fault"] == br.FAULT_SESSION_REPLACED
    add(Check("a new session while armed latches a fault (restarted host)", ok, "state 1, fault: session replaced", _fmt(st)))
    host = other
    p = _Probe(host)
    host.ack_fault(operator=(identity or {}).get("operator") or "bench script")
    host.arm(operator=(identity or {}).get("operator") or "bench script")

    # ------------------------------------------------------------------ 8. software e-stop
    host.keepalive()
    host.estop()
    sleep(0.05)
    st = _st(host)
    held = st["angles_deg"][YAW] if st else None
    p.motion((min(br.LIMITS_DEG[0][1], (held or 90) + 5),) + tuple(st["angles_deg"][1:]) if st else rest)
    p.motion()
    sleep(0.2)
    host.connect()
    st2 = _st(host)
    latched = st2 is not None and st2["state"] == br.STATE_ESTOP and held is not None and abs(st2["angles_deg"][YAW] - held) < 0.15
    add(Check("e-stop latches: motion, heartbeat and reconnecting do not clear it", latched, "state 2, pose unchanged", _fmt(st2)))
    refusal_check("arming refused during the e-stop", lambda: p.raw(br.encode_frame(br.CMD_ARM_REQUEST, br.u16(host.session))),
                  br.CMD_ARM_REQUEST, br.R_ESTOP_ACTIVE)
    host.ack_fault(operator=(identity or {}).get("operator") or "bench script")
    sleep(0.3)
    st = _st(host)
    add(Check("clearing the e-stop does not resume motion", st is not None and st["state"] == br.STATE_DISARMED and not st["flags"] & br.FLAG_MOVING,
              "state 3, not moving", _fmt(st)))

    # ------------------------------------------------------------------ 9. hardware e-stop loop (a person presses the button)
    def loop_steps(press: Callable[[], bool], release: Callable[[], bool]):
        if not press():
            add(Check("hardware e-stop loop latches", None, "state 2, loop open flag", "not run: nobody pressed the button"))
            add(Check("acknowledging refused while the loop is open", None, "REFUSED estop_loop_open", "not run"))
            add(Check("acknowledging accepted after release; still disarmed", None, "state 3", "not run"))
            return
        st = _st(host)
        add(Check("hardware e-stop loop latches", st is not None and st["state"] == br.STATE_ESTOP and bool(st["flags"] & br.FLAG_LOOP_OPEN),
                  "state 2, loop open flag", _fmt(st) + ("" if st is None else f", flags 0x{st['flags']:02x}")))
        refusal_check("acknowledging refused while the loop is open", lambda: p.raw(br.encode_frame(br.CMD_ACK_FAULT, br.u16(host.session))),
                      br.CMD_ACK_FAULT, br.R_ESTOP_LOOP_OPEN)
        release()
        sleep(0.3)
        try:
            host.ack_fault(operator=(identity or {}).get("operator") or "bench script")
            st = _st(host)
            add(Check("acknowledging accepted after release; still disarmed", st is not None and st["state"] == br.STATE_DISARMED, "state 3", _fmt(st)))
        except br.ArmSafetyError as e:
            add(Check("acknowledging accepted after release; still disarmed", False, "state 3", str(e)))

    if sim:
        loop_steps(lambda: (fw.set_estop_loop(False, transport.now), True)[1], lambda: (fw.set_estop_loop(True, transport.now), True)[1])
    elif ask is not None:
        loop_steps(lambda: ask("Press and HOLD the e-stop button, then answer yes"), lambda: ask("Release the e-stop button, then answer yes"))
    else:
        loop_steps(lambda: False, lambda: False)

    try:
        host.estop()                                                     # always leave it stopped
    except br.ArmSafetyError:
        pass
    rep.duration_s = time.monotonic() - t0


def record(report: BenchReport, store) -> dict:
    """Store the report as an experiment record (eng.experiments.ExperimentStore), labelled with its evidence class.
    A bench run is a 'hardware' record of FIRMWARE behaviour with the servo supply disconnected; it is never
    labelled 'hardware tested' for the arm, because nothing moved."""
    d = report.to_dict()
    kind = "simulation" if report.evidence_class != EVIDENCE_BENCH else "hardware"
    status = "simulation tested" if kind == "simulation" else "awaiting physical validation"
    rec = store.create(f"Arm firmware safety checks ({report.target})", kind,
                       objective="Verify the arm controller's safety state machine (P5): boot disarmed, latched faults, deliberate re-arm.",
                       outputs={"passed": d["passed"], "complete": d["complete"], **{f"checks_{k.lower().replace(' ', '_')}": v for k, v in d["counts"].items()}},
                       assumptions=[f"Evidence class: {report.evidence_class}.", "Servo motion, servo power and the e-stop power contact are NOT tested by this run."],
                       validation_status=status, evidence=report.evidence_class, tags=["arm", "safety", "hil", "p5"])
    rec["hil_report"] = d
    store.save(rec)
    store.attach_table(rec["id"], "checks", [{"check": c["name"], "status": c["status"], "expected": c["expected"], "measured": c["measured"],
                                               "detail": c["detail"]} for c in d["checks"]])
    return store.get(rec["id"])


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--sim", action="store_true", help="the Python model of the firmware")
    g.add_argument("--native", action="store_true", help="the sketch compiled for this computer (needs g++/clang++)")
    g.add_argument("--port")
    ap.add_argument("--servo-power-disconnected", action="store_true", help="required with --port: the servo supply is unplugged")
    for k in IDENTITY_FIELDS:
        if k != "serial_port":
            ap.add_argument("--" + k.replace("_", "-"), default="", help=f"recorded in the report ({k.replace('_', ' ')})")
    ap.add_argument("--json", metavar="FILE", help="write the report as JSON")
    ap.add_argument("--record", metavar="EXPERIMENTS_DIR", help="also store it as an experiment record in this folder")
    args = ap.parse_args(argv)
    if args.port and not args.servo_power_disconnected:
        ap.error("unplug the servo supply first, then add --servo-power-disconnected")
    identity = {k: getattr(args, k, "") for k in IDENTITY_FIELDS if k != "serial_port"}
    if args.port:
        identity["serial_port"] = args.port
        transport = br.SerialTransport(args.port)
        time.sleep(2.0)                                              # most boards reset when the port opens
    elif args.native:
        from eng import firmware_native
        transport = br.SimTransport(firmware_native.NativeFirmware())
    else:
        transport = br.SimTransport()
    try:
        rep = run_bench(transport, servo_power_disconnected=args.servo_power_disconnected, identity=identity,
                        ask=None if not args.port else (lambda q: input(q + " [yes/no] ").strip().lower().startswith("y")))
    finally:
        transport.close()
    for c in rep.checks:
        print(f"{c.status:7s}  {c.name}: expected {c.expected}; measured {c.measured}" + (f"  ({c.detail})" if c.detail else ""))
    n = rep.counts()
    print(f"\n{rep.target} [{rep.evidence_class}]: {n['PASS']} pass, {n['FAIL']} fail, {n['NOT RUN']} not run in {rep.duration_s:.1f} s"
          + ("" if rep.complete else " - INCOMPLETE"))
    if args.json:
        with open(args.json, "w", encoding="utf-8") as f:
            json.dump(rep.to_dict(), f, indent=2)
    if args.record:
        from eng.experiments import ExperimentStore
        print("recorded as", record(rep, ExperimentStore(args.record))["id"])
    return 0 if rep.passed else 1


if __name__ == "__main__":
    sys.exit(main())
