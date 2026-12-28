"""Every route that can command the arm respects the safety state machine (P5 section 6).

Routes audited: arm_demo.py (CLI and its run()), eng.arm_benchmark.execute (tests/test_eng_arm_dynamics.py),
eng.hil (tests/test_eng_mechatronics.py, tests/test_arm_firmware_native.py), the desktop Robot arm page
(tests/test_arm_controller_panel.py) and the assistant's tools (below). The assistant has no tool that can open a
serial port, arm, acknowledge a fault or move the arm; shell commands are approval-gated (execute_shell is in
DANGEROUS_TOOLS) and even an approved, piped "ARM" is refused because arming needs an interactive terminal.
"""
import io
import os
import subprocess
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import arm_bridge as br  # noqa: E402
import arm_demo  # noqa: E402


class Cli(unittest.TestCase):
    def test_synthetic_run_on_the_model(self):
        t = br.SimTransport()
        s = arm_demo.run(arm_demo.synthetic_session(120), t, operator="simulation")
        self.assertGreater(s["commands_sent"], 10)
        self.assertEqual(s["stopped_by"], "")
        self.assertEqual(t.firmware.state, br.STATE_ESTOP)               # e-stopped on the way out
        self.assertEqual(sum(e["event"] == "armed" for e in s["events"]), 1)

    def test_without_an_operator_nothing_moves(self):
        t = br.SimTransport()
        s = arm_demo.run(arm_demo.synthetic_session(60), t, operator="")
        self.assertIn("person", s["stopped_by"])
        self.assertEqual(s["commands_sent"], 0)
        self.assertFalse(t.firmware.attached)

    def test_a_fault_mid_run_ends_it_and_it_never_re_arms(self):
        t = br.SimTransport()

        def frames():
            for i, f in enumerate(arm_demo.synthetic_session(200)):
                if i == 60:
                    t.firmware.set_estop_loop(False, t.now)            # someone hits the e-stop
                if i == 70:
                    t.firmware.set_estop_loop(True, t.now)             # and releases it
                yield f
        s = arm_demo.run(frames(), t, operator="simulation")
        self.assertTrue(s["stopped_by"])
        self.assertEqual(sum(e["event"] == "armed" for e in s["events"]), 1)
        t.advance(2.0)
        self.assertNotEqual(t.firmware.state, br.STATE_ARMED)

    def test_dry_run_records_frames_and_runs_the_real_protocol(self):
        t = arm_demo.DryRunTransport()
        s = arm_demo.run(arm_demo.synthetic_session(60), t, operator="dry run")
        cmds = [f[2] for f in t.frames]
        self.assertEqual(cmds[0], br.CMD_HELLO)
        self.assertIn(br.CMD_ARM_REQUEST, cmds)
        self.assertIn(br.CMD_ARM_CONFIRM, cmds)
        self.assertEqual(cmds[-1], br.CMD_ESTOP)
        self.assertEqual(s["stopped_by"], "")

    def test_arming_a_real_arm_needs_an_interactive_terminal(self):
        with self.assertRaises(SystemExit) as e:
            arm_demo.confirm_real_arm(stdin=io.StringIO("ARM\n"), prompt=lambda q: "ARM")
        self.assertIn("interactive terminal", str(e.exception))

        class Tty(io.StringIO):
            def isatty(self):
                return True
        answers = iter(["ARM", "Ada"])
        self.assertEqual(arm_demo.confirm_real_arm(stdin=Tty(), prompt=lambda q: next(answers)), "Ada")
        self.assertEqual(arm_demo.confirm_real_arm(stdin=Tty(), prompt=lambda q: "arm"), "")      # anything but ARM exits

    def test_a_piped_arm_is_refused_before_any_port_is_opened(self):
        r = subprocess.run([sys.executable, os.path.join(ROOT, "arm_demo.py"), "--synthetic", "--port", "NO-SUCH-PORT"],
                           input="ARM\nsomeone\n", capture_output=True, text=True, timeout=60, cwd=ROOT)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("interactive terminal", r.stderr + r.stdout)
        self.assertNotIn("NO-SUCH-PORT", r.stderr)                         # it never tried to open it


class Assistant(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import prometheus as p
        cls.p = p

    def test_no_assistant_tool_can_arm_connect_or_move(self):
        names = {t["function"]["name"] for t in self.p.TOOLS} if isinstance(self.p.TOOLS, list) else set(self.p.TOOLS)
        for n in names:
            self.assertNotRegex(n, r"(?i)serial|arm_(connect|arm|move|rearm|ack)|servo")
        for act in ("arm", "rearm", "ack_fault", "connect", "move", "send_angles", "clear_estop"):
            out = self.p.dispatch_tool("engineering_lab", {"action": act})
            self.assertEqual(out["status"], "error", act)

    def test_the_hil_tool_is_simulation_only_and_says_so(self):
        out = self.p.dispatch_tool("engineering_lab", {"action": "hil_simulation"})
        self.assertTrue(out["simulation_only"])
        self.assertTrue(out["passed"], [c for c in out["checks"] if c["status"] != "PASS"])
        self.assertIn("cannot arm", out["note"])
        self.assertIn("firmware_logic", out)

    def test_shell_is_approval_gated_and_arm_files_are_protected(self):
        self.assertIn("execute_shell", self.p.DANGEROUS_TOOLS)
        for f in ("arm_bridge.py", "arm_demo.py", "arm_gesture.py"):
            self.assertIn(f, self.p.WORKSPACE_PROTECTED_FILES)


if __name__ == "__main__":
    unittest.main()
