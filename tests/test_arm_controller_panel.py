"""The desktop's controller link (app/services/arm_link.py) and the Robot arm → Controller link view (P5 section 12).

The service is driven synchronously on the virtual-clock model; the worker thread and the Qt view run against the
real-time simulated controller. Nothing here touches hardware.
"""
import os
import sys
import time
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import arm_bridge as br  # noqa: E402
from app.services import arm_link as al  # noqa: E402

CHECKS = {"area": True, "estop": True, "supply": True, "hold": True}


class Clock:
    def __init__(self, t):
        self.t = t

    def __call__(self):
        return self.t.now


def make_link(audit=None):
    t = br.SimTransport()
    link = al.ArmLink(audit=audit, opener=lambda target: t, clock=lambda: t.now)
    return t, link


def run(t, link, seconds, alive=True):
    for _ in range(int(round(seconds / 0.05))):
        t.advance(0.05)
        if alive:
            link.ui_alive()
        link.step()


class Service(unittest.TestCase):
    def test_connect_shows_disarmed_and_arm_needs_everything(self):
        rec = []
        t, link = make_link(lambda a, d, o: rec.append((a, d, o)))
        self.assertTrue(link.connect("sim")["ok"])
        run(t, link, 0.3)
        snap = link.snapshot()
        self.assertEqual(snap["key"], "disarmed")
        self.assertEqual(snap["firmware_build"], br.FIRMWARE_BUILD)
        self.assertEqual(snap["protocol"], br.PROTOCOL_VERSION)
        self.assertEqual(snap["commanded_deg"], [float(v) for v in br.REST_DEG])
        self.assertFalse(snap["attached"])
        self.assertFalse(link.arm("", CHECKS)["ok"])
        self.assertFalse(link.arm("Ada", {**CHECKS, "estop": False})["ok"])
        self.assertFalse(link.arm("Ada", {})["ok"])
        self.assertEqual(t.firmware.state, br.STATE_DISARMED)
        self.assertTrue(link.arm("Ada", CHECKS)["ok"])
        run(t, link, 1.0)
        snap = link.snapshot()
        self.assertEqual(snap["key"], "armed")
        self.assertEqual(snap["severity"], "active")                    # amber, never "ok"
        walls = [r["wall"] for r in snap["activity"]]
        self.assertEqual(walls, sorted(walls, reverse=True))
        self.assertTrue(any(r["source"] == "host" for r in snap["activity"]))
        actions = [a for a, _, _ in rec]
        self.assertEqual(actions, ["desktop.arm_connect", "desktop.arm_arm", "desktop.arm_arm", "desktop.arm_arm", "desktop.arm_arm"])
        self.assertEqual(rec[-1][1]["operator"], "Ada")
        self.assertTrue(all(o.startswith("refused") for _, _, o in rec[1:4]))

    def test_the_service_has_no_motion_command(self):
        for name in dir(al.ArmLink):
            self.assertNotRegex(name, r"angle|move|joint|pose|send")

    def test_a_frozen_window_stops_the_heartbeats(self):
        t, link = make_link()
        link.connect("sim")
        link.arm("Ada", CHECKS)
        run(t, link, 0.5)
        run(t, link, 1.5, alive=False)                                 # the window stops calling ui_alive()
        snap = link.snapshot()
        self.assertTrue(snap["deadman"])
        self.assertEqual(t.firmware.state, br.STATE_COMM_FAULT)        # the controller's own watchdog latched
        self.assertEqual(snap["key"], "comm_fault")
        self.assertTrue(snap["can_ack"])

    def test_estop_ack_and_rearm_from_the_desktop(self):
        t, link = make_link()
        link.connect("sim")
        link.arm("Ada", CHECKS)
        run(t, link, 0.2)
        self.assertTrue(link.estop_now()["ok"])
        self.assertEqual(t.firmware.state, br.STATE_ESTOP)             # immediate, before any bookkeeping
        link.estop()
        run(t, link, 0.3)
        self.assertEqual(link.snapshot()["key"], "estop")
        self.assertFalse(link.acknowledge("")["ok"])
        self.assertTrue(link.acknowledge("Ada")["ok"])
        run(t, link, 0.3)
        self.assertEqual(link.snapshot()["key"], "rearm_required")
        self.assertEqual(t.firmware.state, br.STATE_DISARMED)
        self.assertTrue(link.arm("Ada", CHECKS)["ok"])

    def test_reconnecting_shows_the_latched_fault_and_cannot_arm(self):
        t, link = make_link()
        link.connect("sim")
        link.arm("Ada", CHECKS)
        run(t, link, 0.2)
        link._close()                                                  # the cable is pulled; the desktop loses the link
        t.advance(1.0)
        self.assertEqual(link.snapshot()["key"], "disconnected")
        link.connect("sim")
        run(t, link, 0.3)
        snap = link.snapshot()
        self.assertEqual(snap["key"], "comm_fault")
        self.assertFalse(snap["can_arm"])
        self.assertFalse(link.arm("Ada", CHECKS)["ok"])

    def test_disconnect_disarms_first(self):
        t, link = make_link()
        link.connect("sim")
        link.arm("Ada", CHECKS)
        run(t, link, 0.2)
        link.disconnect()
        self.assertEqual(t.firmware.state, br.STATE_DISARMED)

    def test_connect_failure_is_reported(self):
        def boom(target):
            raise OSError("could not open port COM9")
        link = al.ArmLink(opener=boom)
        out = link.connect("COM9")
        self.assertFalse(out["ok"])
        self.assertIn("COM9", out["message"])
        self.assertEqual(link.snapshot()["key"], "disconnected")

    def test_targets_list_never_hides_the_simulation_label(self):
        targets, why = al.list_targets()
        self.assertEqual(targets[-1], (al.SIM_TARGET, al.SIM_LABEL))
        self.assertIn("no hardware", al.SIM_LABEL)


class Worker(unittest.TestCase):
    def test_realtime_worker_end_to_end(self):
        w = al.LinkWorker(al.ArmLink())
        try:
            self.assertTrue(w.submit("connect", al.SIM_TARGET).result(5)["ok"])
            self.assertTrue(w.submit("arm", "Ada", CHECKS).result(5)["ok"])
            end = time.monotonic() + 1.0
            while time.monotonic() < end:                          # the worker keeps it armed in real time
                w.ui_alive()
                time.sleep(0.05)
            snap = w.snapshot()
            self.assertIn(snap["key"], ("armed", "moving"))
            self.assertTrue(snap["simulated"])
            self.assertTrue(w.estop()["ok"])
            time.sleep(0.3)
            self.assertEqual(w.snapshot()["key"], "estop")
        finally:
            w.stop()


    def test_the_simulated_controller_keeps_its_latch_across_reconnects(self):
        link = al.ArmLink()
        self.assertTrue(link.connect(al.SIM_TARGET)["ok"])
        self.assertTrue(link.arm("Ada", CHECKS)["ok"])
        link.last_ui = -1e9                                       # frozen window: the dead man stops the heartbeats
        link.step()
        time.sleep(0.7)
        link.step()
        link.disconnect()
        self.assertTrue(link.connect(al.SIM_TARGET)["ok"])
        snap = link.snapshot()
        self.assertEqual(snap["key"], "comm_fault")              # the latch survived, as on a real board
        self.assertFalse(snap["can_arm"])


class View(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PyQt6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def pump(self, seconds):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            self.app.processEvents()
            time.sleep(0.02)

    def test_view_follows_the_controller(self):
        from app.ui.pages import arm_controller as ac
        v = ac.ControllerView(core=None)
        try:
            self.assertEqual(v.state_label.text(), "Disconnected")
            self.assertFalse(v.estop_btn.isEnabled())
            self.assertFalse(v.arm_btn.isEnabled())
            self.assertIn("physical e-stop", v.estop_btn.toolTip())
            v.target.setCurrentIndex(v.target.findData(al.SIM_TARGET))
            v._toggle_connect()
            self.pump(1.0)
            self.assertEqual(v.state_label.text(), "Connected · Disarmed")
            self.assertTrue(v.sim_badge.isVisibleTo(v))
            self.assertTrue(v.estop_btn.isEnabled())
            self.assertTrue(v.arm_btn.isEnabled())
            self.assertFalse(v.ack_btn.isEnabled())
            self.assertEqual(v.facts["servos"].text(), "not driven since boot")
            v._run("arm", "", CHECKS)                                  # refused: the result reaches the GUI thread
            self.pump(0.5)
            self.assertIn("name of the person", v.action_note.text())
            v._run("arm", "Ada", CHECKS)
            self.pump(0.8)
            self.assertEqual(v.state_label.text(), "Armed · Idle")
            self.assertNotIn(ac.T.OK, v.state_label.styleSheet())     # armed is never shown in "OK" green
            v._estop()
            self.pump(0.6)
            self.assertEqual(v.state_label.text(), "Emergency stop")
            self.assertTrue(v.ack_btn.isEnabled())
            self.assertFalse(v.arm_btn.isEnabled())
            self.assertGreater(v.log.count(), 2)
        finally:
            v.shutdown()

    def test_arm_dialog_needs_every_check_the_word_and_a_name(self):
        from app.ui.pages import arm_controller as ac
        d = ac.ArmDialog(simulated=False)
        self.assertFalse(d.ok.isEnabled())
        for c in d.checks.values():
            c.setChecked(True)
        d.operator.setText("Ada")
        self.assertFalse(d.ok.isEnabled())
        d.word.setText("arm")
        self.assertFalse(d.ok.isEnabled())
        d.word.setText("ARM")
        self.assertTrue(d.ok.isEnabled())
        list(d.checks.values())[0].setChecked(False)
        self.assertFalse(d.ok.isEnabled())

    def test_ack_dialog(self):
        from app.ui.pages import arm_controller as ac
        d = ac.AckDialog("Watchdog fault", "Latched.")
        self.assertFalse(d.ok.isEnabled())
        d.inspected.setChecked(True)
        self.assertFalse(d.ok.isEnabled())
        d.operator.setText("Ada")
        self.assertTrue(d.ok.isEnabled())


if __name__ == "__main__":
    unittest.main()
