"""The desktop layer (app/): start-up path rules, credentials, settings, single instance, and an
offscreen smoke test of the whole window run in a separate process with throwaway folders."""

import json
import os
import subprocess
import sys
import tempfile
import textwrap
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from app import bootstrap  # noqa: E402
from app.credentials import KNOWN_KEYS, SERVICE, CredentialError, CredentialStore, mask  # noqa: E402
from app.platform.base import Platform  # noqa: E402
from app.settings import DesktopSettings  # noqa: E402

try:
    import PyQt6  # noqa: F401

    HAVE_QT = True
except ImportError:
    HAVE_QT = False


class FakePlatform(Platform):
    name = "test"

    def __init__(self, root):
        self.root = root

    def data_dir(self):
        return self._ensure(os.path.join(self.root, "userdata"))

    def default_workspace(self):
        return self._ensure(os.path.join(self.root, "Documents", "Prometheus Workspace"))

    def credential_backend(self):
        return "test store"

    def launch_at_login(self):
        return False

    def set_launch_at_login(self, enabled, command):
        pass


class FakeKeyring:
    def __init__(self):
        self.store = {}

    def get_password(self, service, name):
        return self.store.get((service, name))

    def set_password(self, service, name, value):
        self.store[(service, name)] = value

    def delete_password(self, service, name):
        self.store.pop((service, name), None)


class EnvGuard(unittest.TestCase):
    KEYS = ("PROMETHEUS_HOME", "PROMETHEUS_WORKSPACE", *KNOWN_KEYS)

    def setUp(self):
        self.saved = {k: os.environ.get(k) for k in self.KEYS}
        for k in self.KEYS:
            os.environ.pop(k, None)
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        for k, v in self.saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


class TestPaths(EnvGuard):
    def test_fresh_install_uses_per_user_folder_and_documents(self):
        src = os.path.join(self.tmp, "src")
        os.makedirs(src)
        p = bootstrap.resolve_paths(FakePlatform(self.tmp), source_dir=src, is_frozen=False)
        self.assertEqual(p.data_dir, os.path.join(self.tmp, "userdata"))
        self.assertTrue(p.workspace.endswith("Prometheus Workspace"))
        self.assertEqual(p.data_reason, "per-user folder")

    def test_source_checkout_with_existing_data_stays_in_place(self):
        src = os.path.join(self.tmp, "src")
        os.makedirs(src)
        with open(os.path.join(src, "memory.json"), "w") as f:
            f.write("[]")
        p = bootstrap.resolve_paths(FakePlatform(self.tmp), source_dir=src, is_frozen=False)
        self.assertEqual((p.data_dir, p.workspace), (src, src))
        self.assertTrue(p.notes)
        self.assertFalse(os.path.exists(os.path.join(self.tmp, "userdata")), "nothing created or copied elsewhere")

    def test_packaged_app_ignores_its_install_folder(self):
        src = os.path.join(self.tmp, "src")
        os.makedirs(src)
        open(os.path.join(src, "memory.json"), "w").close()
        p = bootstrap.resolve_paths(FakePlatform(self.tmp), source_dir=src, is_frozen=True)
        self.assertEqual(p.data_dir, os.path.join(self.tmp, "userdata"))

    def test_environment_wins_then_chosen_workspace(self):
        os.environ["PROMETHEUS_HOME"] = os.path.join(self.tmp, "envhome")
        chosen = os.path.join(self.tmp, "chosen")
        p = bootstrap.resolve_paths(FakePlatform(self.tmp), chosen_workspace=chosen, source_dir=self.tmp, is_frozen=False)
        self.assertEqual(p.data_dir, os.path.join(self.tmp, "envhome"))
        self.assertEqual((p.workspace, p.workspace_reason), (chosen, "chosen in Settings"))
        os.environ["PROMETHEUS_WORKSPACE"] = os.path.join(self.tmp, "envws")
        p = bootstrap.resolve_paths(FakePlatform(self.tmp), chosen_workspace=chosen, source_dir=self.tmp, is_frozen=False)
        self.assertEqual(p.workspace, os.path.join(self.tmp, "envws"))


class TestCredentials(EnvGuard):
    def test_round_trip_sets_environment_and_never_returns_plain_status(self):
        kr = FakeKeyring()
        c = CredentialStore(kr)
        c.set("GROQ_API_KEY", "  gsk_abcdefghijklmnop1234 ")
        self.assertEqual(kr.store[(SERVICE, "GROQ_API_KEY")], "gsk_abcdefghijklmnop1234")
        self.assertEqual(os.environ["GROQ_API_KEY"], "gsk_abcdefghijklmnop1234")
        st = c.status()["GROQ_API_KEY"]
        self.assertEqual(st["source"], "credential store")
        self.assertNotIn("abcdefghijklmnop", json.dumps(c.status()))
        c.delete("GROQ_API_KEY")
        self.assertNotIn("GROQ_API_KEY", os.environ)
        self.assertEqual(c.status()["GROQ_API_KEY"]["source"], "not set")

    def test_environment_or_dotenv_key_wins_over_store(self):
        kr = FakeKeyring()
        kr.store[(SERVICE, "OPENROUTER_API_KEY")] = "stored-key-000000000"
        os.environ["OPENROUTER_API_KEY"] = "env-key-1111111111111"
        loaded = CredentialStore(kr).load_into_environ()
        self.assertEqual(loaded, [])
        self.assertEqual(os.environ["OPENROUTER_API_KEY"], "env-key-1111111111111")
        os.environ.pop("OPENROUTER_API_KEY")
        self.assertEqual(CredentialStore(kr).load_into_environ(), ["OPENROUTER_API_KEY"])

    def test_dotenv_in_data_folder_wins_over_store_at_start(self):
        from app.application import load_keys

        kr = FakeKeyring()
        kr.store[(SERVICE, "GROQ_API_KEY")] = "stored-key-000000000"
        kr.store[(SERVICE, "CEREBRAS_API_KEY")] = "stored-cerebras-0000"
        with open(os.path.join(self.tmp, ".env"), "w") as f:
            f.write("GROQ_API_KEY=dotenv-key-111111111\n")
        load_keys(self.tmp, CredentialStore(kr))
        self.assertEqual(os.environ["GROQ_API_KEY"], "dotenv-key-111111111")
        self.assertEqual(os.environ["CEREBRAS_API_KEY"], "stored-cerebras-0000", "the store fills gaps")

    def test_rejects_bad_input_unknown_names_and_reports_unavailable_store(self):
        c = CredentialStore(FakeKeyring())
        for bad in ("", "has space", "x" * 600):
            with self.assertRaises(CredentialError):
                c.set("GROQ_API_KEY", bad)
        with self.assertRaises(CredentialError):
            c.set("PATH", "abc")
        broken = CredentialStore.__new__(CredentialStore)
        broken._kr, broken.error = None, "no store"
        self.assertFalse(broken.available)
        with self.assertRaises(CredentialError):
            broken.set("GROQ_API_KEY", "abcdef")
        self.assertEqual(broken.load_into_environ(), [])

    def test_errors_do_not_echo_the_key(self):
        class Exploding(FakeKeyring):
            def set_password(self, *a):
                raise RuntimeError("backend says " + a[2])

        with self.assertRaises(CredentialError) as cm:
            CredentialStore(Exploding()).set("GROQ_API_KEY", "secret-value-123456")
        self.assertNotIn("secret-value", str(cm.exception))
        self.assertEqual(mask("short"), "••••")
        self.assertEqual(mask("abcd1234567890wxyz"), "abcd…wxyz")


class TestSettings(EnvGuard):
    def test_defaults_types_and_persistence(self):
        s = DesktopSettings(self.tmp)
        self.assertFalse(s.get("auto_approve"), "auto-approve is never on by default")
        self.assertFalse(s.get("launch_at_login"))
        s.set("close_to_tray", True)
        with self.assertRaises(TypeError):
            s.set("close_to_tray", "yes")
        with self.assertRaises(KeyError):
            s.set("api_key", "x")
        self.assertTrue(DesktopSettings(self.tmp).get("close_to_tray"))
        with open(s.path) as f:
            self.assertNotIn("api_key", f.read())

    def test_corrupt_file_is_quarantined_not_deleted(self):
        path = os.path.join(self.tmp, "desktop_settings.json")
        with open(path, "w") as f:
            f.write("{not json")
        s = DesktopSettings(self.tmp)
        self.assertTrue(s.load_error)
        self.assertFalse(s.get("close_to_tray"))
        kept = [n for n in os.listdir(self.tmp) if n.startswith("desktop_settings.json") and n != "desktop_settings.json"]
        self.assertTrue(kept, "the unreadable file is kept for recovery")

    def test_wrong_types_in_file_fall_back_to_defaults(self):
        with open(os.path.join(self.tmp, "desktop_settings.json"), "w") as f:
            json.dump({"auto_approve": "true", "close_to_tray": True, "unknown": 1}, f)
        s = DesktopSettings(self.tmp)
        self.assertIs(s.get("auto_approve"), False)
        self.assertIs(s.get("close_to_tray"), True)


@unittest.skipUnless(HAVE_QT, "PyQt6 not installed")
class TestSingleInstance(unittest.TestCase):
    def test_second_launch_activates_first(self):
        from PyQt6.QtCore import QCoreApplication, QElapsedTimer

        from app.single_instance import SingleInstance

        app = QCoreApplication.instance() or QCoreApplication([])
        name = f"prometheus-test-{os.getpid()}"
        first = SingleInstance(name)
        self.assertFalse(first.already_running())
        self.assertTrue(first.listen())
        hits = []
        first.activated.connect(lambda: hits.append(1))
        self.assertTrue(SingleInstance(name).already_running())
        t = QElapsedTimer()
        t.start()
        while not hits and t.elapsed() < 3000:
            app.processEvents()
        first.close()
        self.assertEqual(hits, [1])


class TestImport(unittest.TestCase):
    def setUp(self):
        from app import migration

        self.m = migration
        self.src, self.dst = tempfile.mkdtemp(), tempfile.mkdtemp()
        files = {"memory_graph.json": '{"facts": [1]}', "audit.jsonl": '{"a":1}\n', "sessions/s1.json": "[]", "skills.json": "{broken", ".env": "GROQ_API_KEY=secret"}
        for rel, body in files.items():
            os.makedirs(os.path.dirname(os.path.join(self.src, rel)), exist_ok=True)
            with open(os.path.join(self.src, rel), "w") as f:
                f.write(body)
        with open(os.path.join(self.dst, "memory_graph.json"), "w") as f:
            f.write('{"facts": ["old"]}')

    def snapshot(self, root):
        out = {}
        for d, _, names in os.walk(root):
            for n in names:
                with open(os.path.join(d, n)) as f:
                    out[os.path.relpath(os.path.join(d, n), root)] = f.read()
        return out

    def test_import_backs_up_copies_verifies_and_leaves_source_alone(self):
        before = self.snapshot(self.src)
        plan = self.m.plan(self.src, self.dst)
        self.assertIn("skills.json", plan.invalid)
        self.assertTrue(plan.skipped_env)
        self.assertEqual(plan.replaces, ["memory_graph.json"])
        backup = self.m.apply(plan)
        with open(os.path.join(backup, "memory_graph.json")) as f:
            self.assertIn("old", f.read())
        after = self.snapshot(self.dst)
        self.assertEqual(after["memory_graph.json"], '{"facts": [1]}')
        self.assertIn(os.path.join("sessions", "s1.json"), after)
        self.assertNotIn(".env", after, "keys are never copied")
        self.assertNotIn("skills.json", after, "unreadable state is not imported")
        self.assertEqual(self.snapshot(self.src), before, "the source is never changed")

    def test_failed_copy_rolls_back(self):
        plan = self.m.plan(self.src, self.dst)
        real = self.m._sha
        calls = {"n": 0}

        def flaky(path):
            calls["n"] += 1
            if path.endswith(".importing") and calls["n"] > 4:
                return "mismatch"
            return real(path)

        self.m._sha = flaky
        try:
            with self.assertRaises(self.m.MigrationError):
                self.m.apply(plan)
        finally:
            self.m._sha = real
        after = self.snapshot(self.dst)
        self.assertEqual(after["memory_graph.json"], '{"facts": ["old"]}')
        self.assertFalse([k for k in after if k.endswith(".importing") or k.startswith("sessions")])

    def test_refuses_same_folder_and_empty_folder(self):
        with self.assertRaises(self.m.MigrationError):
            self.m.plan(self.dst, self.dst)
        with self.assertRaises(self.m.MigrationError):
            self.m.plan(tempfile.mkdtemp(), self.dst)


class TestChildPython(unittest.TestCase):
    """The packaged exe must act as Python for the core's child processes (run_code, Forge tests)."""

    def test_script_and_module_forms(self):
        from app.launcher import _child_python

        tmp = tempfile.mkdtemp()
        script = os.path.join(tmp, "child.py")
        out = os.path.join(tmp, "out.txt")
        with open(script, "w") as f:
            f.write("import sys\nopen(sys.argv[1], 'w').write('ran')\nsys.exit(3)\n")
        saved = list(sys.argv)
        try:
            self.assertEqual(_child_python(["Prometheus.exe", "-I", script, out]), 3)
            with open(out) as f:
                self.assertEqual(f.read(), "ran")
            self.assertIsNone(_child_python(["Prometheus.exe"]))
            self.assertIsNone(_child_python(["Prometheus.exe", "--self-test=x"]))
            self.assertEqual(_child_python(["Prometheus.exe", "-m", "json.tool", "--help"]), 0)
        finally:
            sys.argv = saved


@unittest.skipUnless(HAVE_QT, "PyQt6 not installed")
class TestLauncherScript(unittest.TestCase):
    def test_launcher_run_as_a_script_passes_its_self_test(self):
        # The source-mode "start at sign-in" entry runs app/launcher.py directly; app/platform must
        # not hide the standard library's platform module, and the self-test must never block.
        tmp = tempfile.mkdtemp()
        env = dict(os.environ, PROMETHEUS_HOME=os.path.join(tmp, "h"), PROMETHEUS_WORKSPACE=os.path.join(tmp, "w"))
        for k in KNOWN_KEYS:
            env.pop(k, None)
        report = os.path.join(tmp, "r.json")
        r = subprocess.run([sys.executable, os.path.join(ROOT, "app", "launcher.py"), f"--self-test={report}"], env=env, capture_output=True, text=True, timeout=180, cwd=tmp)
        self.assertTrue(os.path.exists(report), r.stderr[-2000:])
        with open(report) as f:
            out = json.load(f)
        self.assertTrue(out["ok"], out)
        self.assertEqual(r.returncode, 0)
        self.assertEqual(out["calc"]["results"]["value"], 25.4)

    def test_queued_import_runs_at_start_before_the_core_loads(self):
        tmp = tempfile.mkdtemp()
        home, src = os.path.join(tmp, "h"), os.path.join(tmp, "old")
        os.makedirs(home)
        os.makedirs(os.path.join(src, "sessions"))
        with open(os.path.join(src, "memory_graph.json"), "w") as f:
            json.dump({"facts": [], "marker": "imported"}, f)
        with open(os.path.join(src, "sessions", "s.json"), "w") as f:
            f.write("[]")
        with open(os.path.join(home, "desktop_settings.json"), "w") as f:
            json.dump({"pending_import": src}, f)
        env = dict(os.environ, PROMETHEUS_HOME=home, PROMETHEUS_WORKSPACE=os.path.join(tmp, "w"))
        r = subprocess.run([sys.executable, "-m", "app.launcher", f"--self-test={os.path.join(tmp, 'r.json')}"], env=env, capture_output=True, text=True, timeout=180, cwd=ROOT)
        self.assertEqual(r.returncode, 0, r.stderr[-2000:])
        with open(os.path.join(home, "memory_graph.json")) as f:
            self.assertIn("imported", f.read(), "the core kept the imported memory")
        self.assertTrue(os.path.exists(os.path.join(home, "sessions", "s.json")))
        with open(os.path.join(home, "desktop_settings.json")) as f:
            self.assertEqual(json.load(f)["pending_import"], "", "an import is attempted once")


SMOKE = textwrap.dedent(
    """
    import json, os, sys
    sys.path.insert(0, {root!r})
    from PyQt6.QtCore import QTimer
    from PyQt6.QtWidgets import QApplication
    import app.application as A
    out = {{}}
    def check():
        app = QApplication.instance()
        win = [w for w in app.topLevelWidgets() if w.__class__.__name__ == "MainWindow"][0]
        out["pages"] = list(win.pages)
        errors = []
        for name in win.pages:
            win.go(name)
            app.processEvents()
            msg = win.statusBar().currentMessage()
            if msg.startswith("Could not refresh"):
                errors.append(msg)
        out["errors"] = errors
        # A dangerous tool must still raise an approval card and wait; denying it is passed to the worker.
        comp = win.companion
        class W:
            answer = None
            def provide_confirmation(self, ok): self.answer = ok
            def isRunning(self): return True
            def request_stop(self): pass
        comp.worker = W()
        comp._confirm("write_file", json.dumps({{"path": "x.txt", "content": "<b>hi</b>"}}))
        out["card"] = comp.card is not None
        comp.card.answered.emit(False)
        out["denied_passed"] = comp.worker.answer is False
        # a read-only Forge mission refuses a write before any card is shown
        comp.conv["mission"] = {{"id": "m1", "discipline": "architect", "project": "p"}}
        comp.worker = W()
        comp._confirm("write_file", json.dumps({{"path": "x.txt", "content": "x"}}))
        out["architect_refused"] = comp.card is None and comp.worker.answer is False
        comp.conv.pop("mission")
        comp.worker = None
        # conversations: new, rename, delete (no dialogs)
        comp.messages.append({{"role": "user", "content": "first message"}})
        comp._save()
        first = comp.conv["id"]
        comp.new_conversation()
        out["new_conv"] = comp.conv["id"] != first
        win.conversations.rename(first, "Renamed")
        out["renamed"] = win.conversations.get(first)["title"] == "Renamed"
        out["deleted"] = comp.delete_conversation(first, confirm=False) and win.conversations.get(first) is None
        # feedback: an action's result becomes a toast and stays in the activity centre
        win.notify("Saved", "ok", "detail")
        out["toast"] = len(win.toasts.toasts) >= 1 and win.notifications.items[0]["title"] == "Saved"
        win.toggle_activity()
        out["activity"] = win.activity.isVisible() and win.activity.list.count() > 0
        win.toggle_activity()
        # navigation groups by intent, each section reachable and remembered
        win.go("Obsidian")
        out["last_section"] = win.settings.get("last_section") == "Obsidian" and win.nav.buttons["Obsidian"].isChecked()
        # the section renamed in P5 still opens from links and settings written by older versions
        win.go("Robot arm (simulation)")
        out["legacy_section"] = win.settings.get("last_section") == "Robot arm" and win.nav.buttons["Robot arm"].isChecked()
        win.go("Obsidian")
        # the launch overlay never blocks the window: it closes itself, and skipping finishes it
        from app.ui.launch import LaunchOverlay
        ov = LaunchOverlay(win)
        ov.start()
        ov.finish()
        launch_ok = ov._finished
        # Stellar Genesis through the window: the first start plays the cinematic and records it, skipping
        # twice ends it, a later start of the same version plays the everyday version, and it lands on Home
        win.settings.set("launch_intro_seen", "")
        win.play_launch()
        cine = win.launch.timeline
        launch_ok = launch_ok and cine.mode == "cinematic" and len(win.launch.checks) == 5
        launch_ok = launch_ok and win.settings.get("launch_intro_seen") != ""
        win.launch.skip()
        launch_ok = launch_ok and abs(cine.t - cine.skip_target) < 1e-9
        win.launch.skip()
        launch_ok = launch_ok and win.launch._finished
        win.play_launch()
        launch_ok = launch_ok and win.launch.timeline.mode == "everyday"
        win.launch.finish()
        win.go("Home")
        tgt = win._launch_target()
        launch_ok = launch_ok and (tgt is None or (len(tgt) == 3 and tgt[2] > 10))
        out["launch_ok"] = launch_ok
        # every avatar state has a distinct sign and renders
        from app.ui.sun import SolarGlyph
        g = SolarGlyph(80)
        for st in ("IDLE", "THINKING", "RESEARCHING", "WORKING", "BUILDING", "ADAPTING", "LISTENING", "SPEAKING", "PAUSED", "OFFLINE", "ERROR"):
            g.set_state(st)
            g.grab()
        out["states_ok"] = True
        for st in ("PLANNING", "EXECUTING"):
            g.set_state(st)
            g.grab()
        # ORBIT: plan edits make versions; approval and workflow gates; tool approvals still gate; immersive
        orb = win.orbit
        win.go("ORBIT")
        orb.apply_edit("add_task", title="Research options")
        orb.apply_edit("add_task", title="Write the summary")
        orb.apply_edit("add_dep", before="Research options", after="Write the summary")
        out["orbit_versions"] = orb.session["active_version"] == 3 and len(orb.plan()["deps"]) == 1
        orb.undo()
        out["orbit_undo"] = len(orb.plan()["deps"]) == 0 and orb.session["active_version"] == 4
        out["orbit_build_needs_approval"] = not orb.wf_buttons["build"].isEnabled()
        orb.approve_plan()
        orb.build_workflow()
        wf = orb.session["workflow"]
        out["orbit_workflow"] = [n["status"] for n in wf["nodes"]] == ["ready", "ready"]
        orb.start_workflow()
        out["orbit_go_ahead"] = wf["nodes"][0]["status"] == "awaiting_approval"  # approval-first: nothing runs unasked
        node = wf["nodes"][0]
        orb.worker_kind = node["id"]
        O_ = __import__("app.services.orbit", fromlist=["x"])
        O_.transition(wf, node["id"], "running")
        node["operation"] = "forge:architect"
        orb.worker = W()
        orb._confirm("write_file", json.dumps({{"path": "x.txt", "content": "x"}}))
        out["orbit_architect_refused"] = orb.card is None and orb.worker.answer is False
        node["operation"] = "assistant"
        orb.worker = W()
        orb._confirm("write_file", json.dumps({{"path": "x.txt", "content": "x"}}))
        out["orbit_card"] = orb.card is not None and node["status"] == "awaiting_approval"
        orb.card.answered.emit(False)
        out["orbit_denied"] = orb.worker.answer is False and node["status"] == "running"
        orb.worker, orb.worker_kind = None, ""
        orb.set_immersive(True)
        out["orbit_immersive"] = not win.nav.isVisible() and not win.topbar.isVisible()
        eng = win.pages["Engineering"]
        eng.mode.button(1).setChecked(True)
        eng._mode(1)
        lab = eng.lab
        lab._pick("trajectory")
        lab._done(lab.registry.run("trajectory", **lab.registry.EXAMPLES["trajectory"]))
        out["eng_lab"] = lab.plot_pick.count() >= 5 and "apogee" in lab.out.toPlainText() and "not a measurement" in lab.out.toPlainText()
        out["eng_lab_models"] = lab.models.count() > len(lab.registry.MODELS)
        eng.mode.button(2).setChecked(True)
        eng._mode(2)
        prj = eng.projects
        out["eng_projects_empty"] = prj.body.currentIndex() == 0
        made = prj.store.create("Smoke project", brief="desktop smoke test")
        made = prj.store.add(made["id"], "requirement", {{"text": "apogee", "acceptance": {{"output": "apogee_m", "comparator": ">=", "target": 1, "unit": "km", "model": "trajectory"}}}})
        eng._mode(1)
        lab.refresh_projects()
        lab.project_pick.setCurrentIndex(lab.project_pick.findData(made["id"]))
        res = win.core.engineering_lab("run", model="trajectory", params=lab.registry.EXAMPLES["trajectory"], record=True, title="smoke", project_id=made["id"], requirements=["R1"])
        eng._mode(2)
        prj._select(made["id"])
        out["eng_projects"] = (res.get("status") == "success" and prj.body.currentIndex() == 1 and prj.lists["link"].count() == 1
                               and "met" in prj.lists["requirement"].item(0).text() and lab.project_pick.count() == 2)
        prj.lists["requirement"].setCurrentRow(0)
        out["eng_projects_detail"] = "Assessment: met" in prj.detail.toPlainText() and "not by a physical measurement" in prj.detail.toPlainText()
        out["orbit_hud"] = orb.hud.track.isVisible() and orb.hud.composer.isVisible() and not orb.top_bar.isVisible() and not orb.right.isVisible() and orb.universe.hud.reserve() == (orb.hud.TOP, orb.hud.BOTTOM)
        orb.hud.conv_btn.click()
        out["orbit_hud_conversation"] = orb.right.isVisible() and orb.hud.conv_btn.isChecked()
        win.go("Home")
        out["orbit_immersive_exit"] = win.nav.isVisible() and not orb.immersive and orb.top_bar.isVisibleTo(orb) and not orb.hud.track.isVisibleTo(orb) and orb.universe.hud.reserve() == (0, 0)
        win.go("ORBIT")
        orb.toggle_view()
        out["orbit_outline"] = orb.views.currentWidget() is orb.outline and orb.outline.topLevelItemCount() >= 1
        orb.toggle_view()
        orb.universe.set_env("operations", user=True)
        out["orbit_universe"] = orb.universe.env == "operations" and orb.session.get("environment") == "operations" and "operations" in orb.universe.panels and orb.universe.panels["operations"].isVisible()
        out["orbit_stagebar"] = "CURRENT" not in orb.universe.stage_bar.buttons["overview"].text() and len(orb.universe.stage_bar.buttons) == 7
        orb.universe.set_env("command", user=True)
        reopened = orb.store.get(orb.session["id"])
        out["orbit_recovered"] = reopened is not None and reopened["workflow"]["nodes"][0]["status"] == "paused"
        # one speech service for the whole app; its controls live in Settings, Voice
        out["speech_shared"] = win.companion.tts is win.speech and win.orbit.tts is win.speech and win.settings_page.spoken.speech is win.speech
        out["speech_engine_decided"] = win.settings.get("speech_engine") in ("local", "microsoft")
        out["dangerous"] = win.core.is_dangerous("write_file") and win.core.is_dangerous("execute_shell")
        out["auto_default"] = win.settings.get("auto_approve")
        print("RESULT" + json.dumps(out))
        win.quit()
    _orig = QApplication.exec
    QApplication.exec = lambda self: (QTimer.singleShot(1500, check), _orig())[1]
    sys.exit(A.main(["prometheus"]))
    """
)


@unittest.skipUnless(HAVE_QT, "PyQt6 not installed")
class TestWindowSmoke(unittest.TestCase):
    def test_every_page_opens_and_approvals_still_gate_tools(self):
        tmp = tempfile.mkdtemp()
        env = dict(os.environ, PROMETHEUS_HOME=os.path.join(tmp, "home"), PROMETHEUS_WORKSPACE=os.path.join(tmp, "ws"), QT_QPA_PLATFORM="offscreen")
        for k in KNOWN_KEYS:
            env.pop(k, None)
        script = os.path.join(tmp, "smoke.py")
        with open(script, "w", encoding="utf-8") as f:
            f.write(SMOKE.format(root=ROOT))
        r = subprocess.run([sys.executable, script], env=env, capture_output=True, text=True, timeout=180, cwd=tmp)
        line = next((l for l in r.stdout.splitlines() if l.startswith("RESULT")), None)
        self.assertIsNotNone(line, f"no result; exit {r.returncode}\n{r.stdout[-2000:]}\n{r.stderr[-3000:]}")
        out = json.loads(line[6:])
        # the 11 original sections are all still there, plus Home (Renaissance) and the Cockpit
        self.assertEqual(set(out["pages"]), {"Home", "Cockpit", "Companion", "ORBIT", "Memory", "Engineering", "Forge", "Workspace", "Reminders & tasks", "Obsidian", "Robot arm", "Reflection", "Trust & safety", "Settings"})
        self.assertEqual(out["errors"], [])
        self.assertTrue(out["card"])
        self.assertTrue(out["denied_passed"])
        self.assertTrue(out["architect_refused"])
        self.assertTrue(out["new_conv"] and out["renamed"] and out["deleted"])
        self.assertTrue(out["toast"] and out["activity"] and out["last_section"])
        self.assertTrue(out["legacy_section"], "a saved 'Robot arm (simulation)' must open the Robot arm page")
        self.assertTrue(out["launch_ok"] and out["states_ok"])
        for k in ("orbit_versions", "orbit_undo", "orbit_build_needs_approval", "orbit_workflow", "orbit_go_ahead", "orbit_architect_refused", "orbit_card", "orbit_denied", "orbit_immersive", "orbit_immersive_exit", "orbit_outline", "orbit_recovered", "speech_shared", "speech_engine_decided", "orbit_universe", "orbit_stagebar", "orbit_hud", "orbit_hud_conversation", "eng_lab", "eng_lab_models", "eng_projects_empty", "eng_projects", "eng_projects_detail"):
            self.assertTrue(out[k], k)
        self.assertTrue(out["dangerous"])
        self.assertFalse(out["auto_default"])
        self.assertEqual(r.returncode, 0, r.stderr[-2000:])
        # nothing was written next to the source code
        self.assertFalse(os.path.exists(os.path.join(tmp, "home", ".env")))


if __name__ == "__main__":
    unittest.main()
