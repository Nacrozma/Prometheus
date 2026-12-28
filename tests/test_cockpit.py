"""The Cockpit (Overview → Cockpit), its floating orb, telemetry, event feed, spatial workspace and experimental
gestures. Services are tested directly; the page is tested inside the real window in a subprocess (like
tests/test_desktop_app.py's smoke test), against throwaway data folders and no provider key.
"""
import builtins
import json
import os
import subprocess
import sys
import tempfile
import textwrap
import time
import unittest
from collections import namedtuple
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from app.services import cockpit as C  # noqa: E402
from app.services import gestures as G  # noqa: E402
from app.services import telemetry as TM  # noqa: E402

VM = namedtuple("VM", "total available percent")
DU = namedtuple("DU", "total used free percent")
NET = namedtuple("NET", "bytes_recv bytes_sent")
MEM = namedtuple("MEM", "rss")
BAT = namedtuple("BAT", "percent power_plugged secsleft")


class FakePs:
    def __init__(self):
        self.cpu, self.recv, self.sent, self.battery = 12.0, 0, 0, None
        self.fail = set()

    def cpu_percent(self, interval=None):
        if "cpu" in self.fail:
            raise OSError("counter gone")
        return self.cpu

    def virtual_memory(self):
        return VM(16e9, 6e9, 62.5)

    def disk_usage(self, path):
        return DU(500e9, 318e9, 182e9, 63.6)

    def net_io_counters(self):
        return NET(self.recv, self.sent)

    def Process(self, pid):
        return type("P", (), {"memory_info": lambda self: MEM(412e6)})()

    def sensors_battery(self):
        return self.battery


class Clock:
    def __init__(self):
        self.t = 1_798_000_000.0                         # a real time: Windows cannot format negative timestamps

    def __call__(self):
        return self.t


class Router:
    configured = True
    provider = "groq"
    default_model = "llama-3.3-70b-versatile"
    last_used_provider = None
    last_used_model = None
    error = ""


class Telemetry(unittest.TestCase):
    def make(self, ps=None, router=None, arm=None):
        self.ps, self.clock = ps or FakePs(), Clock()
        return TM.Telemetry(tempfile.gettempdir(), router_fn=lambda: router, arm_fn=(lambda: arm) if arm is not None else None,
                            psutil_mod=self.ps, clock=self.clock)

    def r(self, t, key):
        return {x["key"]: x for x in t.snapshot()}[key]

    def test_every_reading_names_source_unit_and_interval(self):
        t = self.make(router=Router())
        t.sample(force=True)
        for r in t.snapshot():
            self.assertTrue(r["source"], r["key"])
            self.assertGreater(r["interval_s"], 0, r["key"])
        self.assertEqual(self.r(t, "cpu")["unit"], "%")
        self.assertEqual(self.r(t, "cpu")["value"], 12.0)
        m = self.r(t, "memory")
        self.assertAlmostEqual(m["value"], 10.0)
        self.assertEqual(m["detail"], "of 16 GB")
        self.assertEqual(self.r(t, "process")["text"], "412")
        self.assertEqual(self.r(t, "disk")["text"], "182")
        self.assertEqual(self.r(t, "provider")["text"], "groq")
        self.assertIn("not used yet", self.r(t, "provider")["detail"])

    def test_gpu_and_missing_battery_are_unavailable_never_numbers(self):
        t = self.make()
        t.sample(force=True)
        g = self.r(t, "gpu")
        self.assertFalse(g["available"])
        self.assertIsNone(g["value"])
        self.assertTrue(g["reason"])
        b = self.r(t, "battery")
        self.assertFalse(b["available"])
        self.assertIn("no battery", b["reason"])
        self.ps.battery = BAT(40, False, 3600)
        t.sample(force=True)
        self.assertTrue(self.r(t, "battery")["available"])
        self.assertEqual(self.r(t, "battery")["detail"], "on battery")

    def test_network_needs_two_samples_then_reports_rate(self):
        t = self.make()
        t.sample(force=True)
        self.assertIsNone(self.r(t, "network")["value"])
        self.ps.recv, self.ps.sent = 2_400_000, 200_000
        self.clock.t += 2.0
        t.sample()
        n = self.r(t, "network")
        self.assertAlmostEqual(n["value"], 1.2)
        self.assertEqual(n["text"], "1.2 ↓ 0.1 ↑")

    def test_intervals_are_respected(self):
        t = self.make()
        t.sample(force=True)
        self.clock.t += 1.0
        changed = t.sample()
        self.assertIn("cpu", changed)
        self.assertNotIn("disk", changed)          # every 30 s
        self.clock.t += 30.0
        self.assertIn("disk", t.sample())

    def test_failing_source_becomes_unavailable_with_reason_and_recovers(self):
        t = self.make()
        self.ps.fail.add("cpu")
        t.sample(force=True)
        c = self.r(t, "cpu")
        self.assertFalse(c["available"])
        self.assertIn("counter gone", c["reason"])
        self.ps.fail.clear()
        t.sample(force=True)
        self.assertTrue(self.r(t, "cpu")["available"])

    def test_without_psutil_everything_says_so(self):
        t = TM.Telemetry(tempfile.gettempdir(), psutil_mod=None)
        t.ps = None
        t.sample(force=True)
        for k in ("cpu", "memory", "process", "disk", "network"):
            self.assertFalse(self.r(t, k)["available"], k)

    def test_unconfigured_router_warns(self):
        r = Router()
        r.configured, r.error = False, "No provider keys"
        t = self.make(router=r)
        t.sample(force=True)
        p = self.r(t, "provider")
        self.assertEqual(p["text"], "none")
        self.assertTrue(p["warn"])

    def test_arm_link(self):
        t = self.make(arm={"connected": True, "label": "DISARMED", "target": "COM3", "tone": "neutral"})
        t.sample(force=True)
        self.assertEqual(self.r(t, "arm")["text"], "DISARMED")
        t2 = self.make(arm={"connected": False})
        t2.sample(force=True)
        self.assertEqual(self.r(t2, "arm")["text"], "not connected")

    def test_history_is_bounded(self):
        t = self.make()
        for _ in range(TM.HISTORY + 20):
            self.clock.t += 1.0
            t.sample()
        self.assertEqual(len(self.r(t, "cpu")["history"]), TM.HISTORY)


class States(unittest.TestCase):
    def test_states_follow_real_events(self):
        self.assertEqual(C.cockpit_state("IDLE", True, False, False), "idle")
        self.assertEqual(C.cockpit_state("THINKING", True, False, True), "thinking")
        self.assertEqual(C.cockpit_state("EXECUTING", True, False, True), "working")
        self.assertEqual(C.cockpit_state("SPEAKING", True, False, False), "speaking")
        self.assertEqual(C.cockpit_state("ERROR", True, False, False), "fault")
        self.assertEqual(C.cockpit_state("IDLE", False, False, False), "disconnected")
        # an interrupt shows only once nothing runs, and never hides a new busy state
        self.assertEqual(C.cockpit_state("IDLE", True, True, False), "interrupted")
        self.assertEqual(C.cockpit_state("THINKING", True, True, True), "thinking")
        self.assertEqual(C.cockpit_state("LISTENING", True, True, False), "listening")

    def test_every_companion_state_maps(self):
        from app.ui.pages.companion import ORB_STATES

        for s in ORB_STATES:
            self.assertIn(C.FROM_COMPANION.get(s, "idle"), C.STATES, s)

    def test_descriptions_use_existing_solar_states(self):
        from app.ui import solar

        for k in C.STATES:
            d = C.describe(k)
            self.assertIn(d["solar"], solar.STATES, k)
            self.assertTrue(d["line"] and d["hint"], k)
        self.assertTrue(C.describe("thinking")["interruptible"])
        self.assertTrue(C.describe("listening")["interruptible"])
        self.assertFalse(C.describe("idle")["interruptible"])
        self.assertEqual(C.describe("thinking", "Writing a reply · 4.2 s")["line"], "Writing a reply · 4.2 s")


class Feed(unittest.TestCase):
    def test_newest_first_bounded_and_repeats_counted(self):
        clock = Clock()
        f = C.EventFeed(limit=5, clock=clock)
        for i in range(8):
            clock.t += 10
            f.add("system", f"event {i}")
        self.assertEqual(len(f.events), 5)
        self.assertEqual(f.items()[0]["text"], "event 7")
        clock.t += 1
        f.add("system", "event 7")
        self.assertEqual(f.items()[0]["count"], 2)
        self.assertEqual(len(f.events), 5)

    def test_older_events_are_placed_in_time_order(self):
        clock = Clock()
        f = C.EventFeed(limit=3, clock=clock)
        f.add("system", "now")
        f.add("tool", "earlier", at=clock.t - 60)
        f.add("tool", "earliest", at=clock.t - 120)
        self.assertEqual([e["text"] for e in f.items()], ["now", "earlier", "earliest"])
        f.add("tool", "too old", at=clock.t - 999)        # full, and older than everything kept
        self.assertEqual(len(f.events), 3)
        self.assertNotIn("too old", [e["text"] for e in f.items()])

    def test_timestamps_the_platform_cannot_format_do_not_break_the_feed(self):
        f = C.EventFeed()
        ev = f.add("system", "far future", at=1e20)          # out of range on every platform
        self.assertEqual(ev["time"], "--:--")
        with mock.patch.object(C.time, "localtime", side_effect=OSError(22, "Invalid argument")):  # Windows, negative
            ev = f.add("system", "before 1970", at=-20.0)
        self.assertEqual(ev["time"], "--:--")
        self.assertEqual(len(f.events), 2)
        self.assertEqual(C.clock_text(1_798_000_000.0), time.strftime("%H:%M", time.localtime(1_798_000_000.0)))

    def test_filters_and_unknown_kind(self):
        f = C.EventFeed()
        f.add("tool", "a — done")
        f.add("approval_waiting", "Waiting: write_file")
        f.add("reminder", "Order bolts")
        f.add("nonsense", "becomes system")
        self.assertEqual([e["text"] for e in f.items("tools")], ["a — done"])
        self.assertEqual([e["text"] for e in f.items("approvals")], ["Waiting: write_file"])
        self.assertEqual({e["text"] for e in f.items("system")}, {"Order bolts", "becomes system"})
        self.assertEqual(f.add("system", "   "), {})

    def test_listeners_get_events_and_failures_are_contained(self):
        f = C.EventFeed()
        got = []
        f.listeners += [lambda e: 1 / 0, got.append]
        f.add("you", "hello")
        self.assertEqual(got[0]["text"], "hello")

    def test_tool_and_notification_kinds(self):
        self.assertEqual(C.tool_event("write_file", "success"), ("tool", "write_file — done"))
        self.assertEqual(C.tool_event("run", "denied"), ("tool_failed", "run — denied"))
        self.assertEqual(C.notification_kind("Reminders & tasks", "accent"), "reminder")
        self.assertEqual(C.notification_kind("Robot arm", "ok"), "arm")
        self.assertEqual(C.notification_kind("Settings", "err"), "error")


class DropReference(unittest.TestCase):
    def test_reference_reads_metadata_only(self):
        d = tempfile.mkdtemp()
        p = os.path.join(d, "bracket_v3.step")
        with open(p, "wb") as f:
            f.write(b"x" * 2_100_000)
        real_open = builtins.open
        with mock.patch("builtins.open", side_effect=AssertionError("the file must not be opened")) as m:
            ref = C.reference_for(p)
        self.assertFalse(m.called)
        builtins.open = real_open
        self.assertTrue(ref["ok"])
        self.assertEqual(ref["text"], "2.1 MB")
        self.assertEqual(ref["kind"], "step")
        self.assertIn("not opened", ref["note"])
        self.assertFalse(C.reference_for(os.path.join(d, "missing.step"))["ok"])
        self.assertEqual(C.reference_for(d)["kind"], "folder")

    def test_message_carries_only_the_path(self):
        msg = C.with_reference("check this bracket", "/w/bracket.step")
        self.assertTrue(msg.startswith("check this bracket"))
        self.assertIn('"/w/bracket.step"', msg)
        self.assertIn("not opened", msg)
        self.assertEqual(C.with_reference(" hi ", ""), "hi")


SCREENS = [{"name": "A", "x": 0, "y": 0, "w": 1920, "h": 1040, "primary": True},
           {"name": "B", "x": 1920, "y": 0, "w": 2560, "h": 1400, "primary": False}]


class OrbPosition(unittest.TestCase):
    def test_saved_position_on_its_screen(self):
        x, y, s = C.restore_orb_position({"screen": "B", "dx": 100, "dy": 200}, SCREENS)
        self.assertEqual((x, y, s), (2020, 200, "B"))

    def test_missing_screen_or_off_screen_goes_to_primary_bottom_right(self):
        default = (1920 - 96 - 24, 1040 - 96 - 24, "A")
        self.assertEqual(C.restore_orb_position({"screen": "gone", "dx": 10, "dy": 10}, SCREENS), default)
        self.assertEqual(C.restore_orb_position({"screen": "A", "dx": 5000, "dy": 10}, SCREENS), default)
        self.assertEqual(C.restore_orb_position({"screen": "A", "dx": "x"}, SCREENS), default)
        self.assertEqual(C.restore_orb_position({}, SCREENS), default)
        self.assertEqual(C.restore_orb_position(None, SCREENS), default)

    def test_record_round_trip(self):
        rec = C.orb_position_record(2100, 300, SCREENS[1])
        self.assertEqual(C.restore_orb_position(rec, SCREENS)[:2], (2100, 300))


class Spatial(unittest.TestCase):
    def test_layout_persists_clamps_and_ignores_garbage(self):
        d = tempfile.mkdtemp()
        lay = C.SpatialLayout(d)
        self.assertIsNone(lay.get("memory"))
        self.assertTrue(lay.set("memory", 0.4, 0.6))
        lay.set("projects", 1e9, -1e9)
        again = C.SpatialLayout(d)
        self.assertEqual(again.get("memory"), (0.4, 0.6))
        self.assertEqual(again.get("projects"), (1.0, 0.0))
        lay.set("experiments", float("nan"), 0.2)
        self.assertEqual(C.SpatialLayout(d).get("experiments"), (0.5, 0.2))
        with open(os.path.join(d, C.LAYOUT_FILE), "w") as f:
            f.write('{"positions": {"a": [0.1, 0.2], "b": "x", "c": [1], "d": [true, 1], "e": [1e999, 0]}}')
        self.assertEqual(C.SpatialLayout(d).positions, {"a": (0.1, 0.2)})
        with open(os.path.join(d, C.LAYOUT_FILE), "w") as f:
            f.write("{not json")
        self.assertEqual(C.SpatialLayout(d).positions, {})

    def test_items_come_from_the_stores_and_failures_are_shown(self):
        d = tempfile.mkdtemp()
        from eng import projects as P

        P.ProjectStore(os.path.join(d, "projects")).create("Wall bracket")

        class Convs:
            def list(self):
                return [{"id": "c1", "title": "Bracket stress check", "messages": 14, "updated": "2026-12-28T10:00"}]

        class Core:
            p = type("p", (), {"ENG_DIR": d})

            def scheduled(self):
                return [{"id": "j1", "text": "Order bolts", "next_fire": "2026-12-28T17:00:00", "recurrence_seconds": None}]

            def memory_stats(self):
                raise RuntimeError("memory locked")

            def facts(self, limit=3):
                return []

        out = {c["key"]: c for c in C.spatial_items(Core(), Convs())}
        self.assertEqual(set(out), set(C.CLUSTERS))
        self.assertEqual(out["conversations"]["items"][0]["text"], "Bracket stress check")
        self.assertEqual(out["projects"]["count"], 1)
        self.assertEqual(out["reminders"]["items"][0]["meta"], "2026-12-28 17:00")
        self.assertEqual(out["experiments"]["count"], 0)
        self.assertIn("memory locked", out["memory"]["error"])


def palm(dx=0.0, dy=0.0, open_=True):
    lm = [(0.5, 0.8)] * 21
    lm = [list(p) for p in lm]
    lm[0] = [0.5 + dx, 0.8 + dy]
    lm[9] = [0.5 + dx, 0.6 + dy]
    for tip, pip in G.FINGERS:
        lm[pip] = [0.5 + dx, 0.55 + dy]
        lm[tip] = [0.5 + dx, (0.40 if open_ else 0.60) + dy]
    return [tuple(p) for p in lm]


class Gestures(unittest.TestCase):
    def test_open_palm_detection(self):
        self.assertTrue(G.is_open_palm(palm()))
        self.assertFalse(G.is_open_palm(palm(open_=False)))
        self.assertFalse(G.is_open_palm([(0, 0)] * 5))
        self.assertFalse(G.is_open_palm([(float("nan"), 0)] * 21))

    def test_fires_once_after_a_still_one_second_hold(self):
        h = G.OpenPalmHold()
        self.assertIsNone(h.update(palm(), 0.0))
        self.assertIsNone(h.update(palm(), 0.9))
        self.assertEqual(h.update(palm(), 1.05), "interrupt")
        self.assertIsNone(h.update(palm(), 2.5))          # still holding: not again
        h.update(None, 2.6)
        self.assertIsNone(h.update(None, 3.0))            # released long enough: re-armed
        self.assertIsNone(h.update(palm(), 3.1))
        self.assertEqual(h.update(palm(), 4.2), "interrupt")

    def test_moving_hand_restarts_the_hold(self):
        h = G.OpenPalmHold()
        h.update(palm(), 0.0)
        h.update(palm(dx=0.1), 0.8)                       # moved more than the stillness limit
        self.assertIsNone(h.update(palm(dx=0.1), 1.2))
        self.assertEqual(h.update(palm(dx=0.1), 1.85), "interrupt")

    def test_camera_thread_events_and_cleanup(self):
        events, released = [], []

        class Cap:
            n = 0

            def read(self):
                Cap.n += 1
                return (Cap.n < 50), object()

            def release(self):
                released.append("cap")

        t = {"now": 0.0}

        def clock():
            t["now"] += 0.1
            return t["now"]

        cam = G.GestureCamera(lambda n, d: events.append(n), capture_factory=Cap, detector_factory=lambda: (lambda frame: palm()),
                              clock=clock, fps=1000)
        cam.start()
        cam._thread.join(5)
        self.assertEqual(events[0], "camera_on")
        self.assertIn("interrupt", events)
        self.assertEqual(events.count("interrupt"), 1)
        self.assertIn("error", events)                    # the camera stopped giving frames
        self.assertEqual(events[-1], "camera_off")
        self.assertEqual(released, ["cap"])

    def test_stop_closes_the_camera(self):
        events = []

        class Cap:
            def read(self):
                time.sleep(0.01)
                return True, object()

            def release(self):
                events.append("released")

        cam = G.GestureCamera(lambda n, d: events.append(n), capture_factory=Cap, detector_factory=lambda: (lambda f: None))
        cam.start()
        time.sleep(0.1)
        cam.stop()
        self.assertIn("released", events)
        self.assertEqual(events[-1], "camera_off")
        self.assertNotIn("interrupt", events)

    def test_availability_names_missing_packages(self):
        with mock.patch("importlib.util.find_spec", return_value=None):
            ok, why = G.availability()
        self.assertFalse(ok)
        self.assertIn("opencv-python", why)
        self.assertIn("mediapipe", why)


_app = None


def qapp():
    global _app
    from PyQt6.QtWidgets import QApplication

    _app = QApplication.instance() or QApplication([])
    return _app


class FakeSettings:
    def __init__(self, **kw):
        from app.settings import DEFAULTS

        self.data = {**DEFAULTS, **kw}

    def get(self, k):
        return self.data[k]

    def set(self, k, v):
        self.data[k] = v
        return True


class OrbWindow(unittest.TestCase):
    def setUp(self):
        qapp()
        from app.ui import orb_window as O

        self.O = O
        self.s = FakeSettings()
        self.orb = O.FloatingOrb(self.s)
        self.orb.screens_fn = lambda: SCREENS
        self.orb.place()

    def tearDown(self):
        self.orb.close()

    def test_window_kind(self):
        from PyQt6.QtCore import Qt

        f = self.orb.windowFlags()
        for flag in (Qt.WindowType.FramelessWindowHint, Qt.WindowType.WindowStaysOnTopHint, Qt.WindowType.WindowDoesNotAcceptFocus):
            self.assertTrue(f & flag)
        self.assertEqual((self.orb.width(), self.orb.height()), (C.ORB_SIZE, C.ORB_SIZE))
        self.assertEqual((self.orb.x(), self.orb.y()), (1920 - 120, 1040 - 120))

    def test_position_saved_relative_to_screen(self):
        self.orb.move(2000, 300)
        self.orb._save()
        self.assertEqual(self.s.get("cockpit_orb_pos"), {"screen": "B", "dx": 80, "dy": 300})
        self.orb.reset_position()
        self.assertEqual(self.s.get("cockpit_orb_pos"), {})

    def test_animates_only_when_busy_visible_and_motion_allowed(self):
        self.orb.show()
        self.orb.set_state("idle")
        self.assertFalse(self.orb.animating())
        self.orb.set_state("thinking")
        self.assertTrue(self.orb.animating())
        self.orb.set_reduced_motion(True)
        self.assertFalse(self.orb.animating())
        self.orb.set_reduced_motion(False)
        self.orb.hide()
        self.assertFalse(self.orb.animating())

    def test_menu_and_interrupt_only_when_something_runs(self):
        self.orb.set_state("idle")
        acts = {a.text(): a for a in self.orb.menu().actions() if a.text()}
        self.assertEqual(set(acts), {"Open Cockpit", "Talk", "Interrupt", "Move to the primary screen", "Hide the orb"})
        self.assertFalse(acts["Interrupt"].isEnabled())
        self.orb.set_state("working", badge=1)
        self.assertTrue({a.text(): a for a in self.orb.menu().actions()}["Interrupt"].isEnabled())
        self.assertIn("Working", self.orb.toolTip())
        self.orb.grab()                                  # paints every element without error

    def test_should_show_rule(self):
        self.assertFalse(self.O.orb_should_show(False, False, True, False))
        self.assertFalse(self.O.orb_should_show(True, True, True, False))   # main window in front
        self.assertTrue(self.O.orb_should_show(True, False, True, False))
        self.assertTrue(self.O.orb_should_show(True, True, True, True))     # minimised
        self.assertTrue(self.O.orb_should_show(True, True, False, False))   # hidden to the tray


class SettingsSection(unittest.TestCase):
    def setUp(self):
        qapp()

    def test_rows_write_settings(self):
        from app.ui.cockpit_settings import CockpitSettings

        s = FakeSettings()
        w = CockpitSettings(s, availability=lambda: (False, "Not available: x"))
        w.orb.setChecked(True)
        self.assertTrue(s.get("cockpit_orb"))
        w.estop.setChecked(False)
        self.assertFalse(s.get("cockpit_interrupt_estop"))
        w.rate.setChecked(True)
        self.assertEqual(s.get("cockpit_telemetry"), "slow")
        self.assertEqual(w.rate.text(), "Slow")
        self.assertFalse(w.gestures.isEnabled())
        self.assertIn("Not available", w.gesture_row.text.text())

    def test_gestures_need_consent(self):
        from app.ui.cockpit_settings import CockpitSettings

        s = FakeSettings()
        answers = [False, True]
        w = CockpitSettings(s, ask_consent=lambda: answers.pop(0), availability=lambda: (True, "ok"))
        w.gestures.setChecked(True)                        # consent refused
        self.assertFalse(w.gestures.isChecked())
        self.assertFalse(s.get("cockpit_gestures"))
        self.assertFalse(s.get("cockpit_gesture_consent"))
        w.gestures.setChecked(True)                        # consent given
        self.assertTrue(s.get("cockpit_gestures"))
        self.assertTrue(s.get("cockpit_gesture_consent"))

    def test_consent_button_gated_by_checkbox(self):
        from app.ui.cockpit_settings import CameraConsent

        d = CameraConsent()
        self.assertFalse(d.ok.isEnabled())
        d.box.setChecked(True)
        self.assertTrue(d.ok.isEnabled())
        self.assertTrue(d.keep.isDefault())


class DropZoneWidget(unittest.TestCase):
    def setUp(self):
        qapp()

    def test_text_fits_narrow_zone_and_tooltip_keeps_everything(self):
        from app.ui.pages.cockpit import DropZone

        from PyQt6.QtWidgets import QHBoxLayout, QWidget

        host = QWidget()                                   # as in the dock: a child, never a top-level window
        QHBoxLayout(host).setContentsMargins(0, 0, 0, 0)
        d = DropZone(host)
        host.layout().addWidget(d)
        d.setFixedWidth(d.compact_width())
        host.show()
        QApplication = type(qapp())
        QApplication.processEvents()
        fm = d.note.fontMetrics()
        room = d.width() - d._chrome()
        why = (f"zone {d.width()} px, room {room}, note label {d.note.width()} px, font {d.note.font().family()} "
               f"{d.note.font().pixelSize()} px, short {fm.horizontalAdvance(DropZone.EMPTY_NOTE_SHORT)}, "
               f"full {fm.horizontalAdvance(DropZone.EMPTY_NOTE)}")
        # Font-independent rules (Qt's headless platform on Windows falls back to a "Sans Serif" about twice as wide as
        # Segoe UI, so exact text cannot be assumed): what is shown always fits; the short note replaces the full one
        # when that does not fit; the short note is shown whole when it fits, otherwise elided from its start.
        shown = d.note.text()
        self.assertLessEqual(fm.horizontalAdvance(shown), room, why)
        if fm.horizontalAdvance(DropZone.EMPTY_NOTE) > room:
            if fm.horizontalAdvance(DropZone.EMPTY_NOTE_SHORT) <= room:
                self.assertEqual(shown, DropZone.EMPTY_NOTE_SHORT, why)
            else:
                self.assertTrue(shown.endswith("…") and DropZone.EMPTY_NOTE_SHORT.startswith(shown[:-1]), why)
        else:
            self.assertEqual(shown, DropZone.EMPTY_NOTE, why)
        self.assertIn("not opened or run", d.toolTip())
        self.assertGreaterEqual(d.width(), 150)
        p = os.path.join(tempfile.mkdtemp(), "a_very_long_file_name_for_the_bracket_revision_three.step")
        open(p, "w").write("x")
        d.show_ref(C.reference_for(p))
        self.assertIn("…", d.title.text())
        self.assertIn(p, d.toolTip())
        self.assertLessEqual(d.title.fontMetrics().horizontalAdvance(d.title.text()), d.width() - d._chrome())
        d.setFixedWidth(220)
        d.show_ref(None)
        full_fits = d.note.fontMetrics().horizontalAdvance(DropZone.EMPTY_NOTE) <= 220 - d._chrome()
        self.assertTrue(d.note.text() == DropZone.EMPTY_NOTE or not full_fits)


class PlainReply(unittest.TestCase):
    def test_markdown_becomes_readable_text(self):
        from app.ui.pages.cockpit import _plain

        self.assertEqual(_plain("**Done**: 42 kN"), "Done: 42 kN")
        self.assertEqual(_plain("# Result\n\n* first *item*\n- second\n1. third"), "Result first item second third")
        self.assertEqual(_plain("see [the docs](http://x) and `code`"), "see the docs and code")
        self.assertEqual(_plain("```python\nprint(1)\n```\nafter"), "[code] after")
        self.assertEqual(_plain("2 * 3 = 6"), "2 * 3 = 6")


class ReactorWidget(unittest.TestCase):
    def setUp(self):
        qapp()

    def test_painted_reactor_states_and_motion(self):
        from app.ui.pages.cockpit import Reactor

        r = Reactor(300, use_gl=False)
        r.show()
        for s in C.STATES:
            r.set_state(C.describe(s))
            r.set_level(0.6)
            r.grab()
        r.set_state(C.describe("idle"))
        self.assertEqual(r.timer.interval(), Reactor.IDLE_MS)
        r.set_state(C.describe("thinking"))
        self.assertTrue(r.animating())
        self.assertEqual(r.timer.interval(), Reactor.BUSY_MS)
        r.set_reduced_motion(True)
        self.assertFalse(r.animating())
        r.set_reduced_motion(False)
        r.set_paused(True)
        self.assertFalse(r.animating())
        r.hide()
        self.assertFalse(r.animating())


WINDOW = textwrap.dedent(
    """
    import json, os, sys, time
    sys.path.insert(0, {root!r})
    from PyQt6.QtCore import QTimer
    from PyQt6.QtWidgets import QApplication
    import app.application as A
    out = {{}}
    def check():
        app = QApplication.instance()
        win = [w for w in app.topLevelWidgets() if w.__class__.__name__ == "MainWindow"][0]
        ck, cp = win.cockpit, win.companion
        out["nav_after_home"] = [b for b in win.nav.buttons][:2] == ["Home", "Cockpit"]
        out["shortcuts_kept"] = list(win.pages)[:3] == ["Home", "Companion", "ORBIT"]
        win.go("Cockpit")
        app.processEvents()
        out["telemetry_runs_when_shown"] = ck.timer.isActive()
        # Ollama needs no key, so the router may be "configured" here; the Cockpit follows the router either way
        out["state_follows_router"] = (ck.cstate == "disconnected") == (not win.core.router.configured)
        # an approval card raised by the real gate shows in the Cockpit, and Interrupt denies it
        class W:
            answer = None
            stopped = False
            def provide_confirmation(self, ok): self.answer = ok
            def isRunning(self): return not self.stopped
            def request_stop(self): self.stopped = True
        cp.worker = W()
        cp.busy_changed.emit(True)
        cp._status("ADAPTING SYSTEM LOGIC: engineering_lab")
        out["working_names_tool"] = ck.cstate == "working" and "engineering_lab" in ck.state_line.text()
        cp._confirm("write_file", json.dumps({{"path": "x.txt", "content": "x"}}))
        app.processEvents()
        out["approval_shown"] = ck.cstate == "approval" and ck.review.isVisible() and "1 approval waiting" in ck.approval_lbl.text()
        out["interrupt_live"] = ck.int_btn.property("live") is True
        w = cp.worker
        ck.interrupt()
        cp.busy_changed.emit(False)
        out["interrupt_denied_card"] = w.answer is False and cp.card is None
        out["interrupt_stopped_worker"] = w.stopped
        out["interrupt_in_feed"] = any(e["kind"] == "you" and "Interrupted" in e["text"] for e in ck.feed.items())
        out["approval_in_feed"] = any(e["text"] == "Waiting: write_file" for e in ck.feed.items("approvals"))
        out["tool_in_feed"] = any("engineering_lab" in e["text"] for e in ck.feed.items("tools"))
        cp.worker = None
        # E-STOP: sent only with an open link and the setting on
        calls = []
        class Arm:
            link_listeners = []
            def estop_if_connected(self):
                calls.append(1)
                return {{"ok": True}}
            def link_status(self): return {{"connected": True, "label": "ARMED", "target": "sim", "tone": "ok"}}
        real_arm = ck.arm_page
        ck.arm_page = Arm()
        ck.interrupt()
        out["estop_sent"] = calls == [1] and "arm E-STOP sent" in ck.feed.items()[0]["text"]
        win.settings.set("cockpit_interrupt_estop", False)
        ck.interrupt()
        out["estop_setting_respected"] = calls == [1]
        win.settings.set("cockpit_interrupt_estop", True)
        ck.arm_page = real_arm
        out["real_arm_no_link_no_estop"] = real_arm.estop_if_connected() is None
        # sending: through the Companion, with a dropped file as a path only
        sent = []
        cp.send = lambda text=None: sent.append(text)
        ck.configured = True
        p = os.path.join(os.environ["PROMETHEUS_WORKSPACE"], "part.step")
        open(p, "w").write("x" * 3000)
        ck.reference(p)
        ck.input.setText("check this part")
        ck._sync_dock()
        ck.send()
        out["send_through_companion"] = len(sent) == 1 and sent[0].startswith("check this part") and p in sent[0]
        out["reference_cleared"] = ck.drop.ref is None and ck.input.text() == ""
        # the latest reply follows the Companion's reply signal
        cp.reply_text.emit("**Done**: 42 kN")
        out["reply_plain"] = ck.reply_lbl.text().startswith("Done: 42 kN")
        # spatial workspace: real stores, positions kept
        ck.set_view("spatial")
        app.processEvents()
        keys = set(ck.spatial.items_)
        out["spatial_clusters"] = keys == {{"conversations", "projects", "reminders", "experiments", "memory"}}
        item = ck.spatial.items_["memory"]
        item.setPos(item.pos().x() + 40, item.pos().y())
        ck.spatial._moved("memory")
        from app.services.cockpit import SpatialLayout
        out["spatial_saved"] = SpatialLayout(win.paths.data_dir).get("memory") is not None
        ck.set_view("reactor")
        # Ctrl+Shift+Space in the Cockpit stays in the Cockpit
        win._orbit_talk()
        out["talk_stays"] = win.current_section() == "Cockpit"
        # leaving the Cockpit stops its sampling and its reactor
        win.go("Memory")
        app.processEvents()
        out["telemetry_stops_hidden"] = not ck.timer.isActive() and not ck.reactor.animating()
        # the orb: off by default; turned on it shows only while the main window is not in front
        out["orb_off_by_default"] = not win.orb.isVisible() and win.settings.get("cockpit_orb") is False
        win.orb_btn.setChecked(True)
        out["orb_setting_saved"] = win.settings.get("cockpit_orb") is True
        win.orb_btn.setChecked(False)
        out["orb_hidden_when_off"] = not win.orb.isVisible()
        out["settings_section"] = win.settings_page.show_section("Cockpit")
        out["gestures_off"] = win._gesture_cam is None and not win.camera_pill.isVisible()
    def run():
        try:
            check()
        except Exception:
            import traceback
            traceback.print_exc()
        print("RESULT " + json.dumps(out), flush=True)
        win = [w for w in QApplication.topLevelWidgets() if w.__class__.__name__ == "MainWindow"][0]
        win.quit()
    _orig = QApplication.exec
    QApplication.exec = lambda self: (QTimer.singleShot(2000, run), _orig())[1]
    sys.exit(A.main(["prometheus"]))
    """
)


class InWindow(unittest.TestCase):
    def test_cockpit_in_the_real_window(self):
        tmp = tempfile.mkdtemp()
        env = dict(os.environ, PROMETHEUS_HOME=os.path.join(tmp, "home"), PROMETHEUS_WORKSPACE=os.path.join(tmp, "ws"), QT_QPA_PLATFORM="offscreen")
        for k in ("OPENROUTER_API_KEY", "GROQ_API_KEY", "CEREBRAS_API_KEY", "MISTRAL_API_KEY", "ANTHROPIC_API_KEY", "OLLAMA_HOST"):
            env.pop(k, None)
        env["OLLAMA_HOST"] = "http://127.0.0.1:9"              # no local model server: the router has no provider
        os.makedirs(env["PROMETHEUS_WORKSPACE"], exist_ok=True)
        script = os.path.join(tmp, "cockpit_check.py")
        with open(script, "w") as f:
            f.write(WINDOW.format(root=ROOT))
        r = subprocess.run([sys.executable, script], env=env, cwd=tmp, capture_output=True, text=True, timeout=180)
        line = next((ln for ln in r.stdout.splitlines() if ln.startswith("RESULT ")), None)
        self.assertIsNotNone(line, r.stdout[-2000:] + r.stderr[-3000:])
        out = json.loads(line[7:])
        failed = [k for k, v in out.items() if v is not True]
        self.assertEqual(failed, [], json.dumps(out, indent=1))
        self.assertGreaterEqual(len(out), 25)


if __name__ == "__main__":
    unittest.main()
