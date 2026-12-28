"""
arm_bridge.py - host side of the arm's serial protocol (version 2), a Python model of the firmware, and the
safety state machine both of them follow.

    frame:  0xA5 | LEN | CMD | payload (LEN bytes) | CRC8        CRC-8, poly 0x07, over LEN, CMD, payload

    host -> arm   0x01 SET_ANGLES    session u16, seq u32, 5 x u16 (0.1 degree): yaw, shoulder, elbow, wrist, gripper
                  0x02 HEARTBEAT     session u16, seq u32
                  0x03 ESTOP         (empty) always accepted, latches ESTOP
                  0x04 CLEAR_ESTOP   RETIRED: protocol 1's single-frame arm. Always refused (OBSOLETE_COMMAND)
                  0x05 GET_STATUS    (empty) read-only; does NOT feed the watchdog
                  0x06 HELLO         (empty) opens a new session (a new HELLO while ARMED latches COMM_FAULT)
                  0x07 ARM_REQUEST   session u16                -> CHALLENGE (single use, ARM_WINDOW_S)
                  0x08 ARM_CONFIRM   session u16, challenge u16 -> ARMED, holding the current pose
                  0x09 ACK_FAULT     session u16                -> DISARMED (refused while the e-stop loop is open)
                  0x0A DISARM        (empty) always accepted
    arm -> host   0x85 STATUS        state, flags, last_fault, rejected (saturating), 5 x u16 commanded angles
                  0x86 REFUSED       command, reason
                  0x87 HELLO         protocol version, session u16, reset cause, firmware build u16
                  0x88 CHALLENGE     session u16, challenge u16
                  0x89 ACK           command

Safety (docs/hardware/ARM_SAFETY.md has the full state machine and its transition table, generated from
TRANSITIONS below):
  * boot is DISARMED with the servos detached: the firmware commands no position until the first arm;
  * arming needs HELLO -> ARM_REQUEST -> ARM_CONFIRM with the fresh challenge: no single frame, stale, delayed
    or replayed, can arm. On the host, arming needs a named operator (ArmBridge.arm(operator=...)); the
    desktop and the CLI ask a person, and the assistant has no tool that can arm;
  * motion frames carry the session and a strictly increasing sequence number: old-session, duplicate and
    out-of-order frames are refused;
  * watchdog: no accepted motion frame for WATCHDOG_S while ARMED -> COMM_FAULT, latched; the session is
    destroyed. Reconnecting and valid frames do not clear it: HELLO + ACK_FAULT + the arm handshake do;
  * ESTOP (software or the hardware loop) and HW_FAULT latch the same way; ACK_FAULT leaves them for DISARMED;
  * out-of-range angles are refused by both the host and the firmware (never clamped); joint speed is limited;
  * the host enforces the same rules (ArmBridge): it refuses motion unless it holds a fresh status that says
    ARMED, latches its own fault on link loss or a refusal, and invalidates planned motion (epoch) on every
    fault, disarm or arm.
A held pose is still powered: ESTOP, DISARMED and the faults stop MOTION, they do not cut power. Only the
e-stop contact on the servo supply removes power (docs/hardware/ARM_BRINGUP.md). Angles are commanded, not
measured: the servos are open loop.

STATUS: FirmwareSim is a Python model of arduino/arm_controller/arm_controller.ino. tests/test_arm_firmware_native.py
compiles the sketch itself on the host (stubbed Arduino API) and checks both against TRANSITIONS and against
each other; CI compiles the sketch for the Uno and Nano. Nothing here has run on a board or moved a servo, and
SerialTransport has never opened a real port. Physical validation: docs/hardware/ARM_VALIDATION_REPORT.md.
"""
import collections
import math
import struct
import time
from typing import Callable, Deque, Dict, List, Optional, Sequence, Tuple

SOF = 0xA5
MAX_PAYLOAD = 16
PROTOCOL_VERSION = 2
FIRMWARE_BUILD = 200
CRC_POLY = 0x07
NUM_JOINTS = 5
JOINT_NAMES = ("yaw", "shoulder", "elbow", "wrist", "gripper")

CMD_SET_ANGLES, CMD_HEARTBEAT, CMD_ESTOP, CMD_CLEAR_ESTOP, CMD_GET_STATUS = 0x01, 0x02, 0x03, 0x04, 0x05
CMD_HELLO, CMD_ARM_REQUEST, CMD_ARM_CONFIRM, CMD_ACK_FAULT, CMD_DISARM = 0x06, 0x07, 0x08, 0x09, 0x0A
RSP_STATUS, RSP_REFUSED, RSP_HELLO, RSP_CHALLENGE, RSP_ACK = 0x85, 0x86, 0x87, 0x88, 0x89
CMD_NAMES = {CMD_SET_ANGLES: "SET_ANGLES", CMD_HEARTBEAT: "HEARTBEAT", CMD_ESTOP: "ESTOP", CMD_CLEAR_ESTOP: "CLEAR_ESTOP",
             CMD_GET_STATUS: "GET_STATUS", CMD_HELLO: "HELLO", CMD_ARM_REQUEST: "ARM_REQUEST", CMD_ARM_CONFIRM: "ARM_CONFIRM",
             CMD_ACK_FAULT: "ACK_FAULT", CMD_DISARM: "DISARM"}

STATE_ARMED, STATE_COMM_FAULT, STATE_ESTOP, STATE_DISARMED, STATE_HW_FAULT = 0, 1, 2, 3, 4
STATE_OK, STATE_LINK_LOST = STATE_ARMED, STATE_COMM_FAULT          # protocol-1 names, same values
STATE_NAMES = {STATE_ARMED: "armed", STATE_COMM_FAULT: "communication fault", STATE_ESTOP: "e-stop",
               STATE_DISARMED: "disarmed", STATE_HW_FAULT: "hardware fault"}

FAULT_NONE, FAULT_WATCHDOG, FAULT_SESSION_REPLACED, FAULT_SOFTWARE_ESTOP, FAULT_ESTOP_LOOP = 0, 1, 2, 3, 4
FAULT_BROWNOUT_RESET, FAULT_WATCHDOG_RESET, FAULT_LOOP_STALL, FAULT_INTERNAL = 5, 6, 7, 8
FAULT_NAMES = {FAULT_NONE: "none", FAULT_WATCHDOG: "watchdog: no motion frame for 0.5 s while armed",
               FAULT_SESSION_REPLACED: "a new session was opened while armed (host restarted or a second host)",
               FAULT_SOFTWARE_ESTOP: "software e-stop", FAULT_ESTOP_LOOP: "hardware e-stop loop opened",
               FAULT_BROWNOUT_RESET: "board reset by a brown-out", FAULT_WATCHDOG_RESET: "board reset by its watchdog",
               FAULT_LOOP_STALL: "control loop stalled", FAULT_INTERNAL: "impossible internal state"}

(R_NO_SESSION, R_WRONG_SESSION, R_STALE_SEQ, R_NOT_ARMED, R_ESTOP_ACTIVE, R_ESTOP_LOOP_OPEN, R_FAULT_LATCHED, R_NO_CHALLENGE,
 R_BAD_CHALLENGE, R_CHALLENGE_EXPIRED, R_OUT_OF_RANGE, R_BAD_LENGTH, R_RATE_LIMIT, R_UNKNOWN_COMMAND, R_OBSOLETE_COMMAND,
 R_NOT_FAULTED, R_ALREADY_ARMED) = range(1, 18)
REASON_TEXT = {
    R_NO_SESSION: "no session: send HELLO first (a communication fault destroys the session)",
    R_WRONG_SESSION: "the frame belongs to another session (stale or from another host)",
    R_STALE_SEQ: "duplicate, replayed or out-of-order frame (sequence number not newer)",
    R_NOT_ARMED: "the arm is not armed",
    R_ESTOP_ACTIVE: "the e-stop is latched: acknowledge it, then arm deliberately",
    R_ESTOP_LOOP_OPEN: "the hardware e-stop loop is open (button pressed or wire broken), or closed for less than 0.1 s",
    R_FAULT_LATCHED: "a fault is latched: acknowledge it, then arm deliberately",
    R_NO_CHALLENGE: "no arm challenge outstanding: request one first",
    R_BAD_CHALLENGE: "wrong challenge (it is now void): request a new one",
    R_CHALLENGE_EXPIRED: "the challenge expired (3 s): request a new one",
    R_OUT_OF_RANGE: "an angle is outside the joint limits; the whole command was refused",
    R_BAD_LENGTH: "malformed frame (wrong payload length)",
    R_RATE_LIMIT: "angle commands arrive faster than one per 10 ms",
    R_UNKNOWN_COMMAND: "unknown command",
    R_OBSOLETE_COMMAND: "protocol 1 command (single-frame arm) is retired",
    R_NOT_FAULTED: "nothing to acknowledge",
    R_ALREADY_ARMED: "already armed",
}
FLAG_MOVING, FLAG_ATTACHED, FLAG_LOOP_OPEN, FLAG_CHALLENGE, FLAG_SESSION = 0x01, 0x02, 0x04, 0x08, 0x10

WATCHDOG_S = 0.5
ARM_WINDOW_S = 3.0
MIN_CMD_INTERVAL_S = 0.010
ESTOP_CLEAR_STABLE_S = 0.100
LOOP_STALL_S = 0.100
MAX_SLEW_DPS = 90.0
LOOP_PERIOD_S = 0.005               # how often the models run loop(); the real board loops far faster
HOST_LINK_TIMEOUT_S = 0.5           # the host refuses motion without a controller status this recent
LIMITS_DEG: Tuple[Tuple[float, float], ...] = ((0, 180), (0, 180), (0, 180), (0, 180), (10, 100))   # yaw, shoulder, elbow, wrist, gripper
REST_DEG: Tuple[float, ...] = (90, 90, 90, 90, 40)       # commanded at the FIRST arm after boot: place the arm there first

RESET_POWER_ON, RESET_EXTERNAL, RESET_BROWNOUT, RESET_WATCHDOG = 0x01, 0x02, 0x04, 0x08   # AVR MCUSR bits


# ------------------------------------------------------------------------------ the state machine, as data
# (from state, event, to state, condition, who). The firmware model and the compiled sketch are both checked
# against every row (tests/test_arm_firmware_native.py); docs/hardware/ARM_SAFETY.md is generated from it.
ANY = "any"
TRANSITIONS: Tuple[Tuple[str, str, str, str, str], ...] = (
    ("boot", "power-up or reset", "disarmed", "servos detached; the reset cause is not a brown-out or watchdog reset", "-"),
    ("boot", "power-up or reset", "hardware fault", "the board reports a brown-out or watchdog reset (AVR, if the bootloader keeps the cause)", "-"),
    ("disarmed", "HELLO", "disarmed", "a new session; older frames are void", "host"),
    ("disarmed", "ARM_REQUEST", "disarmed", "valid session and e-stop loop closed: a single-use challenge is issued (arming)", "person via host"),
    ("disarmed", "ARM_CONFIRM with the fresh challenge", "armed", "within 3 s, e-stop loop closed; holds the current pose (first arm: rest pose)", "person via host"),
    ("disarmed", "ARM_CONFIRM with a wrong, old or expired challenge", "disarmed", "refused; the challenge is void", "-"),
    ("disarmed", "SET_ANGLES / HEARTBEAT", "disarmed", "refused (not armed)", "-"),
    ("armed", "SET_ANGLES within limits", "armed", "moving toward the target at the slew limit", "host"),
    ("armed", "SET_ANGLES out of range / too fast / stale / other session", "armed", "refused; the target is unchanged", "-"),
    ("armed", "no accepted motion frame for 0.5 s", "communication fault", "latched; pose held; session destroyed", "-"),
    ("armed", "HELLO", "communication fault", "latched (a restarted or second host)", "-"),
    ("armed", "DISARM", "disarmed", "pose held", "host or person"),
    (ANY, "ESTOP", "e-stop", "latched; pose held; always accepted", "host or person"),
    (ANY, "hardware e-stop loop opens", "e-stop", "latched; pose held", "person or wiring fault"),
    ("armed", "control loop stalled > 0.1 s", "hardware fault", "latched; pose held", "-"),
    ("communication fault", "any frame of the old session", "communication fault", "refused (no session)", "-"),
    ("communication fault", "HELLO", "communication fault", "a new session; still latched", "host"),
    ("communication fault", "ACK_FAULT in the new session", "disarmed", "re-arm required: the arm handshake is next", "person via host"),
    ("e-stop", "SET_ANGLES / HEARTBEAT / ARM_REQUEST", "e-stop", "refused", "-"),
    ("e-stop", "ACK_FAULT", "disarmed", "only with the hardware loop closed for 0.1 s; re-arm required", "person via host"),
    ("hardware fault", "ACK_FAULT", "disarmed", "after inspection; re-arm required", "person via host"),
    (ANY, "CLEAR_ESTOP (protocol 1)", "unchanged", "refused (retired)", "-"),
)
TABLE_BEGIN = "<!-- BEGIN TRANSITIONS (generated from arm_bridge.TRANSITIONS; do not edit by hand) -->"
TABLE_END = "<!-- END TRANSITIONS -->"


def transition_table_markdown() -> str:
    """The transition table for docs/hardware/ARM_SAFETY.md (a test keeps the document equal to this)."""
    rows = ["| # | From | Event | To | Condition | Who |", "|---|---|---|---|---|---|"]
    for i, (a, ev, b, cond, who) in enumerate(TRANSITIONS, 1):
        rows.append(f"| T{i:02d} | {a} | {ev} | **{b}** | {cond} | {who} |")
    return "\n".join([TABLE_BEGIN, *rows, TABLE_END])


REASONS_BEGIN = "<!-- BEGIN REASONS (generated from arm_bridge.REASON_TEXT; do not edit by hand) -->"
REASONS_END = "<!-- END REASONS -->"


def reason_table_markdown() -> str:
    """The refusal reasons the controller sends (RSP_REFUSED), as the operator sees them."""
    rows = ["| Code | Name | What the operator is told |", "|---|---|---|"]
    for code in sorted(REASON_TEXT):
        rows.append(f"| {code} | `{_REASON_NAMES.get(code, code)}` | {REASON_TEXT[code]} |")
    return "\n".join([REASONS_BEGIN, *rows, REASONS_END])


FW_STATE_KEYS = {STATE_ARMED: "armed", STATE_COMM_FAULT: "communication fault", STATE_ESTOP: "e-stop",
                 STATE_DISARMED: "disarmed", STATE_HW_FAULT: "hardware fault"}


def crc8(data: bytes) -> int:
    crc = 0
    for b in data:
        crc ^= b
        for _ in range(8):
            crc = ((crc << 1) ^ CRC_POLY) & 0xFF if crc & 0x80 else (crc << 1) & 0xFF
    return crc


def encode_frame(cmd: int, payload: bytes = b"") -> bytes:
    if len(payload) > MAX_PAYLOAD:
        raise ValueError("payload too long")
    body = bytes([len(payload), cmd]) + payload
    return bytes([SOF]) + body + bytes([crc8(body)])


def encode_angles(angles_deg: Sequence[float]) -> bytes:
    if len(angles_deg) != NUM_JOINTS:
        raise ValueError(f"expected {NUM_JOINTS} servo angles")
    out = bytearray()
    for v in angles_deg:
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
            raise ValueError("angles must be finite numbers")
        tenths = round(v * 10)
        if not 0 <= tenths <= 65535:
            raise ValueError("angle out of encodable range")
        out += tenths.to_bytes(2, "little")
    return bytes(out)


def decode_angles(payload: bytes) -> Tuple[float, ...]:
    return tuple(int.from_bytes(payload[i * 2:i * 2 + 2], "little") / 10.0 for i in range(len(payload) // 2))


def u16(v: int) -> bytes:
    return int(v & 0xFFFF).to_bytes(2, "little")


def motion_payload(session: int, seq: int, angles: Optional[Sequence[float]] = None) -> bytes:
    return u16(session) + int(seq & 0xFFFFFFFF).to_bytes(4, "little") + (encode_angles(angles) if angles is not None else b"")


def check_angles(servo_angles: Sequence[float], limits=LIMITS_DEG) -> Tuple[float, ...]:
    """The host's own validation: five finite numbers, each inside its joint's limits. Raises ValueError."""
    if isinstance(servo_angles, (str, bytes)) or len(servo_angles) != NUM_JOINTS:
        raise ValueError(f"expected {NUM_JOINTS} servo angles ({', '.join(JOINT_NAMES)})")
    out = []
    for name, v, (lo, hi) in zip(JOINT_NAMES, servo_angles, limits):
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
            raise ValueError(f"{name}: {v!r} is not a finite number")
        if not lo <= v <= hi:
            raise ValueError(f"{name} {v} deg is outside the allowed {lo}..{hi}")
        out.append(float(v))
    return tuple(out)


class FrameParser:
    """Byte-stream parser. Garbage, truncated frames and bad checksums are skipped and counted; it
    resynchronises on the next start byte instead of getting stuck."""

    def __init__(self):
        self.buf = bytearray()
        self.bad_crc = 0
        self.dropped_bytes = 0

    def feed(self, data: bytes) -> List[Tuple[int, bytes]]:
        self.buf += data
        frames: List[Tuple[int, bytes]] = []
        while True:
            i = self.buf.find(SOF)
            if i < 0:
                self.dropped_bytes += len(self.buf)
                self.buf.clear()
                break
            if i > 0:
                self.dropped_bytes += i
                del self.buf[:i]
            if len(self.buf) < 2:
                break
            ln = self.buf[1]
            if ln > MAX_PAYLOAD:
                self.dropped_bytes += 1
                del self.buf[:1]
                continue
            if len(self.buf) < ln + 4:
                break
            if crc8(bytes(self.buf[1:ln + 3])) == self.buf[ln + 3]:
                frames.append((self.buf[2], bytes(self.buf[3:ln + 3])))
                del self.buf[:ln + 4]
            else:
                self.bad_crc += 1
                del self.buf[:1]
        return frames


def _f32(x: float) -> float:
    return struct.unpack("<f", struct.pack("<f", x))[0]


class FirmwareSim:
    """Python model of arm_controller.ino: the same rules, constants and arithmetic (32-bit floats, a millisecond
    clock, loop() every LOOP_PERIOD_S). Kept line for line with the sketch so the differential test can compare
    them; where it cannot model the board (reset cause, AVR watchdog) the sketch's behaviour is stated."""

    def __init__(self, now: float = 0.0, limits=LIMITS_DEG, rest=REST_DEG, slew_dps: float = MAX_SLEW_DPS, watchdog_s: float = WATCHDOG_S,
                 estop_loop_closed: bool = True, reset_cause: int = RESET_POWER_ON, rng_seed: int = 0x9E3779B9):
        self.limits, self.slew, self.watchdog_ms = limits, _f32(slew_dps), int(round(watchdog_s * 1000))
        self.rest = tuple(_f32(v) for v in rest)
        self.parser = FrameParser()
        self.current = list(self.rest)
        self.target = list(self.rest)
        self.state = STATE_DISARMED
        self.last_fault = FAULT_NONE
        self.reset_cause = reset_cause
        self.attached = False
        self.servo_us: List[Optional[int]] = [None] * NUM_JOINTS        # None = no pulse on the pin
        self.session = 0
        self.last_seq = 0
        self.challenge = 0
        self.challenge_ms = 0
        self.last_angles_ms = 0
        self.angles_seen = False
        self.rejected = 0
        self.rejected_commands = 0
        self.refusals: List[Tuple[int, int]] = []
        self.rng = rng_seed & 0xFFFFFFFF or 0x9E3779B9
        self.estop_loop_closed = estop_loop_closed
        self.out = bytearray()
        ms = self._ms(now)
        self.ms = ms
        self.last_tick_ms = self.last_motion_ms = self.loop_last_open_ms = ms
        self.last_loop_ms = ms
        if reset_cause & RESET_BROWNOUT:
            self._latch(STATE_HW_FAULT, FAULT_BROWNOUT_RESET)
        elif reset_cause & RESET_WATCHDOG:
            self._latch(STATE_HW_FAULT, FAULT_WATCHDOG_RESET)

    # compatibility with protocol-1 callers
    @property
    def clamped_commands(self) -> int:
        return 0                                       # protocol 2 never clamps: out-of-range commands are refused

    @staticmethod
    def _ms(now: float) -> int:
        return int(round(now * 1000))

    def _rnd16(self) -> int:
        v = 0
        while v == 0:
            x = self.rng
            x ^= (x << 13) & 0xFFFFFFFF
            x ^= x >> 17
            x ^= (x << 5) & 0xFFFFFFFF
            self.rng = x
            v = (x >> 8) & 0xFFFF
        return v

    def _send(self, cmd: int, payload: bytes) -> None:
        self.out += encode_frame(cmd, payload)

    def _refuse(self, cmd: int, reason: int) -> None:
        self.rejected = min(255, self.rejected + 1)
        self.rejected_commands += 1
        self.refusals.append((cmd, reason))
        self._send(RSP_REFUSED, bytes([cmd & 0xFF, reason]))

    def _ack(self, cmd: int) -> None:
        self._send(RSP_ACK, bytes([cmd]))

    def _loop_open(self) -> bool:
        return not self.estop_loop_closed

    def _moving(self) -> bool:
        return any(abs(_f32(t - c)) > 0.05 for t, c in zip(self.target, self.current))

    def _hold(self) -> None:
        self.target = list(self.current)

    def _latch(self, state: int, fault: int) -> None:
        self.state, self.last_fault, self.challenge = state, fault, 0
        self._hold()
        if state == STATE_COMM_FAULT:
            self.session, self.last_seq = 0, 0

    def _not_armed_reason(self) -> int:
        if self.state == STATE_ESTOP:
            return R_ESTOP_ACTIVE
        if self.state in (STATE_COMM_FAULT, STATE_HW_FAULT):
            return R_FAULT_LATCHED
        return R_NOT_ARMED

    def _session_ok(self, cmd: int, payload: bytes, need: int) -> bool:
        if len(payload) != need:
            self._refuse(cmd, R_BAD_LENGTH)
            return False
        if self.session == 0:
            self._refuse(cmd, R_NO_SESSION)
            return False
        if int.from_bytes(payload[:2], "little") != self.session:
            self._refuse(cmd, R_WRONG_SESSION)
            return False
        return True

    def _status_payload(self) -> bytes:
        flags = ((FLAG_MOVING if self._moving() else 0) | (FLAG_ATTACHED if self.attached else 0) |
                 (FLAG_LOOP_OPEN if self._loop_open() else 0) | (FLAG_CHALLENGE if self.challenge else 0) |
                 (FLAG_SESSION if self.session else 0))
        return bytes([self.state, flags, self.last_fault, self.rejected]) + b"".join(
            int(c * 10.0 + 0.5).to_bytes(2, "little") for c in self.current)

    def _motion(self, cmd: int, payload: bytes, now: int) -> None:
        need = 6 + NUM_JOINTS * 2 if cmd == CMD_SET_ANGLES else 6
        if not self._session_ok(cmd, payload, need):
            return
        seq = int.from_bytes(payload[2:6], "little")
        if seq <= self.last_seq:
            self._refuse(cmd, R_STALE_SEQ)
            return
        self.last_seq = seq
        if self.state != STATE_ARMED:
            self._refuse(cmd, self._not_armed_reason())
            return
        if cmd == CMD_HEARTBEAT:
            self.last_motion_ms = now
            return
        if self.angles_seen and now - self.last_angles_ms < int(MIN_CMD_INTERVAL_S * 1000):
            self._refuse(cmd, R_RATE_LIMIT)
            return
        deg = [_f32(v) for v in decode_angles(payload[6:])]
        for d, (lo, hi) in zip(deg, self.limits):
            if d < lo or d > hi:
                self._refuse(cmd, R_OUT_OF_RANGE)
                return
        self.target = deg
        self.last_angles_ms = now
        self.angles_seen = True
        self.last_motion_ms = now

    def _frame(self, cmd: int, payload: bytes, now: int) -> None:
        if cmd in (CMD_SET_ANGLES, CMD_HEARTBEAT):
            self._motion(cmd, payload, now)
        elif cmd == CMD_ESTOP:
            if self.state != STATE_ESTOP:
                self._latch(STATE_ESTOP, FAULT_SOFTWARE_ESTOP)
            self._ack(cmd)
        elif cmd == CMD_DISARM:
            if self.state == STATE_ARMED:
                self.state = STATE_DISARMED
                self._hold()
            self.challenge = 0
            self._ack(cmd)
        elif cmd == CMD_GET_STATUS:
            self._send(RSP_STATUS, self._status_payload())
        elif cmd == CMD_HELLO:
            if self.state == STATE_ARMED:
                self._latch(STATE_COMM_FAULT, FAULT_SESSION_REPLACED)
            s = self._rnd16()
            while s == self.session:
                s = self._rnd16()
            self.session, self.last_seq, self.challenge = s, 0, 0
            self._send(RSP_HELLO, bytes([PROTOCOL_VERSION]) + u16(s) + bytes([self.reset_cause & 0xFF]) + u16(FIRMWARE_BUILD))
        elif cmd == CMD_ARM_REQUEST:
            if not self._session_ok(cmd, payload, 2):
                return
            if self.state == STATE_ARMED:
                return self._refuse(cmd, R_ALREADY_ARMED)
            if self.state != STATE_DISARMED:
                return self._refuse(cmd, self._not_armed_reason())
            if self._loop_open():
                return self._refuse(cmd, R_ESTOP_LOOP_OPEN)
            self.challenge, self.challenge_ms = self._rnd16(), now
            self._send(RSP_CHALLENGE, u16(self.session) + u16(self.challenge))
        elif cmd == CMD_ARM_CONFIRM:
            if not self._session_ok(cmd, payload, 4):
                return
            if self.state != STATE_DISARMED:
                return self._refuse(cmd, R_ALREADY_ARMED if self.state == STATE_ARMED else self._not_armed_reason())
            if self.challenge == 0:
                return self._refuse(cmd, R_NO_CHALLENGE)
            if now - self.challenge_ms > int(ARM_WINDOW_S * 1000):
                self.challenge = 0
                return self._refuse(cmd, R_CHALLENGE_EXPIRED)
            if int.from_bytes(payload[2:4], "little") != self.challenge:
                self.challenge = 0
                return self._refuse(cmd, R_BAD_CHALLENGE)
            if self._loop_open():
                self.challenge = 0
                return self._refuse(cmd, R_ESTOP_LOOP_OPEN)
            self.challenge = 0
            if not self.attached:
                self.current = list(self.rest)
                self.target = list(self.rest)
                self.servo_us = [self._us(v) for v in self.current]
                self.attached = True
            self._hold()
            self.state, self.last_fault = STATE_ARMED, FAULT_NONE
            self.last_motion_ms = now
            self.angles_seen = False
            self._ack(cmd)
        elif cmd == CMD_ACK_FAULT:
            if not self._session_ok(cmd, payload, 2):
                return
            if self.state not in (STATE_COMM_FAULT, STATE_ESTOP, STATE_HW_FAULT):
                return self._refuse(cmd, R_NOT_FAULTED)
            if self._loop_open() or now - self.loop_last_open_ms < int(ESTOP_CLEAR_STABLE_S * 1000):
                return self._refuse(cmd, R_ESTOP_LOOP_OPEN)
            self.state = STATE_DISARMED
            self._ack(cmd)
        elif cmd == CMD_CLEAR_ESTOP:
            self._refuse(cmd, R_OBSOLETE_COMMAND)
        else:
            self._refuse(cmd, R_UNKNOWN_COMMAND)

    @staticmethod
    def _us(deg: float) -> int:
        return 500 + int(deg * 2000.0 / 180.0 + 0.5)

    def _loop(self, now: int, data: bytes = b"") -> None:
        """One pass of the sketch's loop() at millisecond `now`."""
        for cmd, payload in self.parser.feed(data):
            self._frame(cmd, payload, now)
        if self._loop_open():
            self.loop_last_open_ms = now
            if self.state != STATE_ESTOP:
                self._latch(STATE_ESTOP, FAULT_ESTOP_LOOP)
        elif now - self.loop_last_open_ms > 60000:
            self.loop_last_open_ms = now - 60000
        if self.state > STATE_HW_FAULT:
            self._latch(STATE_HW_FAULT, FAULT_INTERNAL)
        if self.state == STATE_ARMED and now - self.last_motion_ms > self.watchdog_ms:
            self._latch(STATE_COMM_FAULT, FAULT_WATCHDOG)
        if now - self.last_tick_ms >= 10:
            if self.state == STATE_ARMED and now - self.last_tick_ms > int(LOOP_STALL_S * 1000):
                self._latch(STATE_HW_FAULT, FAULT_LOOP_STALL)
            step = _f32(_f32(self.slew * (now - self.last_tick_ms)) / 1000.0)
            self.last_tick_ms = now
            for i in range(NUM_JOINTS):
                delta = _f32(self.target[i] - self.current[i])
                delta = min(step, max(-step, delta))
                self.current[i] = _f32(self.current[i] + delta)
                if self.attached:
                    self.servo_us[i] = self._us(self.current[i])
        self.last_loop_ms = now

    def _catch_up(self, until_ms: int, inclusive: bool) -> None:
        period = int(LOOP_PERIOD_S * 1000)
        t = self.last_loop_ms + period
        while t < until_ms or (inclusive and t == until_ms):
            self._loop(t)
            t += period

    def feed(self, data: bytes, now: float) -> None:
        ms = max(self._ms(now), self.last_loop_ms)       # millis() never goes backwards
        self._catch_up(ms, inclusive=False)
        self._loop(ms, data)

    def tick(self, now: float) -> None:
        self._catch_up(self._ms(now), inclusive=True)

    def stall(self, seconds: float) -> None:
        """The control loop does not run for `seconds` (a blocking bug, a long interrupt): time passes unseen."""
        self.last_loop_ms += int(round(seconds * 1000))

    def set_estop_loop(self, closed: bool, now: float) -> None:
        """The hardware e-stop loop opens (button pressed / wire broken) or closes again; one loop() pass sees it."""
        self.tick(now)
        self.estop_loop_closed = bool(closed)
        self._loop(max(self._ms(now), self.last_loop_ms))

    def read(self) -> bytes:
        data, self.out = bytes(self.out), bytearray()
        return data


# ------------------------------------------------------------------------------ transports
class SimTransport:
    """In-process link to a firmware model on a virtual clock (no sleeping, fully deterministic). Works with
    FirmwareSim and with eng.firmware_native.NativeFirmware (the compiled sketch)."""

    def __init__(self, firmware=None):
        self.now = 0.0
        self.firmware = firmware or FirmwareSim(now=0.0)
        self.drop_next_writes = 0
        self.corrupt_next_writes = 0
        self.connected = True
        self.held: List[bytes] = []                    # frames delayed in a buffer (replayed later by tests)

    def write(self, data: bytes) -> None:
        if not self.connected:
            raise OSError("link down (cable unplugged)")
        if self.drop_next_writes:
            self.drop_next_writes -= 1
            return
        if self.corrupt_next_writes:
            self.corrupt_next_writes -= 1
            data = data[:-1] + bytes([data[-1] ^ 0xFF])
        self.firmware.feed(data, self.now)

    def read(self) -> bytes:
        if not self.connected:
            raise OSError("link down (cable unplugged)")
        return self.firmware.read()

    def advance(self, seconds: float, step: float = 0.01) -> None:
        end = self.now + seconds
        while self.now < end - 1e-12:
            self.now = min(end, self.now + step)
            self.firmware.tick(self.now)

    def stall(self, seconds: float) -> None:
        """Time passes but the firmware's loop does not run (a blocking bug): models a stalled controller."""
        self.firmware.stall(seconds)
        self.now += seconds

    def unplug(self) -> None:
        self.connected = False

    def replug(self) -> None:
        self.connected = True
        self.firmware.read()                           # whatever the board said while unplugged is lost

    def reset_output_buffer(self) -> None:
        pass

    def close(self) -> None:
        pass


class SerialTransport:
    """Real serial port via pyserial. NEVER RUN AGAINST HARDWARE BY THE AUTHOR: bring it up with the
    servo supply off, following docs/hardware/ARM_BRINGUP.md."""

    def __init__(self, port: str, baud: int = 115200):
        import serial  # imported lazily: only needed with real hardware
        self._ser = serial.Serial(port, baud, timeout=0, write_timeout=0.2)

    def write(self, data: bytes) -> None:
        self._ser.write(data)

    def read(self) -> bytes:
        return self._ser.read(256)

    def reset_output_buffer(self) -> None:
        """Drop bytes the OS has not sent yet (used before ESTOP/DISARM so no queued motion goes out first)."""
        try:
            self._ser.reset_output_buffer()
        except Exception:
            pass

    def close(self) -> None:
        self._ser.close()


def list_serial_ports() -> Tuple[Optional[List[Tuple[str, str]]], str]:
    """([(device, description)], "") or (None, why the list is unavailable). Never opens a port."""
    try:
        from serial.tools import list_ports
    except ImportError:
        return None, "pyserial is not installed (pip install pyserial)"
    try:
        return [(p.device, p.description or "") for p in list_ports.comports()], ""
    except Exception as e:                              # a broken driver must not crash the caller
        return None, f"cannot list serial ports: {e}"


# ------------------------------------------------------------------------------ host
class ArmSafetyError(RuntimeError):
    """The host refused (or the controller refused) a command that the safety state does not allow."""

    def __init__(self, message: str, reason: str = ""):
        super().__init__(message)
        self.reason = reason or message


class ArmBridge:
    """The host's side of the safety state machine.

    It never arms by itself: arming is request_arm() + confirm_arm(challenge, operator=...) (or arm(operator=...)),
    and the operator is the person who decided it. Motion (send_angles / heartbeat) is refused unless the host is
    connected, holds no fault of its own, believes it is armed AND holds a controller status no older than
    status_timeout_s that says ARMED. Any refusal of a motion frame, any status that is not ARMED while the host
    thinks it is armed, link silence and transport errors latch a host fault; only ack_fault(operator=...)
    clears it, and the arm handshake is still required afterwards. Every fault, disarm and arm increments
    `epoch`: motion planned under an older epoch is refused (send_angles(..., epoch=...)).
    """

    def __init__(self, transport, limits=LIMITS_DEG, status_timeout_s: float = HOST_LINK_TIMEOUT_S, clock: Optional[Callable[[], float]] = None,
                 sleep: Optional[Callable[[float], None]] = None):
        self.transport = transport
        self.limits = limits
        self.parser = FrameParser()
        self.status_timeout_s = status_timeout_s
        sim = hasattr(transport, "advance")
        self._now = clock or ((lambda: transport.now) if sim else time.monotonic)
        self._sleep = sleep or ((lambda s: transport.advance(s, step=0.005)) if sim else time.sleep)
        self.link = "disconnected"
        self.session = 0
        self.seq = 0
        self.hello: Optional[dict] = None
        self.fw: Optional[dict] = None
        self.fw_at: Optional[float] = None
        self.status_count = 0
        self.last_status: Optional[dict] = None
        self.armed = False
        self.host_fault: Optional[str] = None
        self.epoch = 0
        self.challenge: Optional[int] = None
        self.last_angles_at: Optional[float] = None
        self.last_motion_at: Optional[float] = None
        self.commanded: Optional[Tuple[float, ...]] = None
        self.refusals: Deque[dict] = collections.deque(maxlen=50)
        self.events: Deque[dict] = collections.deque(maxlen=200)
        self._acks: List[int] = []
        self._challenges: List[Tuple[int, int]] = []

    # -------------------------------------------------------------------------- bookkeeping
    def _log(self, event: str, detail: str = "", **extra) -> None:
        self.events.append({"t": round(self._now(), 3), "event": event, "detail": detail, **extra})

    def _fault(self, why: str) -> None:
        if self.host_fault is None:
            self._log("host fault", why)
        self.host_fault = self.host_fault or why
        if self.armed:
            self._log("disarmed by fault", why)
        self.armed = False
        self.challenge = None
        self.epoch += 1

    def _write(self, frame: bytes) -> None:
        try:
            self.transport.write(frame)
        except Exception as e:
            self.link = "disconnected"
            self._fault(f"serial link error: {e}")
            raise ArmSafetyError(f"link to the controller failed: {e}", "link") from e

    def _wait(self, pred: Callable[[], bool], timeout: float) -> bool:
        end = self._now() + timeout
        while True:
            self.poll()
            if pred():
                return True
            if self._now() >= end:
                return False
            self._sleep(0.005)

    def _expect(self, cmd: int, timeout: float = 0.5) -> None:
        """Wait for ACK or REFUSED of `cmd`; raise ArmSafetyError with the controller's reason when refused."""
        start = len(self.refusals)
        mark = len(self._acks)
        got = self._wait(lambda: cmd in self._acks[mark:] or any(r["cmd"] == cmd for r in list(self.refusals)[start:]), timeout)
        for r in list(self.refusals)[start:]:
            if r["cmd"] == cmd:
                raise ArmSafetyError(f"controller refused {CMD_NAMES.get(cmd, cmd)}: {r['text']}", r["reason_name"])
        if not got:
            raise ArmSafetyError(f"no answer from the controller to {CMD_NAMES.get(cmd, cmd)} within {timeout:.1f} s", "timeout")

    # -------------------------------------------------------------------------- receiving
    def poll(self) -> Optional[dict]:
        try:
            data = self.transport.read()
        except Exception as e:
            self.link = "disconnected"
            self._fault(f"serial link error: {e}")
            return self.last_status
        for cmd, p in self.parser.feed(data):
            if cmd == RSP_STATUS and len(p) == 4 + NUM_JOINTS * 2:
                st = {"state": p[0], "flags": p[1], "last_fault": p[2], "rejected": p[3], "angles_deg": decode_angles(p[4:])}
                self.fw, self.fw_at = st, self._now()
                self.status_count += 1
                self.last_status = st
                if self.armed and st["state"] != STATE_ARMED:
                    self._fault(f"controller left ARMED: {STATE_NAMES.get(st['state'], st['state'])} "
                                f"({FAULT_NAMES.get(st['last_fault'], st['last_fault'])})")
            elif cmd == RSP_REFUSED and len(p) == 2:
                r = {"t": round(self._now(), 3), "cmd": p[0], "cmd_name": CMD_NAMES.get(p[0], hex(p[0])), "reason": p[1],
                     "reason_name": _REASON_NAMES.get(p[1], str(p[1])), "text": REASON_TEXT.get(p[1], "unknown reason")}
                self.refusals.append(r)
                self._log("refused", f"{r['cmd_name']}: {r['text']}")
                if p[0] in (CMD_SET_ANGLES, CMD_HEARTBEAT) and self.armed:
                    self._fault(f"controller refused {r['cmd_name']}: {r['text']}")
            elif cmd == RSP_HELLO and len(p) == 6:
                self.hello = {"protocol": p[0], "session": int.from_bytes(p[1:3], "little"), "reset_cause": p[3],
                              "firmware_build": int.from_bytes(p[4:6], "little")}
            elif cmd == RSP_CHALLENGE and len(p) == 4:
                self._challenges.append((int.from_bytes(p[0:2], "little"), int.from_bytes(p[2:4], "little")))
            elif cmd == RSP_ACK and len(p) == 1:
                self._acks.append(p[0])
                del self._acks[:-20]
        return self.last_status

    def request_status(self, timeout: float = 0.3) -> Optional[dict]:
        before = self.status_count
        self._write(encode_frame(CMD_GET_STATUS))
        got = self._wait(lambda: self.status_count > before, timeout)
        return self.last_status if got else None

    def status_age(self) -> Optional[float]:
        return None if self.fw_at is None else self._now() - self.fw_at

    def check_link(self) -> bool:
        """Latch a host fault when armed and no controller status arrived for status_timeout_s. True = healthy."""
        age = self.status_age()
        if self.armed and (age is None or age > self.status_timeout_s):
            self._fault(f"no status from the controller for {self.status_timeout_s:.1f} s (link lost)")
            return False
        return self.host_fault is None

    # -------------------------------------------------------------------------- session and arming
    def connect(self, timeout: float = 1.0) -> dict:
        """HELLO: open a new session. Never arms; a controller that was ARMED under another session latches a
        communication fault. Raises ArmSafetyError when the controller does not answer or speaks another protocol."""
        self.hello = None
        self._write(encode_frame(CMD_HELLO))
        if not self._wait(lambda: self.hello is not None, timeout):
            self.link = "disconnected"
            raise ArmSafetyError("no answer to HELLO: wrong port, board not running, or old (protocol 1) firmware", "timeout")
        if self.hello["protocol"] != PROTOCOL_VERSION:
            self.link = "disconnected"
            raise ArmSafetyError(f"the controller speaks protocol {self.hello['protocol']}, this host {PROTOCOL_VERSION}: "
                                 "flash the matching firmware", "protocol")
        self.session, self.seq = self.hello["session"], 0
        self.link = "connected"
        if self.armed:
            self.armed = False
            self.epoch += 1
        self._log("connected", f"session {self.session:04x}, firmware build {self.hello['firmware_build']}")
        self.request_status()
        return dict(self.hello)

    def request_arm(self, timeout: float = 0.5) -> int:
        """Step 1 of the deliberate arm: ask the controller for a fresh, single-use challenge."""
        if self.link != "connected":
            raise ArmSafetyError("not connected", "disconnected")
        if self.host_fault:
            raise ArmSafetyError(f"acknowledge the fault first: {self.host_fault}", "host fault")
        mark = len(self._challenges)
        start = len(self.refusals)
        self._write(encode_frame(CMD_ARM_REQUEST, u16(self.session)))
        self._wait(lambda: len(self._challenges) > mark or any(r["cmd"] == CMD_ARM_REQUEST for r in list(self.refusals)[start:]), timeout)
        for r in list(self.refusals)[start:]:
            if r["cmd"] == CMD_ARM_REQUEST:
                raise ArmSafetyError(f"arming refused: {r['text']}", r["reason_name"])
        if len(self._challenges) <= mark:
            raise ArmSafetyError("no answer to ARM_REQUEST", "timeout")
        sess, ch = self._challenges[-1]
        if sess != self.session:
            raise ArmSafetyError("challenge for another session", "session")
        self.challenge = ch
        self._log("arming", "challenge issued")
        return ch

    def confirm_arm(self, challenge: int, *, operator: str, timeout: float = 0.5) -> None:
        """Step 2: echo the challenge. `operator` names the person who decided to arm (logged)."""
        if not isinstance(operator, str) or not operator.strip():
            raise ArmSafetyError("arming needs the name of the person who decided it", "operator")
        if self.link != "connected":
            raise ArmSafetyError("not connected", "disconnected")
        if self.host_fault:
            raise ArmSafetyError(f"acknowledge the fault first: {self.host_fault}", "host fault")
        self.challenge = None
        self._write(encode_frame(CMD_ARM_CONFIRM, u16(self.session) + u16(challenge)))
        self._expect(CMD_ARM_CONFIRM, timeout)
        self.armed = True
        self.epoch += 1
        self.last_angles_at = None
        self.last_motion_at = self._now()
        self._log("armed", f"by {operator.strip()}")
        self.request_status()

    def arm(self, *, operator: str) -> None:
        """The deliberate arm in one call (request + confirm). Only for code a person just told to arm."""
        if not isinstance(operator, str) or not operator.strip():
            raise ArmSafetyError("arming needs the name of the person who decided it", "operator")
        if self.link != "connected":
            self.connect()
        self.confirm_arm(self.request_arm(), operator=operator)

    def ack_fault(self, *, operator: str, timeout: float = 0.5) -> None:
        """Acknowledge a latched fault (host and controller). Leaves the arm DISARMED: arming is a separate step.
        After a communication fault the old session is gone, so this opens a new one first."""
        if not isinstance(operator, str) or not operator.strip():
            raise ArmSafetyError("acknowledging a fault needs the name of the person who checked the arm", "operator")
        self.armed = False
        st = self.request_status() if self.link == "connected" else None
        if st is None or self.hello is None or not st["flags"] & FLAG_SESSION:
            self.connect()                              # the controller destroyed the session (or there was none)
            st = self.fw
        if st and st["state"] in (STATE_COMM_FAULT, STATE_ESTOP, STATE_HW_FAULT):
            self._write(encode_frame(CMD_ACK_FAULT, u16(self.session)))
            self._expect(CMD_ACK_FAULT, timeout)
        if self.host_fault:
            self._log("fault acknowledged", f"{self.host_fault} (by {operator.strip()})")
        self.host_fault = None
        self.epoch += 1
        self.request_status()

    # -------------------------------------------------------------------------- stopping (never refused)
    def estop(self) -> None:
        """Software e-stop. Drops unsent output first, then sends ESTOP. Raises only if the link is down."""
        self.armed = False
        self.challenge = None
        self.epoch += 1
        try:
            if hasattr(self.transport, "reset_output_buffer"):
                self.transport.reset_output_buffer()
        except Exception:
            pass
        self._log("e-stop sent")
        self._write(encode_frame(CMD_ESTOP))

    def disarm(self) -> None:
        was = self.armed
        self.armed = False
        self.challenge = None
        self.epoch += 1
        try:
            if hasattr(self.transport, "reset_output_buffer"):
                self.transport.reset_output_buffer()
        except Exception:
            pass
        if was:
            self._log("disarmed")
        self._write(encode_frame(CMD_DISARM))

    def clear_estop(self) -> None:
        raise ArmSafetyError("CLEAR_ESTOP was the protocol-1 single-frame arm and is retired: use ack_fault(operator=...) "
                             "then arm(operator=...)", "obsolete")

    # -------------------------------------------------------------------------- motion (guarded)
    def _motion_allowed(self, epoch: Optional[int]) -> None:
        if self.link != "connected":
            raise ArmSafetyError("not connected", "disconnected")
        if self.host_fault:
            raise ArmSafetyError(f"fault latched: {self.host_fault}", "host fault")
        if not self.armed:
            raise ArmSafetyError("not armed: a person must arm deliberately", "not armed")
        if epoch is not None and epoch != self.epoch:
            raise ArmSafetyError("this motion was planned before a fault, disarm or re-arm: plan it again", "stale epoch")
        if self.last_motion_at is not None and self._now() - self.last_motion_at > WATCHDOG_S:
            self._fault(f"the host sent nothing for more than {WATCHDOG_S:.1f} s while armed: the controller's watchdog has latched")
            raise ArmSafetyError(f"fault latched: {self.host_fault}", "host fault")
        if not self.check_link():
            raise ArmSafetyError(f"fault latched: {self.host_fault}", "host fault")
        if not self.fw or self.fw["state"] != STATE_ARMED:
            self._fault("controller status is not ARMED")
            raise ArmSafetyError("the controller does not report ARMED", "not armed")

    def heartbeat(self, epoch: Optional[int] = None) -> None:
        self._motion_allowed(epoch)
        self.seq += 1
        self._write(encode_frame(CMD_HEARTBEAT, motion_payload(self.session, self.seq)))
        self.last_motion_at = self._now()

    def send_angles(self, servo_angles: Sequence[float], epoch: Optional[int] = None) -> None:
        """Refuses (ValueError) malformed or out-of-limit angles, and (ArmSafetyError) anything the safety state
        does not allow. Never clamps."""
        angles = check_angles(servo_angles, self.limits)
        self._motion_allowed(epoch)
        now = self._now()
        if self.last_angles_at is not None and now - self.last_angles_at < MIN_CMD_INTERVAL_S:
            raise ArmSafetyError("angle commands faster than one per 10 ms", "rate")
        self.seq += 1
        self._write(encode_frame(CMD_SET_ANGLES, motion_payload(self.session, self.seq, angles)))
        self.last_angles_at = now
        self.last_motion_at = now
        self.commanded = angles

    def move_joints(self, joints: Dict[str, float], epoch: Optional[int] = None) -> None:
        """Change named joints, keeping the others at their last commanded (or reported) angle."""
        unknown = [k for k in joints if k not in JOINT_NAMES]
        if unknown:
            raise ValueError(f"unknown joint(s) {unknown}; joints are {', '.join(JOINT_NAMES)}")
        base = list(self.commanded or (self.fw or {}).get("angles_deg") or REST_DEG)
        for k, v in joints.items():
            base[JOINT_NAMES.index(k)] = v
        self.send_angles(tuple(base), epoch=epoch)

    def keepalive(self, epoch: Optional[int] = None) -> Optional[dict]:
        """While armed: heartbeat + status request (call at >= 4 Hz). Returns the status, latches faults."""
        self.heartbeat(epoch)
        self._write(encode_frame(CMD_GET_STATUS))
        self.poll()
        self.check_link()
        return self.last_status

    # -------------------------------------------------------------------------- what a person should see
    def display_state(self) -> dict:
        return describe_state(self)


_REASON_NAMES = {v: k[2:].lower() for k, v in globals().items() if k.startswith("R_") and isinstance(v, int)}


def describe_state(host: Optional["ArmBridge"]) -> dict:
    """The operator-facing state, derived only from what the host actually knows. Never says the arm is safe:
    servo power is not measured by anything in this system."""
    power = "Servo power is not measured: treat the arm as energised unless the e-stop or supply switch is off."
    if host is None or host.link != "connected":
        why = host.host_fault if host is not None and host.host_fault else "No controller link."
        return {"key": "disconnected", "label": "Disconnected", "severity": "neutral",
                "explanation": f"{why} The arm's state is unknown. {power}", "can_arm": False, "can_ack": host is not None and bool(host.host_fault)}
    st = host.fw
    age = host.status_age()
    if st is None or age is None or age > host.status_timeout_s * 3:
        return {"key": "unknown", "label": "Connected · state unknown", "severity": "warn",
                "explanation": f"No recent status from the controller. {power}", "can_arm": False, "can_ack": bool(host.host_fault)}
    fault = FAULT_NAMES.get(st["last_fault"], str(st["last_fault"]))
    loop_open = bool(st["flags"] & FLAG_LOOP_OPEN)
    attached = bool(st["flags"] & FLAG_ATTACHED)
    s = st["state"]
    if s == STATE_ESTOP:
        return {"key": "estop", "label": "Emergency stop", "severity": "danger",
                "explanation": f"Latched ({fault}). " + ("The hardware e-stop loop is OPEN: release the button and check the wiring. " if loop_open else "") +
                               "Motion is refused. A software e-stop holds the pose with the servos still powered; only the e-stop contact on the "
                               f"servo supply cuts power. {power}", "can_arm": False, "can_ack": not loop_open}
    if s == STATE_COMM_FAULT:
        return {"key": "comm_fault", "label": "Watchdog fault", "severity": "danger",
                "explanation": f"Latched: {fault}. The pose is held. Reconnecting does not clear it: acknowledge after checking the arm, "
                               f"then arm deliberately. {power}", "can_arm": False, "can_ack": True}
    if s == STATE_HW_FAULT:
        return {"key": "hw_fault", "label": "Hardware fault", "severity": "danger",
                "explanation": f"Latched: {fault}. Inspect the supply and wiring before acknowledging. {power}", "can_arm": False, "can_ack": True}
    if host.host_fault:
        return {"key": "host_fault", "label": "Re-arm required", "severity": "warn",
                "explanation": f"The host latched a fault: {host.host_fault}. Acknowledge it, then arm deliberately. {power}",
                "can_arm": False, "can_ack": True}
    if s == STATE_DISARMED:
        if st["last_fault"] != FAULT_NONE:
            return {"key": "rearm_required", "label": "Re-arm required", "severity": "warn",
                    "explanation": f"The fault ({fault}) was acknowledged. Motion stays refused until a person arms deliberately. {power}",
                    "can_arm": not loop_open, "can_ack": False}
        if st["flags"] & FLAG_CHALLENGE:
            return {"key": "arming", "label": "Arming", "severity": "warn",
                    "explanation": f"A challenge is outstanding (valid 3 s). {power}", "can_arm": True, "can_ack": False}
        return {"key": "disarmed", "label": "Connected · Disarmed", "severity": "neutral",
                "explanation": ("Servos are held at the last commanded pose. " if attached else
                                "Servos are not driven (no pulses since boot); the first arm commands the rest pose. ") +
                               f"Motion is refused until a person arms. {power}", "can_arm": not loop_open, "can_ack": False}
    if s == STATE_ARMED:
        moving = bool(st["flags"] & FLAG_MOVING)
        return {"key": "moving" if moving else "armed", "label": "Moving" if moving else "Armed · Idle", "severity": "active",
                "explanation": ("Moving toward the commanded pose at the slew limit. " if moving else "Armed and holding; motion commands are accepted. ") +
                               f"Angles are commanded values, not measurements (open-loop servos). {power}", "can_arm": False, "can_ack": False}
    return {"key": "unknown", "label": "Unknown controller state", "severity": "warn", "explanation": f"State {s}. {power}",
            "can_arm": False, "can_ack": False}


def clamp_to_limits(angles: Sequence[float], limits=LIMITS_DEG) -> Tuple[Tuple[float, ...], int]:
    """Kept for callers that preview a pose; the firmware itself no longer clamps (it refuses)."""
    out, clamped = [], 0
    for v, (lo, hi) in zip(angles, limits):
        c = min(max(v, lo), hi)
        clamped += c != v
        out.append(c)
    return tuple(out), clamped
