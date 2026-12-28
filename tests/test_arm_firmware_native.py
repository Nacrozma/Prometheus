"""The arm firmware's C code, compiled for this computer (eng/firmware_native.py, stubbed Arduino API).

* every shared safety scenario (tests/arm_scenarios.py) runs against the compiled sketch;
* every row of arm_bridge.TRANSITIONS is exercised against both the compiled sketch and the Python model;
* a differential test drives both with the same random traffic and requires byte-identical replies;
* mutation tests compile deliberately broken copies of the sketch (the pre-P5 reconnect/resume bug, servos
  driven at boot) and require the scenarios and the bench harness to catch them.

Evidence class: firmware logic, host-compiled. Not the AVR build (CI compiles that), not the board, not the servos.
Skipped (with the reason) where no C++ compiler is installed, e.g. the Windows test job.
"""
import os
import random
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import arm_bridge as b  # noqa: E402
from arm_scenarios import OP, SafetyScenarios  # noqa: E402
from eng import firmware_native as fn  # noqa: E402
from eng import hil  # noqa: E402

NATIVE = fn.available()
WHY = "no C++ compiler (g++/clang++) on this machine: the compiled-firmware tests need one"


def _mutant(old: str, new: str) -> str:
    src = open(fn.SKETCH, encoding="utf-8").read()
    assert old in src, old
    path = os.path.join(tempfile.mkdtemp(prefix="armfw-mutant-"), "arm_controller.ino")
    with open(path, "w", encoding="utf-8") as f:
        f.write(src.replace(old, new, 1))
    return path


@unittest.skipUnless(NATIVE, WHY)
class NativeScenarios(SafetyScenarios, unittest.TestCase):
    """Every shared safety scenario against the compiled sketch."""

    def make_fw(self, **kw):
        return fn.NativeFirmware(**{k: v for k, v in kw.items() if k in ("now", "estop_loop_closed")})

    def force_state(self, fw, value):
        fw.force_state(value)


@unittest.skipUnless(NATIVE, WHY)
class NativeBoot(unittest.TestCase):
    def test_it_compiles_with_all_warnings_as_errors(self):
        self.assertTrue(os.path.exists(fn.build()))

    def test_boot_writes_no_pulse_and_sets_up_the_estop_input(self):
        fw = fn.NativeFirmware()
        fw.tick(3.0)
        for i in range(5):
            d = fw.servo_detail(i)
            self.assertFalse(d["attached"])
            self.assertEqual(d["writes"], 0)                       # no pulse width was ever written
        self.assertEqual(fw.pin_mode(2), 2)                        # INPUT_PULLUP on the e-stop pin

    def test_first_arm_sets_the_pulse_before_attaching(self):
        t = b.SimTransport(fn.NativeFirmware())
        h = b.ArmBridge(t)
        h.connect()
        h.arm(operator=OP)
        for i, rest in enumerate(b.REST_DEG):
            d = t.firmware.servo_detail(i)
            self.assertTrue(d["attached"])
            self.assertEqual(d["us_at_attach"], 500 + int(rest * 2000 / 180 + 0.5))   # no default 1500 us pulse first

    def test_the_bench_harness_passes_on_the_compiled_sketch(self):
        rep = hil.run_bench(b.SimTransport(fn.NativeFirmware()))
        self.assertTrue(rep.passed, [(c.name, c.measured) for c in rep.checks if not c.passed])
        self.assertEqual(rep.evidence_class, hil.EVIDENCE_NATIVE)
        self.assertTrue(rep.complete)


class _Conformance:
    """One recipe per row of arm_bridge.TRANSITIONS, in order. Adding a row without a recipe fails."""

    def make_fw(self, **kw):                                       # pragma: no cover
        raise NotImplementedError

    def setup_link(self, armed=False, **kw):
        t = b.SimTransport(self.make_fw(**kw))
        h = b.ArmBridge(t)
        t.advance(0.2)
        h.connect()
        if armed:
            h.arm(operator=OP)
        return t, h

    def put(self, state: str):
        t, h = self.setup_link(armed=state in ("armed", "communication fault", "hardware fault"))
        if state == "communication fault":
            t.advance(1.0)
        elif state == "e-stop":
            h.estop()
            t.advance(0.2)
        elif state == "hardware fault":
            t.stall(0.3)
            t.advance(0.02)
        self.assertEqual(b.FW_STATE_KEYS[t.firmware.state], state)
        h.host_fault = None
        return t, h

    def fw_key(self, t):
        return b.FW_STATE_KEYS[t.firmware.state]

    def recipes(self):
        def boot_ok():
            t = b.SimTransport(self.make_fw())
            return self.fw_key(t), t

        def boot_hw():
            if not isinstance(self.make_fw(), b.FirmwareSim):
                return "hardware fault", None                       # AVR-only: compiled out on the host (stated in the table)
            t = b.SimTransport(b.FirmwareSim(reset_cause=b.RESET_BROWNOUT))
            return self.fw_key(t), t

        def hello_disarmed():
            t, h = self.put("disarmed")
            old = h.session
            h.connect()
            self.assertNotEqual(old, h.session)
            return self.fw_key(t), t

        def arm_request():
            t, h = self.put("disarmed")
            h.request_arm()
            self.assertTrue(h.request_status()["flags"] & b.FLAG_CHALLENGE)
            return self.fw_key(t), t

        def arm_confirm():
            t, h = self.put("disarmed")
            h.arm(operator=OP)
            return self.fw_key(t), t

        def arm_confirm_bad():
            t, h = self.put("disarmed")
            ch = h.request_arm()
            t.write(b.encode_frame(b.CMD_ARM_CONFIRM, b.u16(h.session) + b.u16(ch ^ 1)))
            return self.fw_key(t), t

        def motion_disarmed():
            t, h = self.put("disarmed")
            t.write(b.encode_frame(b.CMD_SET_ANGLES, b.motion_payload(h.session, 1, (100, 90, 90, 90, 40))))
            t.write(b.encode_frame(b.CMD_HEARTBEAT, b.motion_payload(h.session, 2)))
            return self.fw_key(t), t

        def motion_armed():
            t, h = self.put("armed")
            h.send_angles((100, 90, 90, 90, 40))
            t.advance(0.05)
            self.assertGreater(t.firmware.current[0], 90.0)
            return self.fw_key(t), t

        def motion_bad():
            t, h = self.put("armed")
            t.write(b.encode_frame(b.CMD_SET_ANGLES, b.motion_payload(h.session, h.seq + 1, (90, 90, 90, 90, 150))))
            t.write(b.encode_frame(b.CMD_SET_ANGLES, b.motion_payload(h.session, h.seq + 1, (100, 90, 90, 90, 40))))
            t.write(b.encode_frame(b.CMD_SET_ANGLES, b.motion_payload(h.session ^ 1, h.seq + 5, (100, 90, 90, 90, 40))))
            self.assertAlmostEqual(t.firmware.target[0], 90.0, places=3)
            return self.fw_key(t), t

        def watchdog():
            t, h = self.put("armed")
            t.advance(0.6)
            self.assertEqual(t.firmware.session, 0)
            return self.fw_key(t), t

        def hello_armed():
            t, h = self.put("armed")
            b.ArmBridge(t).connect()
            return self.fw_key(t), t

        def disarm():
            t, h = self.put("armed")
            h.disarm()
            return self.fw_key(t), t

        def estop_any():
            for s in ("disarmed", "armed", "communication fault", "hardware fault"):
                t, h = self.put(s)
                h.estop()
                self.assertEqual(self.fw_key(t), "e-stop", s)
            return self.fw_key(t), t

        def loop_any():
            for s in ("disarmed", "armed", "communication fault"):
                t, h = self.put(s)
                t.firmware.set_estop_loop(False, t.now)
                self.assertEqual(self.fw_key(t), "e-stop", s)
            return self.fw_key(t), t

        def stall():
            return self.fw_key(self.put("hardware fault")[0]), None

        def old_frames():
            t, h = self.put("armed")
            sess = h.session
            t.advance(0.6)
            t.write(b.encode_frame(b.CMD_SET_ANGLES, b.motion_payload(sess, 999, (100, 90, 90, 90, 40))))
            return self.fw_key(t), t

        def hello_comm():
            t, h = self.put("communication fault")
            h.connect()
            return self.fw_key(t), t

        def ack_comm():
            t, h = self.put("communication fault")
            h.ack_fault(operator=OP)
            return self.fw_key(t), t

        def estop_refusals():
            t, h = self.put("e-stop")
            t.write(b.encode_frame(b.CMD_SET_ANGLES, b.motion_payload(h.session, 50, (100, 90, 90, 90, 40))))
            t.write(b.encode_frame(b.CMD_HEARTBEAT, b.motion_payload(h.session, 51)))
            t.write(b.encode_frame(b.CMD_ARM_REQUEST, b.u16(h.session)))
            return self.fw_key(t), t

        def ack_estop():
            t, h = self.put("e-stop")
            h.ack_fault(operator=OP)
            return self.fw_key(t), t

        def ack_hw():
            t, h = self.put("hardware fault")
            h.ack_fault(operator=OP)
            return self.fw_key(t), t

        def clear_estop():
            for s in ("disarmed", "e-stop", "communication fault"):
                t, h = self.put(s)
                t.write(b.encode_frame(b.CMD_CLEAR_ESTOP))
                self.assertEqual(self.fw_key(t), s)
            return "unchanged", t

        return [boot_ok, boot_hw, hello_disarmed, arm_request, arm_confirm, arm_confirm_bad, motion_disarmed, motion_armed,
                motion_bad, watchdog, hello_armed, disarm, estop_any, loop_any, stall, old_frames, hello_comm, ack_comm,
                estop_refusals, ack_estop, ack_hw, clear_estop]

    def test_every_transition_row_holds(self):
        rows = b.TRANSITIONS
        recipes = self.recipes()
        self.assertEqual(len(recipes), len(rows), "every row of TRANSITIONS needs a recipe here")
        for row, recipe in zip(rows, recipes):
            with self.subTest(row=row[:3]):
                got, _ = recipe()
                self.assertEqual(got, row[2], row)


class ModelConformance(_Conformance, unittest.TestCase):
    def make_fw(self, **kw):
        return b.FirmwareSim(**kw)


@unittest.skipUnless(NATIVE, WHY)
class NativeConformance(_Conformance, unittest.TestCase):
    def make_fw(self, **kw):
        return fn.NativeFirmware(**{k: v for k, v in kw.items() if k in ("now", "estop_loop_closed")})


@unittest.skipUnless(NATIVE, WHY)
class Differential(unittest.TestCase):
    """Same seed, same random traffic: the compiled sketch and the Python model must answer byte for byte."""

    def drive(self, seed: int):
        rng = random.Random(seed)
        sim, nat = b.FirmwareSim(reset_cause=0), fn.NativeFirmware()      # the host build has no AVR reset register: cause 0
        ts = [b.SimTransport(sim), b.SimTransport(nat)]
        session = [0, 0]
        seq = 0
        challenge = [0, 0]
        seen = set()
        for step in range(400):
            op = rng.random()
            cmds = []
            if op < 0.10:
                cmds = [b.encode_frame(b.CMD_HELLO)]
            elif op < 0.17:
                cmds = ["ARM_REQUEST"]
            elif op < 0.24:
                cmds = ["ARM_CONFIRM"]
            elif op < 0.29:
                cmds = ["ACK_FAULT"]
            elif op < 0.55:
                seq += rng.choice((1, 1, 1, 2, 0, -1))
                angles = tuple(rng.uniform(lo - 5, hi + 5) if rng.random() < 0.1 else rng.uniform(lo, hi) for lo, hi in b.LIMITS_DEG)
                cmds = [("SET", seq, tuple(max(0.0, a) for a in angles))]
            elif op < 0.70:
                seq += 1
                cmds = [("HB", seq)]
            elif op < 0.73:
                cmds = [b.encode_frame(b.CMD_ESTOP)]
            elif op < 0.75:
                cmds = [b.encode_frame(b.CMD_DISARM)]
            elif op < 0.80:
                cmds = [b.encode_frame(b.CMD_GET_STATUS)]
            elif op < 0.82:
                cmds = [bytes(rng.randrange(256) for _ in range(rng.randrange(1, 12)))]
            elif op < 0.84:
                closed = rng.random() < 0.6
                for t in ts:
                    t.firmware.set_estop_loop(closed, t.now)
            for k, t in enumerate(ts):
                for c in cmds:
                    if c == "ARM_REQUEST":
                        frame = b.encode_frame(b.CMD_ARM_REQUEST, b.u16(session[k]))
                    elif c == "ARM_CONFIRM":
                        frame = b.encode_frame(b.CMD_ARM_CONFIRM, b.u16(session[k]) + b.u16(challenge[k]))
                    elif c == "ACK_FAULT":
                        frame = b.encode_frame(b.CMD_ACK_FAULT, b.u16(session[k]))
                    elif isinstance(c, tuple) and c[0] == "SET":
                        frame = b.encode_frame(b.CMD_SET_ANGLES, b.motion_payload(session[k], max(0, c[1]), c[2]))
                    elif isinstance(c, tuple) and c[0] == "HB":
                        frame = b.encode_frame(b.CMD_HEARTBEAT, b.motion_payload(session[k], max(0, c[1])))
                    else:
                        frame = c
                    t.write(frame)
            dt = rng.choice((0.0, 0.005, 0.01, 0.05, 0.2, 0.7))
            outs = []
            for k, t in enumerate(ts):
                t.advance(dt, step=0.005) if dt else None
                out = t.read()
                outs.append(out)
                for cmd, p in b.FrameParser().feed(out):
                    if cmd == b.RSP_HELLO:
                        session[k] = int.from_bytes(p[1:3], "little")
                        seq = 0
                    elif cmd == b.RSP_CHALLENGE:
                        challenge[k] = int.from_bytes(p[2:4], "little")
            seen.add(sim.state)
            self.assertEqual(outs[0], outs[1], f"seed {seed}, step {step}: replies differ")
            self.assertEqual(sim.state, nat.state, f"seed {seed}, step {step}")
            self.assertEqual(sim.last_fault, nat.last_fault, f"seed {seed}, step {step}")
            self.assertEqual(sim.session, nat.session, f"seed {seed}, step {step}")
            self.assertEqual(sim.attached, nat.attached)
            for a, c in zip(sim.current, nat.current):
                self.assertAlmostEqual(a, c, places=4)
        return seen

    def test_random_traffic_gives_identical_replies(self):
        states = set()
        for seed in range(12):
            states |= self.drive(seed)
        for s in (b.STATE_ARMED, b.STATE_DISARMED, b.STATE_ESTOP, b.STATE_COMM_FAULT):
            self.assertIn(s, states)                                # the traffic really exercises the state machine


@unittest.skipUnless(NATIVE, WHY)
class Mutants(unittest.TestCase):
    """Broken copies of the sketch must be caught: proof that the tests can see these bugs at all."""

    RESUME_BUG = ("void handleFrame(uint8_t cmd, const uint8_t *payload, uint8_t len, unsigned long now) {\n",
                  "void handleFrame(uint8_t cmd, const uint8_t *payload, uint8_t len, unsigned long now) {\n"
                  "  if (state == STATE_COMM_FAULT) { state = STATE_ARMED; session = session ? session : 1; }   // pre-P5 behaviour\n")
    BOOT_BUG = ("  for (uint8_t i = 0; i < NUM_JOINTS; i++) current[i] = target[i] = REST_DEG[i];   // NOT attached: no pulse, no motion\n",
                "  for (uint8_t i = 0; i < NUM_JOINTS; i++) { current[i] = target[i] = REST_DEG[i]; servos[i].attach(PINS[i]); writeServo(i, current[i]); }\n"
                "  attached = true;\n")

    def fails(self, sketch: str, scenario: str) -> bool:
        class Probe(SafetyScenarios, unittest.TestCase):
            def make_fw(self, **kw):
                return fn.NativeFirmware(sketch=sketch, **{k: v for k, v in kw.items() if k in ("now", "estop_loop_closed")})

            def force_state(self, fw, value):
                fw.force_state(value)
        r = unittest.TestResult()
        Probe(scenario).run(r)
        return bool(r.failures or r.errors)

    def test_the_pre_p5_resume_bug_is_caught(self):
        m = _mutant(*self.RESUME_BUG)
        self.assertTrue(self.fails(m, "test_valid_frames_after_a_watchdog_fault_never_resume"))
        rep = hil.run_bench(b.SimTransport(fn.NativeFirmware(sketch=m)))
        self.assertFalse(rep.passed)
        failed = {c.name for c in rep.checks if c.passed is False}
        self.assertIn("valid, repeated and delayed frames after the fault do not resume", failed)

    def test_driving_servos_at_boot_is_caught(self):
        m = _mutant(*self.BOOT_BUG)
        self.assertTrue(self.fails(m, "test_boots_disarmed_with_no_servo_output"))
        rep = hil.run_bench(b.SimTransport(fn.NativeFirmware(sketch=m)))
        self.assertIn("no servo output at boot", {c.name for c in rep.checks if c.passed is False})

    def test_the_unmodified_sketch_passes_the_same_probes(self):
        self.assertFalse(self.fails(fn.SKETCH, "test_valid_frames_after_a_watchdog_fault_never_resume"))
        self.assertFalse(self.fails(fn.SKETCH, "test_boots_disarmed_with_no_servo_output"))


class NoCompiler(unittest.TestCase):
    def test_availability_is_reported_honestly(self):
        self.assertEqual(fn.available(), fn.compiler() is not None)
        self.assertIn("host-compiled", fn.EVIDENCE_CLASS)


if __name__ == "__main__":
    unittest.main()
