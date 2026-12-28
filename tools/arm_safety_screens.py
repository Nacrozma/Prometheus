"""Screenshots of Robot arm → Controller link in the real Prometheus Desktop window, one per safety state (P5).

The controller is the SIMULATED one (firmware model, real time); every screenshot shows the "SIMULATED CONTROLLER ·
NOT HARDWARE" badge. Each state is reached through the real path, never painted: connect, the arm dialog, arming,
E-STOP, the acknowledge dialog, re-arm required, the hardware e-stop loop opening, a frozen window tripping the
dead man (watchdog fault), and a brown-out reboot (hardware fault).

    xvfb-run -s "-screen 0 1600x1000x24" python tools/arm_safety_screens.py docs/screenshots/arm-safety

Uses throwaway data folders (sets PROMETHEUS_HOME / PROMETHEUS_WORKSPACE itself).
"""

from __future__ import annotations

import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "docs", "screenshots", "arm-safety"))
tmp = tempfile.mkdtemp(prefix="prometheus-armshots-")
os.environ["HOME"] = tmp
os.environ["PROMETHEUS_HOME"] = os.path.join(tmp, ".prometheus")
os.environ["PROMETHEUS_WORKSPACE"] = os.path.join(tmp, "Documents", "Prometheus Workspace")
for k in ("OPENROUTER_API_KEY", "GROQ_API_KEY", "CEREBRAS_API_KEY", "MISTRAL_API_KEY", "ANTHROPIC_API_KEY"):
    os.environ.pop(k, None)
os.makedirs(os.environ["PROMETHEUS_WORKSPACE"], exist_ok=True)
sys.path.insert(0, ROOT)
os.chdir(tmp)

from PyQt6.QtCore import QTimer  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402

import app.application as A  # noqa: E402
import arm_bridge as br  # noqa: E402

os.makedirs(OUT, exist_ok=True)
CHECKS = {"area": True, "estop": True, "supply": True, "hold": True}


def shoot(widget, name: str) -> None:
    QApplication.processEvents()
    widget.grab().save(os.path.join(OUT, f"{name}.png"))
    print("shot", name)


def run(win) -> None:
    dlg = getattr(win, "onboarding", None)
    if dlg is not None and dlg.isVisible():
        dlg.accept()
    page = win.pages["Robot arm"]
    view = page.controller
    win.go("Robot arm")
    page.show_view(1)
    sim_index = view.target.findData("sim")
    view.target.setCurrentIndex(sim_index)

    def link():
        return view.worker.link

    def fw():
        return link().transport.inner.firmware

    def now():
        return link().transport.inner.now()

    def arm_dialog():
        from app.ui.pages.arm_controller import ArmDialog
        d = ArmDialog(True, win)
        for k in ("area", "estop", "supply"):
            d.checks[k].setChecked(True)
        d.operator.setText("Sample Operator")
        d.word.setText("AR")
        d.show()
        QTimer.singleShot(500, lambda: (shoot(d, "04-arm-dialog"), d.close()))

    def ack_dialog():
        from app.ui.pages.arm_controller import AckDialog
        s = view.worker.snapshot()
        d = AckDialog(s["label"], s["explanation"], win)
        d.inspected.setChecked(True)
        d.operator.setText("Sample Operator")
        d.show()
        QTimer.singleShot(500, lambda: (shoot(d, "07-ack-dialog"), d.close()))

    def brownout():
        t = link().transport.inner
        t.firmware = br.FirmwareSim(now=t.now(), reset_cause=br.RESET_BROWNOUT)   # the board reboots after a supply dip
        view._run("connect", "sim")

    def freeze():
        link().last_ui = -1e9          # what a frozen window looks like to the worker's dead man

    steps = [
        (1500, lambda: shoot(win, "01-simulation-studio") if page.show_view(0) is None else None),
        (900, lambda: (page.show_view(1), shoot(win, "02-disconnected"))),
        (300, lambda: view._toggle_connect()),
        (1600, lambda: shoot(win, "03-connected-disarmed")),
        (200, arm_dialog),
        (900, lambda: view._run("arm", "Sample Operator", CHECKS)),
        (1500, lambda: shoot(win, "05-armed-idle")),
        (200, lambda: view._estop()),
        (1200, lambda: shoot(win, "06-emergency-stop")),
        (200, ack_dialog),
        (900, lambda: view._run("acknowledge", "Sample Operator")),
        (1300, lambda: shoot(win, "08-rearm-required")),
        (200, lambda: fw().set_estop_loop(False, now())),
        (1300, lambda: shoot(win, "09-estop-loop-open")),
        (200, lambda: fw().set_estop_loop(True, now())),
        (600, lambda: view._run("acknowledge", "Sample Operator")),
        (900, lambda: view._run("arm", "Sample Operator", CHECKS)),
        (1200, freeze),
        (2200, lambda: shoot(win, "10-watchdog-fault")),
        (300, brownout),
        (1800, lambda: shoot(win, "11-hardware-fault")),
        (200, lambda: (win.resize(1100, 720), None)),
        (1200, lambda: shoot(win, "12-small-window")),
        (300, lambda: (print("SHOTS DONE", OUT), win.quit())),
    ]

    def step(i=0):
        if i >= len(steps):
            return
        delay, fn = steps[i]

        def go():
            fn()
            step(i + 1)
        QTimer.singleShot(delay, go)

    step()


_orig = QApplication.exec


def patched(self):
    win = next(w for w in QApplication.topLevelWidgets() if w.__class__.__name__ == "MainWindow")
    win.resize(1440, 900)
    QTimer.singleShot(15000, lambda: run(win))     # after the first-run launch sequence
    return _orig()


QApplication.exec = patched
sys.exit(A.main(["prometheus"]))
