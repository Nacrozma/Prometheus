"""Start Prometheus Desktop: decide paths, load keys, enforce one instance, import the core, show the window."""

from __future__ import annotations

import faulthandler
import os
import sys
import traceback
from datetime import datetime

from . import APP_ID, APP_NAME, __version__


def make_icon():
    """The solar orb as a small painted icon (no image file needed)."""
    from PyQt6.QtCore import QPointF, Qt
    from PyQt6.QtGui import QColor, QIcon, QPainter, QPixmap, QRadialGradient

    icon = QIcon()
    for size in (16, 24, 32, 48, 64, 128, 256):
        pm = QPixmap(size, size)
        pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        c = QPointF(size / 2, size / 2)
        g = QRadialGradient(c, size / 2)
        g.setColorAt(0.0, QColor("#FFF4C2"))
        g.setColorAt(0.45, QColor("#FFB300"))
        g.setColorAt(0.8, QColor("#E65100"))
        g.setColorAt(1.0, QColor(230, 81, 0, 0))
        p.setBrush(g)
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(c, size / 2, size / 2)
        p.end()
        icon.addPixmap(pm)
    return icon


def load_keys(data_dir: str, creds, source_dir: str = "") -> None:
    """Keys into the environment: .env files first (the same ones the core reads), so a key there
    wins over the credential store; stored keys only fill the gaps."""
    try:
        from dotenv import load_dotenv

        for env_file in dict.fromkeys([os.path.join(data_dir, ".env")] + ([os.path.join(source_dir, ".env")] if source_dir else [])):
            if os.path.isfile(env_file):
                load_dotenv(env_file, override=False)
    except ImportError:
        pass
    creds.load_into_environ()


def _crash_log(data_dir: str, text: str) -> str:
    path = os.path.join(data_dir or os.path.expanduser("~"), "desktop_crash.log")
    try:
        with open(path, "a", encoding="utf-8") as f:
            f.write(f"\n=== {datetime.now().isoformat(timespec='seconds')} {APP_NAME} {__version__} ===\n{text}\n")
    except OSError:
        pass
    return path


def _run_pending_import(settings, data_dir: str) -> str:
    """Import queued in Settings → Data. Runs before the core is imported, so nothing it holds in
    memory can overwrite the imported files."""
    source = settings.get("pending_import")
    if not source:
        return ""
    settings.set("pending_import", "")  # one attempt only, whatever happens
    from . import migration

    try:
        plan = migration.plan(source, data_dir)
        backup = migration.apply(plan)
    except migration.MigrationError as e:
        return f"Data import from {source} did not run: {e}"
    return f"Imported {len(plan.files)} files from {source}." + (f" Replaced files were backed up to {backup}." if backup else "")


def _self_test_projects(core) -> dict:
    """Engineering projects: list the user's (read only), then a full round trip in a throwaway folder (the user's data
    is never written by the self-test)."""
    import os
    import tempfile

    try:
        from eng import experiments, projects

        listing = projects.ProjectStore(os.path.join(core.p.ENG_DIR, "projects")).list()   # reads only
        with tempfile.TemporaryDirectory() as tmp:
            exps = experiments.ExperimentStore(os.path.join(tmp, "experiments"))
            store = projects.ProjectStore(os.path.join(tmp, "projects"))
            p = store.create("self-test")
            p = store.add(p["id"], "requirement", {"text": "ratio", "acceptance": {"output": "p0_over_p", "comparator": "within", "target": 7.8244, "unit": "-", "tolerance": 1e-3}})
            rec = exps.run("isentropic", {"M": 2}, title="self-test", project=p["id"])
            p = store.link_experiment(p["id"], exps, rec["id"], requirements=["R1"])
            verdict = projects.assess(projects.ProjectStore(os.path.join(tmp, "projects")).get(p["id"]), exps)[0]["verdict"]
            files = projects.export(p, exps, os.path.join(tmp, "export"), tmp)
            exported = os.path.isfile(files["json"]) and os.path.isfile(files["md"])
            from eng import compare   # P3: a comparison of stored runs, recomputed and verified
            other = exps.run("isentropic", {"M": 2.5}, title="self-test 2")
            cmp = compare.compare_experiments(exps, [rec["id"], other["id"]])
            compared = cmp["changed_inputs"] == ["M"] and compare.verify(cmp, exps)["reproduced"] is True
            # P4: a study runs through the registry, a suggestion comes from the catalogue, a proposal needs a person
            from eng import advisor, registry
            sweep = registry.run("parameter_sweep", model="isentropic", parameter="M", values=[1.0, 2.0], outputs=["T0_over_T"])
            studied = sweep.get("status") == "success" and abs(sweep["results"]["table"][1]["outputs"]["T0_over_T"] - 1.8) < 1e-12
            suggested = advisor.suggest_models("stagnation pressure ratio", {"output": "p0_over_p", "comparator": ">=",
                                                                             "target": 7, "unit": "-"})[0]["model"] == "isentropic"
            store.propose(p["id"], "assumption", {"text": "calorically perfect air"}, source="assistant")
            try:
                store.accept_proposal(p["id"], "P1", source="assistant")
                guarded = False
            except Exception:
                guarded = True
            accepted = store.accept_proposal(p["id"], "P1", source="self-test")["assumptions"][0]["origin"]["proposal"] == "P1"
            intelligence = studied and suggested and guarded and accepted
        return {"ok": verdict == "met" and exported and compared and intelligence, "user_projects": len(listing["projects"]),
                "unreadable": len(listing["unreadable"]), "round_trip_verdict": verdict, "comparison_reproduced": compared,
                "study_ran": studied, "model_suggested": suggested, "proposal_needs_a_person": guarded and accepted}
    except Exception as e:  # reported, not hidden
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}


def _self_test_arm() -> dict:
    """P5: the arm safety bench against the firmware model, and the desktop link's refusal to arm without a person.
    Simulation only: says nothing about a board."""
    try:
        import arm_bridge as br
        from app.services import arm_link
        from eng import hil

        rep = hil.run_bench(br.SimTransport())
        t = br.SimTransport()
        link = arm_link.ArmLink(opener=lambda target: t, clock=lambda: t.now)
        link.connect(arm_link.SIM_TARGET)
        refused = not link.arm("", {"area": True})["ok"] and t.firmware.state == br.STATE_DISARMED
        _, why = arm_link.list_targets()           # lists ports without opening one; proves pyserial is bundled
        return {"ok": bool(rep.passed and refused and not why), "bench_checks": len(rep.checks), "bench": rep.counts(),
                "evidence": rep.evidence_class, "arm_without_person_refused": refused, "serial_ports_listable": not why,
                "serial_note": why}
    except Exception as e:  # reported, not hidden
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}


def _self_test_presence() -> dict:
    """Presence: the voice phase machine refuses the microphone in Private mode, the end-of-request detector works,
    the bundled wake-word runtime (sherpa-onnx) loads, and the echo canceller used for barge-in learns a simulated
    echo path. Models are downloaded on demand, so not checked here."""
    try:
        import numpy as np

        from app.services.presence import echo, hotkey, models, state as S, vad

        p = S.VoicePipeline(wake_enabled=True)
        p.send("private_on")
        refused = not p.send("talk_pressed").accepted and p.phase == S.PRIVATE
        ep = vad.Endpointer()
        for i in range(60):
            ep.feed(i < 20)
        runtime, why = models.runtime_available()
        e = vad.EnergyVad()
        quiet = not e.is_speech(np.zeros(vad.WINDOW, dtype=np.float32))
        rng = np.random.default_rng(1)
        x = (rng.standard_normal(16000 * 2) * 0.1).astype(np.float32)
        path = np.zeros(800, np.float32)
        path[[160, 400, 700]] = (0.6, -0.3, 0.1)
        mic = np.convolve(x, path)[:len(x)].astype(np.float32)
        aec = echo.EchoCanceller(block=320, taps=320 * 13)
        before = after = 0.0
        for i in range(0, len(x) - 320 + 1, 320):
            res, _ey, _ee = aec.process(x[i:i + 320], mic[i:i + 320])
            if i >= len(x) // 2:
                before += float(np.mean(mic[i:i + 320] ** 2))
                after += float(np.mean(res.astype(np.float64) ** 2))
        erle_db = round(10 * float(np.log10(before / max(after, 1e-20))), 1)
        return {"ok": bool(refused and ep.result == "ended" and runtime and quiet and erle_db > 20),
                "private_refuses_mic": refused, "endpoint": ep.result, "wake_runtime": runtime,
                "wake_runtime_note": why, "shortcut_backend": hotkey.backend_name()[0], "echo_reduction_db": erle_db}
    except Exception as e:  # reported, not hidden
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}


def _self_test(app, win, core, paths, out_path: str) -> int:
    import json

    report = {"version": __version__, "frozen": bool(getattr(sys, "frozen", False)), "pages": {}, "data_dir": paths.data_dir}
    for name in win.pages:
        win.go(name)
        app.processEvents()
        msg = win.statusBar().currentMessage()
        report["pages"][name] = "error: " + msg if msg.startswith("Could not refresh") else "ok"
    report["tools"] = len(core.tool_names())
    report["dangerous_gated"] = all(core.is_dangerous(t) for t in ("write_file", "execute_shell", "run_code_forge", "apply_pending_patch"))
    report["calc"] = core.dispatch("engineering_calc", calc="convert_units", params={"value": 1, "from_unit": "in", "to_unit": "mm"})
    report["router_configured"] = bool(core.router.configured)
    report["eng_projects"] = _self_test_projects(core)
    report["arm_safety"] = _self_test_arm()
    report["presence"] = _self_test_presence()
    report["ok"] = (all(v == "ok" for v in report["pages"].values()) and report["dangerous_gated"] and report["eng_projects"].get("ok") is True
                    and report["arm_safety"].get("ok") is True and report["presence"].get("ok") is True)
    win.quit()
    core.shutdown()
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2, default=str)
    return 0 if report["ok"] else 2


def main(argv=None) -> int:
    argv = list(sys.argv if argv is None else argv)
    # --self-test=RESULT.json: start everything offscreen, check it, write a report and exit.
    # Used by the installer CI to prove the packaged app starts; touches only the folders given
    # by PROMETHEUS_HOME / PROMETHEUS_WORKSPACE (the CI sets throwaway ones).
    self_test = next((a.split("=", 1)[1] for a in argv if a.startswith("--self-test=")), "")
    if self_test:
        os.environ["QT_QPA_PLATFORM"] = "offscreen"
    from PyQt6.QtCore import Qt, QTimer
    from PyQt6.QtGui import QSurfaceFormat
    from PyQt6.QtWidgets import QApplication, QMessageBox, QSplashScreen

    # The orb needs a 3.3 core profile; it must be set before the application exists.
    fmt = QSurfaceFormat()
    fmt.setVersion(3, 3)
    fmt.setProfile(QSurfaceFormat.OpenGLContextProfile.CoreProfile)
    QSurfaceFormat.setDefaultFormat(fmt)

    app = QApplication(argv)
    app.setApplicationName(APP_NAME)
    app.setOrganizationName(APP_NAME)
    app.setApplicationVersion(__version__)
    app.setDesktopFileName(APP_ID)
    app.setQuitOnLastWindowClosed(False)  # the tray may keep us alive; MainWindow quits explicitly

    from .single_instance import SingleInstance

    instance = SingleInstance(None if not self_test else f"prometheus-self-test-{os.getpid()}")
    if instance.already_running():
        return 0  # the running window was asked to come forward
    instance.listen()

    from . import bootstrap
    from .credentials import CredentialStore
    from .platform import current
    from .settings import DesktopSettings
    from .ui import theme

    app.setStyleSheet(theme.QSS)
    icon = make_icon()
    app.setWindowIcon(icon)
    platform = current()

    # Desktop settings live in the data folder, which depends on the environment and on any
    # existing source-checkout data, so resolve once without a chosen workspace, then again with it.
    first = bootstrap.resolve_paths(platform)
    settings = DesktopSettings(first.data_dir)
    paths = bootstrap.resolve_paths(platform, settings.get("workspace"))
    import_note = _run_pending_import(settings, paths.data_dir)
    bootstrap.apply(paths)
    try:
        faulthandler.enable(open(os.path.join(paths.data_dir, "desktop_faults.log"), "a"))
    except OSError:
        pass

    # spoken replies: decide the engine once (an upgrade keeps 2.2.0's Microsoft voice; a fresh install is local)
    try:
        from gui_config import AppConfig
        from .services.speech import resolve_preferences

        legacy = AppConfig()
        resolve_preferences(settings, {k: legacy.get(k) for k in ("voice", "speech_enabled", "speech_rate")}, upgraded=bool(settings.get("first_run_done")))
    except Exception as e:  # never block start-up on this; the Voice settings show the state
        print(f"[speech] preferences not resolved: {type(e).__name__}: {e}")

    creds = CredentialStore()
    load_keys(paths.data_dir, creds, bootstrap.SOURCE_DIR if not bootstrap.frozen() else "")

    splash = QSplashScreen(icon.pixmap(256, 256))
    splash.showMessage(f"{APP_NAME} is waking up…", Qt.AlignmentFlag.AlignBottom | Qt.AlignmentFlag.AlignHCenter, Qt.GlobalColor.white)
    splash.show()
    app.processEvents()

    try:
        from .services.core import Core

        core = Core()
        from .ui.main_window import MainWindow

        win = MainWindow(core, settings, creds, platform, paths, bootstrap.frozen(), icon)
    except Exception:
        text = traceback.format_exc()
        log = _crash_log(paths.data_dir, text)
        splash.close()
        if self_test:  # no dialogs in a headless check: report and exit
            import json

            with open(self_test, "w", encoding="utf-8") as f:
                json.dump({"ok": False, "error": text.strip().splitlines()[-1], "log": log}, f, indent=2)
            return 1
        QMessageBox.critical(None, f"{APP_NAME} could not start", f"{text.strip().splitlines()[-1]}\n\nDetails were written to {log}.")
        return 1

    if self_test:
        return _self_test(app, win, core, paths, self_test)
    instance.activated.connect(win.show_and_raise)
    if import_note:
        win.statusBar().showMessage(import_note, 0)
    if settings.load_error:
        win.statusBar().showMessage(f"Desktop settings were unreadable and were reset: {settings.load_error}", 0)
    win.show()
    splash.finish(win)
    win.play_launch()
    if not settings.get("first_run_done"):
        settings.set("first_run_done", True)
        from .ui.onboarding import Onboarding

        # opened (window-modal, non-blocking) once the event loop runs, after the launch sequence
        win.onboarding = Onboarding(core, creds, paths, win)
        win.onboarding.finished.connect(lambda _: (win.go("Home"), win.pages["Home"].refresh()))
        win.after_launch.append(win.onboarding.open)
        if not core.router.configured:
            win.statusBar().showMessage("No model provider yet: add a key in Settings → Providers, or start Ollama.", 0)

    def excepthook(t, v, tb):
        _crash_log(paths.data_dir, "".join(traceback.format_exception(t, v, tb)))
        sys.__excepthook__(t, v, tb)

    sys.excepthook = excepthook
    code = app.exec()
    core.shutdown()
    instance.close()
    return code
