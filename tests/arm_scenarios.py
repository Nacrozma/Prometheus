"""Safety scenarios for the arm controller, shared by the Python model (tests/test_arm_bridge.py) and the compiled
sketch (tests/test_arm_firmware_native.py). Each subclass provides make_fw(); every scenario runs on both.

These are the P5 regression tests. The central one is test_valid_frames_after_a_watchdog_fault_never_resume:
before P5 the sketch set LINK_LOST -> OK on the next valid frame and resumed motion.
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import arm_bridge as b  # noqa: E402

REST = b.REST_DEG
OP = "test operator"


class SafetyScenarios:
    """Mixin: subclasses define make_fw(**kw) returning a firmware (FirmwareSim interface)."""

    def make_fw(self, **kw):                                   # pragma: no cover - overridden
        raise NotImplementedError

    # ------------------------------------------------------------------ helpers
    def link(self, armed: bool = True, **kw):
        t = b.SimTransport(self.make_fw(**kw))
        h = b.ArmBridge(t)
        h.connect()
        if armed:
            h.arm(operator=OP)
        return t, h

    def run_for(self, t, h, seconds: float, keepalive: bool = True):
        steps = int(round(seconds / 0.05))
        for _ in range(steps):
            t.advance(0.05)
            if keepalive:
                h.keepalive()

    def raw_motion(self, t, session, seq, angles=None):
        cmd = b.CMD_SET_ANGLES if angles is not None else b.CMD_HEARTBEAT
        t.write(b.encode_frame(cmd, b.motion_payload(session, seq, angles)))

    def last_refusal(self, h):
        h.poll()
        return h.refusals[-1] if h.refusals else None

    def watchdog_fault(self, t, h, target=(150, 90, 90, 90, 40)):
        """Armed and moving, then the host goes silent past the watchdog. Returns (session, seq, frozen yaw)."""
        h.send_angles(target)
        self.run_for(t, h, 0.2)
        t.advance(1.0)                                         # silence
        self.assertEqual(t.firmware.state, b.STATE_COMM_FAULT)
        return h.session, h.seq, t.firmware.current[0]

    # ------------------------------------------------------------------ boot and startup
    def test_boots_disarmed_with_no_servo_output(self):
        t = b.SimTransport(self.make_fw())
        t.advance(2.0)
        self.assertEqual(t.firmware.state, b.STATE_DISARMED)
        self.assertFalse(t.firmware.attached)
        self.assertEqual(t.firmware.servo_us, [None] * 5)          # no pulse on any servo pin
        self.assertEqual(t.firmware.read(), b"")                   # it says nothing unasked

    def test_traffic_before_arming_never_drives_a_servo(self):
        t, h = self.link(armed=False)
        for k in range(1, 40):
            self.raw_motion(t, h.session, k, (120, 90, 90, 90, 40))
            self.raw_motion(t, h.session, 1000 + k)
            t.write(b.encode_frame(b.CMD_CLEAR_ESTOP))
            t.advance(0.05)
        self.assertEqual(t.firmware.state, b.STATE_DISARMED)
        self.assertFalse(t.firmware.attached)
        self.assertEqual(t.firmware.servo_us, [None] * 5)
        self.assertEqual(tuple(t.firmware.current), tuple(float(v) for v in REST))

    def test_restart_does_not_restore_an_armed_state(self):
        t, h = self.link()
        h.send_angles((150, 90, 90, 90, 40))
        self.run_for(t, h, 0.2)
        t.firmware = self.make_fw(now=t.now)                       # brown-out: the board restarts, RAM cleared
        for _ in range(20):                                        # the host keeps streaming as if nothing happened
            try:
                h.keepalive()
                h.send_angles((150, 90, 90, 90, 40))
            except b.ArmSafetyError:
                pass
            t.advance(0.05)
        self.assertEqual(t.firmware.state, b.STATE_DISARMED)
        self.assertFalse(t.firmware.attached)
        self.assertIsNotNone(h.host_fault)                         # the host noticed: the controller left ARMED
        self.assertFalse(h.armed)

    def test_an_impossible_internal_state_latches_a_hardware_fault(self):
        t, h = self.link()
        self.force_state(t.firmware, 9)
        t.advance(0.02)
        self.assertEqual(t.firmware.state, b.STATE_HW_FAULT)
        self.assertEqual(t.firmware.last_fault, b.FAULT_INTERNAL)

    def test_a_stalled_control_loop_latches_a_hardware_fault(self):
        t, h = self.link()
        t.stall(0.3)
        t.advance(0.02)
        self.assertEqual(t.firmware.state, b.STATE_HW_FAULT)
        self.assertEqual(t.firmware.last_fault, b.FAULT_LOOP_STALL)

    # ------------------------------------------------------------------ arming
    def test_first_arm_commands_the_rest_pose_and_holds(self):
        t, h = self.link()
        self.assertEqual(t.firmware.state, b.STATE_ARMED)
        self.assertTrue(t.firmware.attached)
        self.assertEqual([round(v, 3) for v in t.firmware.target], [float(v) for v in REST])
        self.assertEqual(t.firmware.servo_us, [500 + int(v * 2000 / 180 + 0.5) for v in REST])

    def test_no_single_frame_can_arm(self):
        t, h = self.link(armed=False)
        for frame in (b.encode_frame(b.CMD_CLEAR_ESTOP), b.encode_frame(b.CMD_ARM_CONFIRM, b.u16(h.session) + b.u16(0x1234)),
                      b.encode_frame(b.CMD_ARM_REQUEST, b.u16(h.session))):
            t.write(frame)
            t.advance(0.05)
        self.assertEqual(t.firmware.state, b.STATE_DISARMED)

    def test_a_replayed_arm_handshake_from_an_old_session_cannot_arm(self):
        t, h = self.link(armed=False)
        old_req = b.encode_frame(b.CMD_ARM_REQUEST, b.u16(h.session))
        ch = h.request_arm()
        old_confirm = b.encode_frame(b.CMD_ARM_CONFIRM, b.u16(h.session) + b.u16(ch))
        h.connect()                                               # a new session: the recorded frames are now stale
        t.write(old_req)
        t.write(old_confirm)
        t.advance(0.05)
        self.assertEqual(t.firmware.state, b.STATE_DISARMED)
        self.assertEqual(self.last_refusal(h)["reason"], b.R_WRONG_SESSION)

    def test_wrong_and_expired_challenges_are_refused_and_single_use(self):
        t, h = self.link(armed=False)
        ch = h.request_arm()
        with self.assertRaises(b.ArmSafetyError) as e:
            h.confirm_arm(ch ^ 0xFFFF, operator=OP)
        self.assertEqual(e.exception.reason, "bad_challenge")
        with self.assertRaises(b.ArmSafetyError) as e:
            h.confirm_arm(ch, operator=OP)                         # the right one, but it was voided
        self.assertEqual(e.exception.reason, "no_challenge")
        ch = h.request_arm()
        t.advance(b.ARM_WINDOW_S + 0.1)
        with self.assertRaises(b.ArmSafetyError) as e:
            h.confirm_arm(ch, operator=OP)
        self.assertEqual(e.exception.reason, "challenge_expired")
        self.assertEqual(t.firmware.state, b.STATE_DISARMED)

    def test_arming_needs_a_named_person(self):
        t, h = self.link(armed=False)
        for who in ("", "   ", None):
            with self.assertRaises(b.ArmSafetyError):
                h.arm(operator=who)
        with self.assertRaises(TypeError):
            h.arm()                                                # no positional or default operator
        self.assertEqual(t.firmware.state, b.STATE_DISARMED)

    def test_arm_refused_while_the_estop_loop_is_open(self):
        t, h = self.link(armed=False, estop_loop_closed=False)
        t.advance(0.05)
        self.assertEqual(t.firmware.state, b.STATE_ESTOP)
        with self.assertRaises(b.ArmSafetyError):
            h.ack_fault(operator=OP)
        with self.assertRaises(b.ArmSafetyError):
            h.arm(operator=OP)
        self.assertEqual(t.firmware.state, b.STATE_ESTOP)

    # ------------------------------------------------------------------ communication loss (the P5 regression)
    def test_watchdog_stops_motion_and_latches(self):
        t, h = self.link()
        h.send_angles((180, 90, 90, 90, 40))
        self.run_for(t, h, 0.3)
        mid = t.firmware.current[0]
        t.advance(2.0)
        self.assertEqual(t.firmware.state, b.STATE_COMM_FAULT)
        self.assertEqual(t.firmware.last_fault, b.FAULT_WATCHDOG)
        frozen = t.firmware.current[0]
        self.assertLess(frozen, 180)
        self.assertLessEqual(frozen, mid + b.MAX_SLEW_DPS * (b.WATCHDOG_S + 0.06))
        self.assertEqual(t.firmware.target[0], frozen)             # the unfinished move is abandoned, not paused
        t.advance(5.0)
        self.assertEqual(t.firmware.current[0], frozen)
        self.assertEqual(t.firmware.state, b.STATE_COMM_FAULT)

    def test_status_polls_do_not_feed_the_watchdog(self):
        t, h = self.link()
        for _ in range(30):
            t.write(b.encode_frame(b.CMD_GET_STATUS))
            t.advance(0.05)
        self.assertEqual(t.firmware.state, b.STATE_COMM_FAULT)

    def test_valid_frames_after_a_watchdog_fault_never_resume(self):
        """THE regression test for the reconnect/resume vulnerability."""
        t, h = self.link()
        sess, seq, frozen = self.watchdog_fault(t, h)
        for k in range(1, 30):                                     # valid, repeated, fresh-looking frames of the old session
            self.raw_motion(t, sess, seq + k, (10, 90, 90, 90, 40))
            self.raw_motion(t, sess, seq + 100 + k)
            t.advance(0.02)
        self.assertEqual(t.firmware.state, b.STATE_COMM_FAULT)
        self.assertEqual(t.firmware.current[0], frozen)
        self.assertEqual(self.last_refusal(h)["reason"], b.R_NO_SESSION)

    def test_reconnecting_does_not_clear_the_fault_or_resume(self):
        t, h = self.link()
        sess, seq, frozen = self.watchdog_fault(t, h)
        h.host_fault = None                                        # even a host that forgot its own fault
        h.connect()
        self.assertEqual(t.firmware.state, b.STATE_COMM_FAULT)
        with self.assertRaises(b.ArmSafetyError):
            h.send_angles((10, 90, 90, 90, 40))                    # the host refuses: not armed
        for k in range(1, 20):                                     # new session, valid frames: still refused
            self.raw_motion(t, h.session, k, (10, 90, 90, 90, 40))
            t.advance(0.02)
        self.assertEqual(t.firmware.state, b.STATE_COMM_FAULT)
        self.assertEqual(self.last_refusal(h)["reason"], b.R_FAULT_LATCHED)
        self.assertEqual(t.firmware.current[0], frozen)

    def test_delayed_and_out_of_order_frames_are_refused(self):
        t, h = self.link()
        h.send_angles((100, 90, 90, 90, 40))
        delayed = b.encode_frame(b.CMD_SET_ANGLES, b.motion_payload(h.session, h.seq, (170, 90, 90, 90, 40)))
        self.run_for(t, h, 0.2)
        t.write(delayed)                                          # an old sequence number arrives late
        t.advance(0.02)
        self.assertEqual(self.last_refusal(h)["reason"], b.R_STALE_SEQ)
        self.assertNotEqual(t.firmware.target[0], 170.0)
        h.host_fault = None
        h.armed = True
        dup = b.encode_frame(b.CMD_SET_ANGLES, b.motion_payload(h.session, h.seq + 1, (100, 90, 90, 90, 40)))
        h.seq += 1
        t.write(dup)
        t.advance(0.02)
        t.write(dup)                                              # the same frame twice
        self.assertEqual(self.last_refusal(h)["reason"], b.R_STALE_SEQ)

    def test_frames_from_a_stale_session_are_refused(self):
        t, h = self.link(armed=False)
        old = h.session
        h.connect()
        self.assertNotEqual(old, h.session)
        h.arm(operator=OP)
        self.raw_motion(t, old, 10_000, (10, 90, 90, 90, 40))
        t.advance(0.02)
        self.assertEqual(self.last_refusal(h)["reason"], b.R_WRONG_SESSION)
        self.assertNotEqual(t.firmware.target[0], 10.0)

    def test_a_new_session_while_armed_latches(self):
        t, h = self.link()
        other = b.ArmBridge(t)                                    # a restarted application or a second program
        other.connect()
        self.assertEqual(t.firmware.state, b.STATE_COMM_FAULT)
        self.assertEqual(t.firmware.last_fault, b.FAULT_SESSION_REPLACED)
        self.assertFalse(other.armed)
        with self.assertRaises(b.ArmSafetyError):
            other.send_angles(REST)

    # ------------------------------------------------------------------ re-arm
    def test_recovery_needs_ack_then_a_deliberate_arm_and_resumes_nothing(self):
        t, h = self.link()
        sess, seq, frozen = self.watchdog_fault(t, h)
        with self.assertRaises(b.ArmSafetyError):
            h.request_arm()                                        # the host has latched its own fault
        h.connect()
        h.host_fault = None
        with self.assertRaises(b.ArmSafetyError) as e:
            h.request_arm()                                        # the controller refuses while latched
        self.assertEqual(e.exception.reason, "fault_latched")
        h.ack_fault(operator=OP)
        self.assertEqual(t.firmware.state, b.STATE_DISARMED)
        self.assertEqual(t.firmware.last_fault, b.FAULT_WATCHDOG)  # kept so the UI can say "re-arm required"
        self.assertEqual(h.display_state()["key"], "rearm_required")
        t.advance(1.0)
        self.assertEqual(t.firmware.current[0], frozen)
        h.arm(operator=OP)
        self.run_for(t, h, 1.0)
        self.assertEqual(t.firmware.state, b.STATE_ARMED)
        self.assertAlmostEqual(t.firmware.current[0], frozen, places=3)   # the pre-fault target (150) is gone
        self.assertEqual(h.display_state()["key"], "armed")

    def test_motion_planned_before_a_fault_is_invalid_afterwards(self):
        t, h = self.link()
        epoch = h.epoch
        h.send_angles((100, 90, 90, 90, 40), epoch=epoch)
        self.run_for(t, h, 0.1)
        h.estop()
        h.ack_fault(operator=OP)
        h.arm(operator=OP)
        self.run_for(t, h, 0.1)
        with self.assertRaises(b.ArmSafetyError) as e:
            h.send_angles((120, 90, 90, 90, 40), epoch=epoch)      # the old plan's next step
        self.assertEqual(e.exception.reason, "stale epoch")
        h.send_angles((120, 90, 90, 90, 40), epoch=h.epoch)        # a fresh plan is fine

    # ------------------------------------------------------------------ e-stop
    def test_estop_latches_and_nothing_but_ack_plus_arm_clears_it(self):
        t, h = self.link()
        h.send_angles((180, 90, 90, 90, 40))
        self.run_for(t, h, 0.2)
        h.estop()
        held = t.firmware.current[0]
        for k in range(1, 10):
            self.raw_motion(t, h.session, h.seq + k, (0, 90, 90, 90, 40))
            t.advance(0.05)
        h.seq += 10
        h.connect()                                               # reconnecting does not clear it either
        t.write(b.encode_frame(b.CMD_CLEAR_ESTOP))                # nor the retired protocol-1 arm
        t.advance(0.5)
        self.assertEqual(t.firmware.state, b.STATE_ESTOP)
        self.assertEqual(t.firmware.current[0], held)
        with self.assertRaises(b.ArmSafetyError):
            h.arm(operator=OP)
        h.ack_fault(operator=OP)
        t.advance(0.5)
        self.assertEqual(t.firmware.state, b.STATE_DISARMED)       # cleared, but not moving and not armed
        self.assertEqual(t.firmware.current[0], held)
        h.arm(operator=OP)
        self.assertEqual(t.firmware.target[0], held)

    def test_hardware_estop_loop_latches_and_needs_release_then_ack(self):
        t, h = self.link()
        h.send_angles((170, 90, 90, 90, 40))
        self.run_for(t, h, 0.2)
        t.firmware.set_estop_loop(False, t.now)
        self.assertEqual(t.firmware.state, b.STATE_ESTOP)
        self.assertEqual(t.firmware.last_fault, b.FAULT_ESTOP_LOOP)
        h.poll()
        with self.assertRaises(b.ArmSafetyError):
            h.ack_fault(operator=OP)                               # refused while open
        t.firmware.set_estop_loop(True, t.now)
        t.advance(0.01)
        with self.assertRaises(b.ArmSafetyError):
            h.ack_fault(operator=OP)                               # refused until closed for 0.1 s
        t.advance(0.2)
        h.ack_fault(operator=OP)
        self.assertEqual(t.firmware.state, b.STATE_DISARMED)

    def test_estop_is_accepted_without_a_session(self):
        t = b.SimTransport(self.make_fw())
        t.write(b.encode_frame(b.CMD_ESTOP))
        self.assertEqual(t.firmware.state, b.STATE_ESTOP)

    # ------------------------------------------------------------------ command validation
    def test_out_of_range_angles_are_refused_not_clamped(self):
        t, h = self.link()
        with self.assertRaises(ValueError):
            h.send_angles((90, 90, 90, 90, 150))                    # the host refuses first
        self.raw_motion(t, h.session, h.seq + 1, (90, 90, 90, 90, 150))
        h.seq += 1
        t.advance(0.02)
        self.assertEqual(self.last_refusal(h)["reason"], b.R_OUT_OF_RANGE)
        self.assertAlmostEqual(t.firmware.target[4], float(REST[4]), places=3)

    def test_malformed_frames_are_refused(self):
        t, h = self.link()
        before = t.firmware.rejected_commands
        t.write(b.encode_frame(b.CMD_SET_ANGLES, b"\x01\x02\x03"))            # missing fields
        t.write(b.encode_frame(b.CMD_HEARTBEAT, b.u16(h.session)))            # no sequence number
        t.write(b.encode_frame(b.CMD_ARM_REQUEST, b""))                       # no session
        t.write(b.encode_frame(0x42, b""))                                    # unknown command
        t.advance(0.02)
        self.assertEqual(t.firmware.rejected_commands, before + 4)
        reasons = [r["reason"] for r in list(h.refusals)[-4:]] if h.poll() is not None else []
        self.assertEqual(reasons, [b.R_BAD_LENGTH, b.R_BAD_LENGTH, b.R_BAD_LENGTH, b.R_UNKNOWN_COMMAND])

    def test_bad_checksums_and_garbage_never_move_it(self):
        t, h = self.link()
        good = b.encode_frame(b.CMD_SET_ANGLES, b.motion_payload(h.session, h.seq + 1, (170, 90, 90, 90, 40)))
        t.write(good[:-1] + bytes([good[-1] ^ 0xFF]))
        t.write(bytes(range(256)))
        t.advance(0.05)
        self.assertAlmostEqual(t.firmware.target[0], 90.0, places=3)

    def test_excessive_command_rate_is_refused(self):
        t, h = self.link()
        self.raw_motion(t, h.session, h.seq + 1, (100, 90, 90, 90, 40))
        self.raw_motion(t, h.session, h.seq + 2, (110, 90, 90, 90, 40))        # same millisecond
        h.seq += 2
        self.assertEqual(self.last_refusal(h)["reason"], b.R_RATE_LIMIT)
        self.assertAlmostEqual(t.firmware.target[0], 100.0, places=3)

    def test_invalid_transitions_are_refused(self):
        t, h = self.link()
        t.write(b.encode_frame(b.CMD_ACK_FAULT, b.u16(h.session)))
        self.assertEqual(self.last_refusal(h)["reason"], b.R_NOT_FAULTED)
        t.write(b.encode_frame(b.CMD_ARM_REQUEST, b.u16(h.session)))
        self.assertEqual(self.last_refusal(h)["reason"], b.R_ALREADY_ARMED)
        self.assertEqual(t.firmware.state, b.STATE_ARMED)

    def test_no_joint_ever_exceeds_the_slew_limit(self):
        t, h = self.link()
        h.send_angles((0, 180, 0, 180, 100))
        prev = list(t.firmware.current)
        for _ in range(60):
            t.advance(0.01)
            if _ % 5 == 0:
                h.keepalive()
            for a, c in zip(prev, t.firmware.current):
                self.assertLessEqual(abs(c - a), b.MAX_SLEW_DPS * 0.01 + 1e-4)
            prev = list(t.firmware.current)

    # ------------------------------------------------------------------ host side
    def test_serial_disconnect_and_reconnect(self):
        t, h = self.link()
        h.send_angles((150, 90, 90, 90, 40))
        self.run_for(t, h, 0.1)
        t.unplug()
        with self.assertRaises(b.ArmSafetyError):
            h.keepalive()
        self.assertEqual(h.display_state()["key"], "disconnected")
        t.advance(1.0)                                            # the controller's watchdog fires meanwhile
        t.replug()
        h2 = b.ArmBridge(t)                                       # the application reconnects
        h2.connect()
        self.assertEqual(h2.display_state()["key"], "comm_fault")
        self.assertFalse(h2.armed)
        with self.assertRaises(b.ArmSafetyError):
            h2.send_angles(REST)

    def test_display_state_follows_the_controller(self):
        t, h = self.link(armed=False)
        self.assertEqual(h.display_state()["key"], "disarmed")
        h.arm(operator=OP)
        self.assertEqual(h.display_state()["key"], "armed")
        h.send_angles((150, 90, 90, 90, 40))
        h.keepalive()
        self.assertEqual(h.display_state()["key"], "moving")
        h.estop()
        h.request_status()
        d = h.display_state()
        self.assertEqual(d["key"], "estop")
        self.assertIn("servos still powered", d["explanation"])
        for key in ("label", "severity", "explanation", "can_arm", "can_ack"):
            self.assertIn(key, d)
        self.assertTrue(all("not measured" in s["explanation"] for s in (d, h.display_state())))


class ForceStateMixin:
    def force_state(self, fw, value):
        fw.state = value
