"""Screenshots of the real Cockpit and floating orb (visual parity with the mockup).

Runs the actual application against throwaway data folders and seeds sample data through the same stores a
person would use (conversations, memory, scheduler, engineering projects and experiments). Each state is
driven through the Companion's real signals and handlers, the same way the app drives them; nothing is drawn
by this script. Two things are staged and are labelled as such in docs/PROMETHEUS_COMMAND_VISUAL_REPORT.md:

* the model router is swapped for a stand-in that reports "groq · llama-3.3-70b" as configured (no request is
  ever sent; nothing here calls a model), except for the "disconnected" shots, which use the real router with
  no key;
* the Companion's worker is a stand-in that reports "running" for the busy states, as in
  tools/renaissance_screens.py.

    xvfb-run -s "-screen 0 1920x1200x24" python tools/cockpit_screens.py docs/screenshots/prometheus-command
"""

from __future__ import annotations

import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "docs", "screenshots", "prometheus-command"))
ONLY = set(sys.argv[2].split(",")) if len(sys.argv) > 2 else set()
tmp = tempfile.mkdtemp(prefix="prometheus-cockpit-")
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

os.makedirs(OUT, exist_ok=True)
DROPPED = os.path.join(os.environ["PROMETHEUS_WORKSPACE"], "bracket_v3.step")


class StagedRouter:
    """Stand-in for the router in staged shots: reports a configured provider; any model call raises."""
    configured = True
    error = ""
    provider = "groq"
    default_model = "llama-3.3-70b-versatile"
    last_used_provider = "groq"
    last_used_model = "llama-3.3-70b-versatile"
    active_providers = ["groq"]
    _clients: dict = {}

    def _ranked_candidates(self):
        return ["groq"]

    def cooldowns_remaining(self):
        return {}

    def usage_summary(self):
        return {}

    def __getattr__(self, name):
        raise RuntimeError("staged router for screenshots: no model is called")


class Worker:
    """Stand-in worker (as tools/renaissance_screens.py): reports running; stop requests are recorded."""
    answer = None
    stopped = False

    def provide_confirmation(self, ok):
        self.answer = ok

    def isRunning(self):
        return not self.stopped

    def request_stop(self):
        self.stopped = True


def seed(win) -> None:
    core = win.core
    for fact, kind in (("The bench supply is limited to 3 A.", "fact"), ("Prefer SI units with three significant figures.", "preference"),
                       ("Decided to use 6061-T6 for the wall bracket.", "decision")):
        core.dispatch("update_memory", fact=fact, kind=kind, importance=0.7)
    core.dispatch("schedule_task", when="3h", text="Order M10 8.8 bolts for the bracket")
    core.dispatch("schedule_task", when="48h", text="Calibrate the scale", recurring=True)
    store = win.conversations
    store.create([{"role": "user", "content": "Size the nozzle for a 2 kN hobby motor."}, {"role": "assistant", "content": "A throat of about 11 mm gives the 2 kN at 20 bar."}], title="Rocket nozzle sizing")
    store.create([{"role": "user", "content": "Timer for the garden irrigation?"}, {"role": "assistant", "content": "Twice a day for 12 minutes."}], title="Garden irrigation timer")
    c = store.create([{"role": "user", "content": "What preload does an M10 8.8 bolt take for the bracket?"},
                      {"role": "assistant", "content": "An **M10 8.8** bolt takes a preload of about 34 kN at 75 % of proof load. With two bolts the joint keeps 2.4 kN clamp margin at the 5 kN service load."}],
                     title="Bracket stress check")
    win.companion.open_conversation(c["id"])
    from eng import experiments as E
    from eng import projects as P

    ps = P.ProjectStore(os.path.join(core.p.ENG_DIR, "projects"))
    ps.create("Wall bracket", "A 6061-T6 wall bracket for a 5 kN load.")
    ps.create("Hobby arm", "A three-joint desk arm.")
    es = E.ExperimentStore(os.path.join(core.p.ENG_DIR, "experiments"))
    es.create("bolted_joint · M10 8.8", "calculation", model="bolted_joint", validation_status="numerically verified")
    es.create("beam_deflection · 2 kN", "calculation", model="beam_deflection", validation_status="analytically verified")
    with open(DROPPED, "wb") as f:
        f.write(b"ISO-10303-21;\n" + b"0" * 2_100_000)        # a real file of the size the mockup shows


def stage_router(win, on: bool) -> None:
    h = win.core.p.llm_router
    if on:
        if not hasattr(stage_router, "real"):
            stage_router.real = object.__getattribute__(h, "_inner")
        object.__setattr__(h, "_inner", StagedRouter())
    elif hasattr(stage_router, "real"):
        object.__setattr__(h, "_inner", stage_router.real)
    win._update_provider()
    win.cockpit.refresh()


def shoot(win, name: str, widget=None) -> None:
    if ONLY and name not in ONLY:
        return
    QApplication.processEvents()
    (widget or win).grab().save(os.path.join(OUT, f"{name}.png"))


def busy(win, on: bool) -> None:
    cp = win.companion
    cp.worker = Worker() if on else None
    cp.busy_changed.emit(on)


def reset(win) -> None:
    cp, ck = win.companion, win.cockpit
    if cp.card is not None:
        cp._answer("write_file", False)
    busy(win, False)
    ck.interrupted = False
    cp.set_state("IDLE")
    ck.input.clear()
    ck.drop.show_ref(None)
    ck._refresh_state()


def states(win):
    cp, ck = win.companion, win.cockpit
    reply = cp.messages[-1]["content"]

    def idle():
        reset(win)
        # what happened earlier in this sample session, through the same signals the Companion emits
        win.notifications.add("Providers reconnected", "groq", "ok", "Settings")
        cp.activity.emit("you", "You asked: preload for the bracket bolts")
        cp.tool_result.emit("engineering_lab", "success")
        cp.approval.emit("approved", "write_file")
        win.notifications.add("Reminder", "Order M10 8.8 bolts for the bracket", "accent", "Reminders & tasks")
        ck.reference(DROPPED)
        cp.reply_text.emit(reply)

    def listening():
        reset(win)
        ck.reference(DROPPED)
        cp.set_state("LISTENING")
        ck._mic(True)
        ck.input.setText("check the bracket at two kilo newtons")
        for lv in (0.2, 0.7, 0.55):
            cp.audio_level.emit(lv)

    def thinking():
        reset(win)
        ck._mic(False)
        cp.activity.emit("you", "You asked: check the bracket at 2 kN")
        busy(win, True)
        cp.set_state("THINKING")
        ck.busy_since -= 4.2
        cp.reply_text.emit("Checking the bracket at 2 kN: running the beam model with the bracket section from the project…")

    def speaking():
        busy(win, False)
        cp.reply_text.emit("At 2 kN the bracket deflects 0.42 mm at the tip and the peak bending stress is 96 MPa, a safety factor of 2.6 on yield for 6061-T6.")
        cp.activity.emit("companion", "Reply finished · 31 words")
        cp._speech_mine = True
        cp.set_state("SPEAKING")
        ck.feed.add("voice", "Speaking the reply")
        for lv in (0.3, 0.8, 0.65):
            cp.audio_level.emit(lv)

    def working():
        reset(win)
        cp._speech_mine = False
        busy(win, True)
        cp._status("ADAPTING SYSTEM LOGIC: engineering_lab")
        cp.reply_text.emit("At 2 kN the bracket deflects 0.42 mm at the tip. I would like to save this result to reports/bracket.md.")
        cp.messages.append({"role": "assistant", "content": "", "tool_calls": [{"id": "x", "type": "function", "function": {"name": "write_file", "arguments": "{}"}}]})
        cp._confirm("write_file", json.dumps({"path": "reports/bracket.md", "content": "# Bracket at 2 kN\n\nTip deflection 0.42 mm.\n"}))
        cp.messages.pop()

    def approval():
        pass                                         # the same state: an approval is waiting (shot under its own name)

    def interrupted():
        ck.interrupt()                               # the real Interrupt: denies the card, stops the worker, stops speech
        busy(win, False)
        cp.set_state("IDLE")

    def fault():
        reset(win)
        cp.last_error = "The provider did not answer in 60 s"
        cp.set_state("ERROR")
        cp.reply_text.emit("No reply: the request to Groq timed out. Your message is kept; Retry sends it again.")

    def disconnected():
        reset(win)
        import prometheus

        # what the router reports with no key and no Ollama (this machine's own router may find Ollama)
        object.__setattr__(win.core.p.llm_router, "_inner", prometheus._UnconfiguredRouter("No provider keys and no Ollama found"))
        win._update_provider()
        ck.refresh()
        cp.set_state("OFFLINE")

    return [("01-cockpit-idle", idle), ("02-cockpit-listening", listening), ("03-cockpit-thinking", thinking),
            ("04-cockpit-speaking", speaking), ("05-cockpit-working-approval", working), ("06-cockpit-interrupted", interrupted),
            ("07-cockpit-fault", fault), ("08-cockpit-disconnected", disconnected)]


_DIALOGS = []


def consent(win):
    from app.ui.cockpit_settings import CameraConsent

    d = CameraConsent(win)
    d.show()
    _DIALOGS.append(d)


def run(win) -> None:
    dlg = getattr(win, "onboarding", None)
    if dlg is not None and dlg.isVisible():
        dlg.accept()
    seed(win)
    stage_router(win, True)
    win.resize(1440, 900)
    win.go("Cockpit")
    seq = states(win)
    seq += [
        ("09-cockpit-spatial", lambda: (stage_router(win, True), reset(win), win.cockpit.set_view("spatial"))),
        ("10-cockpit-1280x800", lambda: (win.cockpit.set_view("reactor"), win.resize(1280, 800))),
        ("11-cockpit-minimum-1040x680", lambda: win.resize(1040, 680)),
        ("12-settings-cockpit", lambda: (win.resize(1440, 900), win.go("Settings"), win.settings_page.show_section("Cockpit"))),
        ("12b-camera-consent", lambda: consent(win)),
    ]

    def step(i=0):
        if i >= len(seq):
            orbs(win)
            return
        name, fn = seq[i]
        fn()

        def snap():
            if name == "12b-camera-consent":
                shoot(win, name, _DIALOGS[-1])
                _DIALOGS[-1].close()
            else:
                shoot(win, name)
            step(i + 1)

        QTimer.singleShot(900, snap)

    step()


def orbs(win) -> None:
    from PyQt6.QtGui import QColor, QPainter, QPixmap

    from app.ui.orb_window import FloatingOrb

    names = ["idle", "listening", "thinking", "speaking", "working", "approval", "fault", "interrupted", "disconnected"]
    orb = FloatingOrb(win.settings)
    orb.set_reduced_motion(True)                     # a still frame per state
    from PyQt6.QtCore import QRectF, Qt
    from PyQt6.QtGui import QFont

    from app.services.cockpit import STATES

    pad, size, caption = 24, orb.width(), 22
    sheet = QPixmap(pad + len(names) * (size + pad), size + 2 * pad + caption)
    sheet.fill(QColor("#10131B"))
    p = QPainter(sheet)
    f = QFont(p.font())
    f.setPixelSize(11)
    f.setLetterSpacing(QFont.SpacingType.PercentageSpacing, 110)
    p.setFont(f)
    for i, s in enumerate(names):
        orb.set_state(s, 1 if s == "approval" else 0)
        orb.set_level(0.7)
        orb.angle = 300.0
        x = pad + i * (size + pad)
        p.drawPixmap(x, pad, orb.grab())
        p.setPen(QColor("#9297A6"))
        label = "APPROVAL" if s == "approval" else STATES[s][1]
        p.drawText(QRectF(x - pad / 2, pad + size + 6, size + pad, caption), Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop, label)
    p.end()
    if not ONLY or "13-orb-states" in ONLY:
        sheet.save(os.path.join(OUT, "13-orb-states.png"))
    orb.close()
    dpi(win)


def dpi(win) -> None:
    """The Cockpit at device pixel ratio 2 (what a 200 % display shows), rendered from the same widgets."""
    from PyQt6.QtGui import QPainter, QPixmap

    win.resize(1440, 900)
    win.go("Cockpit")
    reset(win)
    stage_router(win, True)

    def grab():
        if not ONLY or "14-cockpit-dpr2" in ONLY:
            QApplication.processEvents()
            pm = QPixmap(win.size() * 2)
            pm.setDevicePixelRatio(2.0)
            pm.fill()
            p = QPainter(pm)
            win.render(p)
            p.end()
            pm.save(os.path.join(OUT, "14-cockpit-dpr2.png"))
        QApplication.instance().quit()

    QTimer.singleShot(900, grab)


_orig = QApplication.exec


def _patched(self):
    win = next(w for w in QApplication.topLevelWidgets() if w.__class__.__name__ == "MainWindow")
    win.resize(1440, 900)

    def start():
        launch = getattr(win, "launch", None)
        if launch is not None:
            try:
                launch.finish()                      # skip the start animation; it is not what these shots show
            except RuntimeError:
                pass
        QTimer.singleShot(600, lambda: run(win))

    QTimer.singleShot(1500, start)
    return _orig()


QApplication.exec = _patched
sys.exit(A.main(["prometheus"]))
