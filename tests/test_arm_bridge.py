"""Tests for arm_bridge.py: framing, the firmware model's safety rules (shared scenarios in tests/arm_scenarios.py), the host's
enforcement, and parity of every protocol constant with the Arduino sketch."""
import os
import random
import re
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import arm_bridge as b  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from arm_scenarios import OP, ForceStateMixin, SafetyScenarios  # noqa: E402

INO = os.path.join(ROOT, "arduino", "arm_controller", "arm_controller.ino")
REST = b.REST_DEG


def link(armed: bool = True):
    """A simulated firmware + host. The firmware boots DISARMED; most tests start from a deliberate arm."""
    t = b.SimTransport()
    host = b.ArmBridge(t)
    host.connect()
    if armed:
        host.arm(operator=OP)
    return t, host


class Framing(unittest.TestCase):
    def test_crc8_standard_check_value(self):
        self.assertEqual(b.crc8(b"123456789"), 0xF4)       # the published CRC-8 (poly 0x07) check value
        self.assertEqual(b.crc8(b""), 0)

    def test_roundtrip(self):
        angles = (12.3, 90.0, 179.9, 0.0, 55.5)
        frame = b.encode_frame(b.CMD_SET_ANGLES, b.encode_angles(angles))
        self.assertEqual(frame[0], b.SOF)
        got = b.FrameParser().feed(frame)
        self.assertEqual(got[0][0], b.CMD_SET_ANGLES)
        self.assertEqual(b.decode_angles(got[0][1]), angles)

    def test_byte_at_a_time_and_back_to_back_frames(self):
        stream = b.encode_frame(b.CMD_HEARTBEAT) + b.encode_frame(b.CMD_ESTOP) + b.encode_frame(b.CMD_GET_STATUS)
        p = b.FrameParser()
        got = []
        for byte in stream:
            got += p.feed(bytes([byte]))
        self.assertEqual([c for c, _ in got], [b.CMD_HEARTBEAT, b.CMD_ESTOP, b.CMD_GET_STATUS])

    def test_garbage_before_and_between_frames_is_skipped(self):
        good = b.encode_frame(b.CMD_HEARTBEAT)
        p = b.FrameParser()
        got = p.feed(b"\x00\x01\x02" + good + b"\xff\xfe" + good)
        self.assertEqual(len(got), 2)
        self.assertGreaterEqual(p.dropped_bytes, 5)

    def test_corrupt_checksum_is_rejected_and_the_next_frame_still_parses(self):
        bad = bytearray(b.encode_frame(b.CMD_SET_ANGLES, b.encode_angles((1, 2, 3, 4, 50))))
        bad[-1] ^= 0x55
        good = b.encode_frame(b.CMD_HEARTBEAT)
        p = b.FrameParser()
        got = p.feed(bytes(bad) + good)
        self.assertEqual([c for c, _ in got], [b.CMD_HEARTBEAT])
        self.assertEqual(p.bad_crc >= 1, True)

    def test_a_real_frame_inside_a_truncated_one_is_recovered(self):
        truncated = b.encode_frame(b.CMD_SET_ANGLES, b.encode_angles((1, 2, 3, 4, 50)))[:6]      # lost its tail
        good = b.encode_frame(b.CMD_ESTOP)
        got = b.FrameParser().feed(truncated + good + b.encode_frame(b.CMD_HEARTBEAT))
        self.assertIn(b.CMD_ESTOP, [c for c, _ in got])

    def test_oversized_length_byte_does_not_stall_the_parser(self):
        p = b.FrameParser()
        got = p.feed(bytes([b.SOF, 200]) + b.encode_frame(b.CMD_HEARTBEAT))
        self.assertEqual([c for c, _ in got], [b.CMD_HEARTBEAT])

    def test_fuzz_never_raises_and_recovers_valid_frames(self):
        rng = random.Random(99)
        good = b.encode_frame(b.CMD_HEARTBEAT)
        for _ in range(300):
            noise = bytes(x for x in (rng.randrange(256) for _ in range(rng.randrange(40))) if x != b.SOF)
            p = b.FrameParser()
            self.assertEqual([c for c, _ in p.feed(noise + good)], [b.CMD_HEARTBEAT])
            b.FrameParser().feed(bytes(rng.randrange(256) for _ in range(200)))      # pure noise: must not raise

    def test_encoding_validation(self):
        for bad in ((1, 2, 3), (1, 2, 3, 4, float("nan")), (1, 2, 3, 4, -1), (1, 2, 3, 4, 7000), (1, 2, 3, 4, True)):
            with self.assertRaises(ValueError):
                b.encode_angles(bad)
        with self.assertRaises(ValueError):
            b.encode_frame(1, bytes(17))


class ModelScenarios(ForceStateMixin, SafetyScenarios, unittest.TestCase):
    """Every shared safety scenario against the Python model of the firmware."""

    def make_fw(self, **kw):
        return b.FirmwareSim(**kw)


class ModelOnly(unittest.TestCase):
    """Behaviour the host-compiled sketch cannot show (AVR-only code is compiled out there)."""

    def test_a_brownout_or_watchdog_reset_boots_into_a_hardware_fault(self):
        for cause, fault in ((b.RESET_BROWNOUT, b.FAULT_BROWNOUT_RESET), (b.RESET_WATCHDOG, b.FAULT_WATCHDOG_RESET)):
            t = b.SimTransport(b.FirmwareSim(reset_cause=cause))
            h = b.ArmBridge(t)
            h.connect()
            self.assertEqual(h.hello["reset_cause"], cause)
            self.assertEqual(t.firmware.state, b.STATE_HW_FAULT)
            self.assertEqual(t.firmware.last_fault, fault)
            self.assertEqual(h.display_state()["key"], "hw_fault")
            with self.assertRaises(b.ArmSafetyError):
                h.arm(operator=OP)
            with self.assertRaises(b.ArmSafetyError):
                h.ack_fault(operator=OP)                           # the e-stop loop has not been seen closed for 0.1 s yet
            t.advance(0.2)
            h.ack_fault(operator=OP)
            self.assertEqual(t.firmware.state, b.STATE_DISARMED)

    def test_a_power_on_reset_boots_disarmed(self):
        t = b.SimTransport(b.FirmwareSim(reset_cause=b.RESET_POWER_ON | b.RESET_EXTERNAL))
        self.assertEqual(t.firmware.state, b.STATE_DISARMED)


class Host(unittest.TestCase):
    def test_a_fresh_host_is_never_armed(self):
        t, h = link()
        h2 = b.ArmBridge(t)                                       # the application restarted
        self.assertFalse(h2.armed)
        with self.assertRaises(b.ArmSafetyError):
            h2.send_angles(REST)
        with self.assertRaises(b.ArmSafetyError):
            h2.heartbeat()

    def test_host_validation(self):
        _, h = link()
        for bad in ((90, 90, 90, 90), (90, 90, 90, 90, float("nan")), (90, 90, 90, 90, float("inf")), (90, 90, 90, 90, True),
                    (90, 90, 90, 90, "40"), (90, 90, 90, 90, 150), (90, 90, 90, 90, 5), "90,90,90,90,40"):
            with self.assertRaises(ValueError, msg=repr(bad)):
                h.send_angles(bad)
        with self.assertRaises(ValueError):
            h.move_joints({"elbo": 80})                            # invalid joint identifier
        h.move_joints({"elbow": 80})
        self.assertEqual(h.commanded[2], 80.0)

    def test_host_rate_limit(self):
        t, h = link()
        h.send_angles((100, 90, 90, 90, 40))
        with self.assertRaises(b.ArmSafetyError) as e:
            h.send_angles((101, 90, 90, 90, 40))
        self.assertEqual(e.exception.reason, "rate")

    def test_the_host_latches_when_the_controller_goes_quiet(self):
        t, h = link()
        h.keepalive()
        t.advance(0.6)                                             # nothing sent, nothing received
        with self.assertRaises(b.ArmSafetyError):
            h.send_angles((100, 90, 90, 90, 40))
        self.assertIn("watchdog", h.host_fault)
        self.assertFalse(h.armed)

    def test_retired_clear_estop_raises(self):
        _, h = link()
        with self.assertRaises(b.ArmSafetyError):
            h.clear_estop()

    def test_protocol_mismatch_is_refused(self):
        class Old(b.FirmwareSim):
            def _frame(self, cmd, payload, now):
                if cmd == b.CMD_HELLO:
                    return self._send(b.RSP_HELLO, bytes([1]) + b.u16(7) + b"\x00" + b.u16(100))
                return super()._frame(cmd, payload, now)
        h = b.ArmBridge(b.SimTransport(Old()))
        with self.assertRaises(b.ArmSafetyError) as e:
            h.connect()
        self.assertEqual(e.exception.reason, "protocol")
        self.assertEqual(h.link, "disconnected")

    def test_no_answer_to_hello(self):
        class Silent:
            now = 0.0

            def advance(self, s, step=0.01):
                self.now += s

            def write(self, data):
                pass

            def read(self):
                return b""
        h = b.ArmBridge(Silent())
        with self.assertRaises(b.ArmSafetyError):
            h.connect(timeout=0.2)
        self.assertEqual(h.display_state()["key"], "disconnected")

    def test_events_record_every_safety_transition(self):
        t, h = link()
        t.advance(0.2)
        h.keepalive()
        h.estop()
        h.ack_fault(operator="Ada")
        h.arm(operator="Ada")
        names = [e["event"] for e in h.events]
        for ev in ("connected", "arming", "armed", "e-stop sent"):
            self.assertIn(ev, names)
        self.assertTrue(any(e["event"] == "armed" and "Ada" in e["detail"] for e in h.events))

    def test_listing_ports_never_opens_one(self):
        ports, why = b.list_serial_ports()
        self.assertTrue(ports is not None or "pyserial" in why or "cannot list" in why)

    def test_states_without_a_link_are_unknown_not_safe(self):
        d = b.describe_state(None)
        self.assertEqual(d["key"], "disconnected")
        self.assertIn("unknown", d["explanation"])
        self.assertFalse(d["can_arm"])


class SketchParity(unittest.TestCase):
    """The protocol constants, states, faults, reasons, limits and timings of the sketch equal the Python side."""

    @classmethod
    def setUpClass(cls):
        cls.src = open(INO, encoding="utf-8").read()

    def const(self, name):
        m = re.search(rf"\b{name}\s*=\s*(0x[0-9A-Fa-f]+|[0-9.]+)", self.src)
        self.assertIsNotNone(m, name)
        return float(int(m.group(1), 16)) if m.group(1).startswith("0x") else float(m.group(1))

    def array(self, name):
        m = re.search(rf"\b{name}\s*\[[^\]]*\]\s*=\s*\{{([^}}]*)\}}", self.src)
        self.assertIsNotNone(m, name)
        return [float(x) for x in m.group(1).split(",")]

    def test_protocol_constants_match(self):
        names = [n for n in dir(b) if re.fullmatch(r"(CMD|RSP)_[A-Z_]+", n) and n != "CMD_NAMES"] + ["SOF", "MAX_PAYLOAD", "CRC_POLY", "NUM_JOINTS",
                                                                                 "PROTOCOL_VERSION", "FIRMWARE_BUILD"]
        for name in names:
            self.assertEqual(self.const(name), float(getattr(b, name)), name)
        for py, c in (("WATCHDOG_S", "WATCHDOG_MS"), ("ARM_WINDOW_S", "ARM_WINDOW_MS"), ("MIN_CMD_INTERVAL_S", "MIN_CMD_INTERVAL_MS"),
                      ("ESTOP_CLEAR_STABLE_S", "ESTOP_CLEAR_STABLE_MS"), ("LOOP_STALL_S", "LOOP_STALL_MS")):
            self.assertAlmostEqual(self.const(c) / 1000, getattr(b, py), msg=c)
        self.assertEqual(self.const("MAX_SLEW_DPS"), b.MAX_SLEW_DPS)

    def test_states_faults_reasons_and_flags_match(self):
        for prefix in ("STATE_", "FAULT_", "R_", "FLAG_"):
            names = [n for n in dir(b) if n.startswith(prefix) and isinstance(getattr(b, n), int) and n not in ("STATE_OK", "STATE_LINK_LOST")
                     and not n.startswith("STATE_NAMES")]
            self.assertTrue(names, prefix)
            for n in names:
                self.assertEqual(self.const(n), float(getattr(b, n)), n)

    def test_limits_and_rest_pose_match(self):
        self.assertEqual(self.array("LIMIT_MIN"), [float(lo) for lo, _ in b.LIMITS_DEG])
        self.assertEqual(self.array("LIMIT_MAX"), [float(hi) for _, hi in b.LIMITS_DEG])
        self.assertEqual(self.array("REST_DEG"), [float(v) for v in b.REST_DEG])

    def test_sketch_states_its_status_honestly_and_has_balanced_braces(self):
        self.assertIn("NOT COMPILED OR RUN ON A BOARD", self.src)
        self.assertEqual(self.src.count("{"), self.src.count("}"))
        self.assertEqual(self.src.count("("), self.src.count(")"))

    def test_sketch_keeps_the_safety_rules(self):
        self.assertIn("State state = STATE_DISARMED", self.src)
        self.assertIn("#define USE_ESTOP_INPUT 1", self.src)               # fail-safe default
        self.assertIn("INPUT_PULLUP", self.src)
        self.assertIn("does not trust the host", self.src)
        self.assertNotIn("state = STATE_ARMED;\n  switch", self.src)
        setup = self.src[self.src.index("void setup()"):self.src.index("void loop()")]
        self.assertNotIn(".attach(", setup)                                 # no servo is driven at boot
        self.assertNotIn("writeServo", setup)
        handle = self.src[self.src.index("void handleFrame"):self.src.index("void shift")]
        self.assertEqual(handle.count("state = STATE_ARMED"), 1)            # exactly one way in: ARM_CONFIRM
        self.assertLess(handle.index("case CMD_ARM_CONFIRM"), handle.index("state = STATE_ARMED"))


class SafetyDocs(unittest.TestCase):
    """docs/hardware/ARM_SAFETY.md carries the transition and refusal tables generated from the code."""

    def test_tables_are_current(self):
        doc = open(os.path.join(ROOT, "docs", "hardware", "ARM_SAFETY.md"), encoding="utf-8").read()
        for block in (b.transition_table_markdown(), b.reason_table_markdown()):
            self.assertIn(block, doc, "regenerate the table in docs/hardware/ARM_SAFETY.md from arm_bridge")
        self.assertEqual(doc.count(b.TABLE_BEGIN), 1)

    def test_every_row_has_a_known_state(self):
        known = set(b.FW_STATE_KEYS.values()) | {"boot", b.ANY, "unchanged"}
        for row in b.TRANSITIONS:
            self.assertIn(row[0], known, row)
            self.assertIn(row[2], known, row)


if __name__ == "__main__":
    unittest.main()
