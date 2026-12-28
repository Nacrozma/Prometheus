"""Robot arm → Controller link: the live safety state of the arm controller (P5).

Everything shown comes from the controller's own replies (arm_bridge.describe_state over app/services/arm_link):
nothing is green because the app is open, and "armed" is shown in solar amber, a hazard, never as "OK". The view
offers only E-STOP, Disarm, Acknowledge fault and a deliberate Arm (checklist + typed ARM + the person's name);
the desktop sends no motion. Every action is written to the audit log by the service.

Layout: left rail — connection (target, connect) and what this link can and cannot do; centre — the state hero
(label, explanation), the safety actions and the controller facts; right — the activity log (desktop notes,
host events, controller refusals). A refresh timer (150 ms) renders the worker's snapshot and tells the worker the
window is alive (its dead man: a frozen window stops the heartbeats).
"""

from __future__ import annotations

import time
from typing import Optional

from PyQt6.QtCore import QObject, Qt, QTimer, pyqtSignal
from PyQt6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFrame, QGridLayout, QHBoxLayout, QLineEdit,
                             QPushButton, QScrollArea, QSizePolicy, QVBoxLayout, QWidget)

from .. import icons
from .. import theme as T
from ..feedback import notify
from ..widgets import label, pill

SEVERITY_COLOR = {"neutral": T.TEXT_SECONDARY, "warn": T.WARN, "danger": T.ERR, "active": T.SECONDARY_ACCENT}
SEVERITY_TONE = {"neutral": "neutral", "warn": "warn", "danger": "err", "active": "accent"}
ARM_CHECKS = (
    ("area", "The work area is clear of people, hands and loose objects"),
    ("estop", "I can reach the physical e-stop, and it cuts the servo supply"),
    ("supply", "The servo supply, wiring and mechanical fixings have been checked"),
    ("hold", "I understand that once armed the servos hold their pose with power applied"),
)
CAN_DO = ("Connect to a controller and show its real state",
          "Send E-STOP and DISARM (always accepted by the firmware)",
          "Acknowledge a latched fault, with your name (audited)",
          "Arm deliberately: checklist, typed ARM, your name (audited)")
CANNOT_DO = ("Send motion: the desktop has no motion command",
             "Measure servo power, position or current (open-loop servos)",
             "Isolate power: a software e-stop holds the pose with servos powered",
             "Re-arm or clear a fault by itself, or after reconnecting")


class _Dialog(QDialog):
    def __init__(self, title: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setModal(True)
        self.setMinimumWidth(500)
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(24, 22, 24, 18)
        self.lay.setSpacing(10)
        self.lay.addWidget(label(title, "h2"))


class ArmDialog(_Dialog):
    """Deliberate arm: every check, the typed word ARM and the responsible person's name."""

    def __init__(self, simulated: bool, parent=None):
        super().__init__("Arm the simulated controller" if simulated else "Arm the controller", parent)
        self.lay.addWidget(label(("Simulation: this practises the real procedure on the firmware model. " if simulated else "") +
                                 "Arming energises the servos' position control: the arm holds its current pose (or the rest pose on "
                                 "the first arm since power-up) and accepts motion from an authorised program. The desktop itself "
                                 "sends no motion.", "sub"))
        self.checks = {}
        for key, text in ARM_CHECKS:
            c = QCheckBox(text)
            c.setAccessibleName(text)
            c.toggled.connect(self._update)
            self.lay.addWidget(c)
            self.checks[key] = c
        grid = QGridLayout()
        grid.addWidget(label("Your name", "faint", wrap=False), 0, 0)
        self.operator = QLineEdit()
        self.operator.setPlaceholderText("the person responsible for this arming")
        self.operator.setAccessibleName("Operator name")
        self.operator.textChanged.connect(self._update)
        grid.addWidget(self.operator, 0, 1)
        grid.addWidget(label("Type ARM", "faint", wrap=False), 1, 0)
        self.word = QLineEdit()
        self.word.setPlaceholderText("ARM")
        self.word.setAccessibleName("Type ARM to confirm")
        self.word.textChanged.connect(self._update)
        grid.addWidget(self.word, 1, 1)
        self.lay.addLayout(grid)
        self.buttons = QDialogButtonBox()
        self.ok = self.buttons.addButton("Arm", QDialogButtonBox.ButtonRole.AcceptRole)
        self.ok.setObjectName("primary")
        self.buttons.addButton("Cancel", QDialogButtonBox.ButtonRole.RejectRole)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        self.lay.addWidget(self.buttons)
        self._update()

    def ready(self) -> bool:
        return all(c.isChecked() for c in self.checks.values()) and bool(self.operator.text().strip()) and self.word.text().strip() == "ARM"

    def _update(self) -> None:
        self.ok.setEnabled(self.ready())

    def checklist(self) -> dict:
        return {k: c.isChecked() for k, c in self.checks.items()}


class AckDialog(_Dialog):
    """Acknowledge a latched fault: the person states they inspected the arm. The arm stays disarmed afterwards."""

    def __init__(self, state_label: str, explanation: str, parent=None):
        super().__init__("Acknowledge the fault", parent)
        self.lay.addWidget(pill(state_label.upper(), "err"))
        self.lay.addWidget(label(explanation, "sub"))
        self.lay.addWidget(label("Acknowledging clears the latch only. The controller stays DISARMED; nothing moves, and arming "
                                 "is a separate, deliberate step.", "faint"))
        self.inspected = QCheckBox("I have inspected the arm and dealt with the cause of the fault")
        self.inspected.toggled.connect(self._update)
        self.lay.addWidget(self.inspected)
        self.operator = QLineEdit()
        self.operator.setPlaceholderText("your name")
        self.operator.setAccessibleName("Operator name")
        self.operator.textChanged.connect(self._update)
        self.lay.addWidget(self.operator)
        self.buttons = QDialogButtonBox()
        self.ok = self.buttons.addButton("Acknowledge", QDialogButtonBox.ButtonRole.AcceptRole)
        self.ok.setObjectName("primary")
        self.buttons.addButton("Cancel", QDialogButtonBox.ButtonRole.RejectRole)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        self.lay.addWidget(self.buttons)
        self._update()

    def ready(self) -> bool:
        return self.inspected.isChecked() and bool(self.operator.text().strip())

    def _update(self) -> None:
        self.ok.setEnabled(self.ready())


class ActivityList(QScrollArea):
    """Newest-first rows that always wrap to the column (QListWidget elides long rows unpredictably)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setAccessibleName("Controller activity")
        body = QWidget()
        self._lay = QVBoxLayout(body)
        self._lay.setContentsMargins(0, 0, 6, 0)
        self._lay.setSpacing(0)
        self._lay.addStretch(1)
        self.setWidget(body)
        self._rows = []

    def count(self) -> int:
        return len(self._rows)

    def set_rows(self, rows, empty_text: str) -> None:
        while self._lay.count() > 1:
            w = self._lay.takeAt(0).widget()
            if w is not None:
                w.deleteLater()
        self._rows = list(rows)
        if not rows:
            self._lay.insertWidget(0, label(empty_text, "faint"))
            return
        for i, r in enumerate(rows):
            tone = r.get("tone") or "neutral"
            color = T.TEXT if tone == "neutral" else T.TONES.get(tone, T.TEXT)
            row = QFrame()
            row.setStyleSheet(f"QFrame {{ border-bottom: 1px solid {T.BORDER}; }} QLabel {{ border: none; }}")
            rl = QVBoxLayout(row)
            rl.setContentsMargins(2, 8, 2, 8)
            rl.setSpacing(2)
            when = time.strftime("%H:%M:%S", time.localtime(r["wall"]))
            head = label(f"{when} · {'Desktop' if r.get('source') == 'desktop' else 'Link'}", "faint", wrap=False)
            rl.addWidget(head)
            body = label(r["text"])
            body.setStyleSheet(f"color: {color};")
            rl.addWidget(body)
            self._lay.insertWidget(i, row)


class _Bridge(QObject):
    """Carries a finished operation from the link's worker thread to the GUI thread (queued connection)."""
    finished = pyqtSignal(str, object)


class ControllerView(QWidget):
    """The Controller link view. The worker is created on first use and stopped by shutdown()."""

    def __init__(self, core, parent=None, worker_factory=None):
        super().__init__(parent)
        self.core = core
        self._worker_factory = worker_factory
        self.worker = None
        self._last_render = None
        self.on_state = None                                # callback(label, tone) for the page's top bar
        self._bridge = _Bridge(self)
        self._bridge.finished.connect(self._done)
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # left rail: connection
        rail = QFrame()
        rail.setObjectName("rail")
        rail.setMinimumWidth(270)
        rail.setMaximumWidth(340)
        rl = QVBoxLayout(rail)
        rl.setContentsMargins(18, 20, 16, 16)
        rl.setSpacing(10)
        rl.addWidget(label("CONNECTION", "eyebrow"))
        row = QHBoxLayout()
        self.target = QComboBox()
        self.target.setAccessibleName("Controller to connect to")
        self.target.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        row.addWidget(self.target, 1)
        self.rescan = QPushButton(icons.icon("retry", T.TEXT_SECONDARY), "")
        self.rescan.setToolTip("List serial ports again (no port is opened to look)")
        self.rescan.setAccessibleName("List serial ports again")
        self.rescan.clicked.connect(self.list_targets)
        row.addWidget(self.rescan)
        rl.addLayout(row)
        self.ports_note = label("", "faint")
        rl.addWidget(self.ports_note)
        self.connect_btn = QPushButton(icons.icon("plug", T.ON_ACCENT), " Connect")
        self.connect_btn.setObjectName("primary")
        self.connect_btn.clicked.connect(self._toggle_connect)
        rl.addWidget(self.connect_btn)
        self.connect_note = label("Connecting never arms the controller and never clears a fault.", "faint")
        rl.addWidget(self.connect_note)
        rl.addSpacing(10)
        rl.addWidget(label("THIS LINK CAN", "eyebrow"))
        for t in CAN_DO:
            rl.addWidget(label("•  " + t, "sub"))
        rl.addSpacing(4)
        rl.addWidget(label("IT CANNOT", "eyebrow"))
        for t in CANNOT_DO:
            rl.addWidget(label("•  " + t, "faint"))
        rl.addStretch(1)
        rl.addWidget(label("Bring-up and validation: docs/hardware/ARM_BRINGUP.md · ARM_SAFETY.md", "faint"))
        root.addWidget(rail)

        # centre: state hero, actions, facts (scrolls in a short window)
        mid = QWidget()
        self._mid_layout = ml = QVBoxLayout(mid)
        ml.setContentsMargins(28, 24, 28, 20)
        ml.setSpacing(14)
        self.sim_badge = pill("SIMULATED CONTROLLER · NOT HARDWARE", "info")
        self.sim_badge.setVisible(False)
        ml.addWidget(self.sim_badge)
        ml.addWidget(label("CONTROLLER STATE", "eyebrow"))
        self.state_label = label("Disconnected", "h1", wrap=False)
        self.state_label.setAccessibleName("Controller state")
        ml.addWidget(self.state_label)
        self.state_text = label("", "sub")
        self.state_text.setMaximumWidth(760)
        ml.addWidget(self.state_text)
        # E-STOP has a row of its own, full width: nothing can crowd or cover it at any window size
        self.estop_btn = QPushButton("E-STOP")
        self.estop_btn.setAccessibleName("Emergency stop")
        self.estop_btn.setMinimumHeight(52)
        self.estop_btn.setMaximumWidth(620)
        self.estop_btn.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.estop_btn.setStyleSheet(f"QPushButton {{ background: {T.ERR}; color: #1A0503; border: none; font-weight: 700; font-size: 13pt;"
                                     f" letter-spacing: 2px; border-radius: 8px; }} QPushButton:hover {{ background: #FF867B; }}"
                                     f" QPushButton:focus {{ border: 2px solid {T.FOCUS}; }}"
                                     f" QPushButton:disabled {{ background: rgba(255, 107, 94, 0.22); color: rgba(255, 210, 205, 0.55); }}")
        self.estop_btn.clicked.connect(self._estop)
        ml.addWidget(self.estop_btn)
        actions = QHBoxLayout()
        actions.setSpacing(10)
        self.disarm_btn = QPushButton("Disarm")
        self.ack_btn = QPushButton("Acknowledge fault…")
        self.arm_btn = QPushButton("Arm…")
        self.arm_btn.setObjectName("primary")
        # a refused Arm must not look available: plain, faint, not bronze-gold
        self.arm_btn.setStyleSheet(f"QPushButton#primary:disabled {{ background: {T.SURFACE_ELEVATED}; color: {T.TEXT_FAINT};"
                                   f" border: 1px solid {T.BORDER}; }}")
        for b in (self.disarm_btn, self.ack_btn, self.arm_btn):
            b.setMinimumHeight(40)
            b.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            actions.addWidget(b)
        self.disarm_btn.clicked.connect(lambda: self._run("disarm"))
        self.ack_btn.clicked.connect(self._ack)
        self.arm_btn.clicked.connect(self._arm)
        holder = QWidget()
        holder.setMaximumWidth(620)
        holder.setLayout(actions)
        actions.setContentsMargins(0, 0, 0, 0)
        ml.addWidget(holder)
        self.action_note = label("", "faint")
        ml.addWidget(self.action_note)
        ml.addSpacing(6)
        ml.addWidget(label("FROM THE CONTROLLER", "eyebrow"))
        facts = QFrame()
        facts.setObjectName("card")
        fg = QGridLayout(facts)
        fg.setContentsMargins(18, 14, 18, 14)
        fg.setHorizontalSpacing(24)
        fg.setVerticalSpacing(8)
        self.facts = {}
        for i, (key, title) in enumerate((("firmware", "Firmware"), ("session", "Session"), ("loop", "Hardware e-stop loop"),
                                          ("servos", "Servo output"), ("fault", "Last fault"), ("rejected", "Refused frames"),
                                          ("age", "Status age"), ("pose", "Commanded pose (not measured)"))):
            r, c = divmod(i, 2)
            span = 1
            if key == "pose":                                   # the five joints get a full row
                r, c, span = 4, 0, 2
            fg.addWidget(label(title, "faint", wrap=False), r * 2, c, 1, span)
            v = label("—", "mono")
            v.setAccessibleName(title)
            fg.addWidget(v, r * 2 + 1, c, 1, span)
            self.facts[key] = v
        ml.addWidget(facts)
        self._mid_stretch = ml.count()
        ml.addStretch(1)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidget(mid)
        scroll.setMinimumWidth(460)
        root.addWidget(scroll, 1)
        self._root = root

        # right: activity
        insp = QFrame()
        insp.setObjectName("inspector")
        insp.setMinimumWidth(280)
        insp.setMaximumWidth(360)
        il = QVBoxLayout(insp)
        il.setContentsMargins(16, 20, 16, 14)
        il.setSpacing(8)
        il.addWidget(label("ACTIVITY", "eyebrow"))
        il.addWidget(label("Desktop actions, host events and controller refusals, newest first.", "faint"))
        self.log = ActivityList()
        il.addWidget(self.log, 1)
        self.inspector = insp
        self._narrow = False
        root.addWidget(insp)

        self.timer = QTimer(self)
        self.timer.setInterval(150)
        self.timer.timeout.connect(self._tick)
        self.list_targets()
        self._render(None)

    # ------------------------------------------------------------------ layout
    NARROW_BELOW = 1180

    def resizeEvent(self, e) -> None:
        super().resizeEvent(e)
        narrow = self.width() < self.NARROW_BELOW
        if narrow == self._narrow:
            return
        self._narrow = narrow
        if narrow:                                          # the activity log moves under the state, full width
            self._root.removeWidget(self.inspector)
            self.inspector.setObjectName("card")
            self.inspector.setMaximumWidth(16777215)
            self.log.setMinimumHeight(240)
            self._mid_layout.insertWidget(self._mid_stretch, self.inspector)
        else:
            self._mid_layout.removeWidget(self.inspector)
            self.inspector.setObjectName("inspector")
            self.inspector.setMaximumWidth(360)
            self.log.setMinimumHeight(0)
            self._root.addWidget(self.inspector)
        self.inspector.style().unpolish(self.inspector)
        self.inspector.style().polish(self.inspector)

    # ------------------------------------------------------------------ worker
    def _ensure_worker(self):
        if self.worker is None:
            from app.services import arm_link

            if self._worker_factory is not None:
                self.worker = self._worker_factory()
            else:
                audit = getattr(getattr(self.core, "p", None), "audit_log", None)
                rec = (lambda a, d, o: audit.record(a, d, o, "owner action in the desktop app")) if audit is not None else None
                self.worker = arm_link.LinkWorker(arm_link.ArmLink(audit=rec))
            self.timer.start()
        return self.worker

    def shutdown(self) -> None:
        self.timer.stop()
        if self.worker is not None:
            self.worker.stop()
            self.worker = None

    def list_targets(self) -> None:
        from app.services import arm_link

        targets, why = arm_link.list_targets()
        cur = self.target.currentData()
        self.target.clear()
        for t, lab in targets:
            self.target.addItem(lab, t)
        real = len(targets) - 1
        self.ports_note.setText(why or (f"{real} serial port{'s' if real != 1 else ''} found." if real else
                                        "No serial ports found. Plug the controller in, then list again."))
        idx = self.target.findData(cur)
        if idx >= 0:
            self.target.setCurrentIndex(idx)

    # ------------------------------------------------------------------ actions
    def _run(self, op: str, *args, **kw) -> None:
        w = self._ensure_worker()
        fut = w.submit(op, *args, **kw)
        self.action_note.setText("Working…")

        fut.add_done_callback(lambda f: self._bridge.finished.emit(op, f.result()))   # runs on the worker thread

    def _done(self, op: str, res: dict) -> None:
        if res.get("ok"):
            self.action_note.setText("")
        else:
            msg = res.get("message") or "Refused."
            self.action_note.setText(msg)
            notify(self, {"connect": "Could not connect", "arm": "Arming refused", "acknowledge": "Acknowledgement refused"}.get(op, "Refused"),
                   "warn", msg)
        self._tick(force=True)

    def _toggle_connect(self) -> None:
        snap = self.worker.snapshot() if self.worker else {}
        if snap.get("connected"):
            self._run("disconnect")
        else:
            target = self.target.currentData()
            if not target:
                return
            self._run("connect", target)

    def link_status(self) -> dict:
        """For the Cockpit's telemetry: the link as the controller last reported it (read only)."""
        if self.worker is None:
            return {"connected": False}
        snap = self.worker.snapshot()
        sev = snap.get("severity", "neutral")
        return {"connected": bool(snap.get("connected")), "label": snap.get("label", ""), "target": "simulated controller" if snap.get("simulated") else str(snap.get("target", "")),
                "tone": SEVERITY_TONE.get(sev, "neutral"), "simulated": bool(snap.get("simulated"))}

    def estop_if_connected(self) -> Optional[dict]:
        """The Cockpit's Interrupt: E-STOP when a link is open; nothing (None) when there is no link."""
        if self.worker is None or not self.worker.snapshot().get("connected"):
            return None
        res = self.worker.estop()
        self._tick(force=True)
        return res

    def _estop(self) -> None:
        w = self._ensure_worker()
        res = w.estop()
        if not res.get("ok"):
            self.action_note.setText(res.get("message", ""))
            notify(self, "E-STOP not sent", "err", res.get("message", ""))
        self._tick(force=True)

    def _arm(self) -> None:
        snap = self.worker.snapshot() if self.worker else {}
        dlg = ArmDialog(bool(snap.get("simulated")), self)
        if dlg.exec() == QDialog.DialogCode.Accepted and dlg.ready():
            self._run("arm", dlg.operator.text(), dlg.checklist())

    def _ack(self) -> None:
        snap = self.worker.snapshot() if self.worker else {}
        dlg = AckDialog(snap.get("label", ""), snap.get("explanation", ""), self)
        if dlg.exec() == QDialog.DialogCode.Accepted and dlg.ready():
            self._run("acknowledge", dlg.operator.text())

    # ------------------------------------------------------------------ rendering
    def _tick(self, force: bool = False) -> None:
        if self.worker is None:
            return
        self.worker.ui_alive()
        snap = self.worker.snapshot()
        act = snap.get("activity") or []
        key = (snap.get("key"), snap.get("explanation"), snap.get("status_age_s") is None, tuple(snap.get("commanded_deg") or ()),
               snap.get("rejected"), len(act), act[0]["wall"] if act else 0, snap.get("connected"), snap.get("loop_open"), snap.get("attached"))
        if force or key != self._last_render:
            self._last_render = key
            self._render(snap)
        age = snap.get("status_age_s")
        if age is not None and snap.get("taken_at"):
            age += max(0.0, time.time() - snap["taken_at"])     # a stalled worker shows a growing age, never a frozen one
        self.facts["age"].setText("—" if age is None else (f"{age * 1000:.0f} ms" if age < 2 else f"{age:.1f} s — stale"))
        self.facts["age"].setStyleSheet(f"color: {T.WARN};" if age is not None and age > 0.5 else "")

    def _render(self, snap: Optional[dict]) -> None:
        from app.services import arm_link
        import arm_bridge as br

        snap = snap or {**br.describe_state(None), "connected": False, "simulated": False}
        sev = snap.get("severity", "neutral")
        color = SEVERITY_COLOR.get(sev, T.TEXT_SECONDARY)
        self.state_label.setText(snap.get("label", ""))
        self.state_label.setStyleSheet(f"color: {color};")
        self.state_text.setText(snap.get("explanation", ""))
        if self.on_state:
            self.on_state(snap.get("label", ""), SEVERITY_TONE.get(sev, "neutral"))
        connected = bool(snap.get("connected"))
        self.sim_badge.setVisible(bool(snap.get("simulated")))
        self.connect_btn.setText(" Disconnect" if connected else " Connect")
        self.connect_btn.setIcon(icons.icon("plug", T.TEXT_SECONDARY if connected else T.ON_ACCENT))
        self.connect_btn.setObjectName("" if connected else "primary")
        self.connect_btn.style().unpolish(self.connect_btn)
        self.connect_btn.style().polish(self.connect_btn)
        self.target.setEnabled(not connected)
        self.rescan.setEnabled(not connected)
        self.estop_btn.setEnabled(connected)
        self.estop_btn.setToolTip("Latches the controller's e-stop: motion refused, pose held. Not power isolation." if connected
                                  else "No controller link: use the physical e-stop.")
        self.disarm_btn.setEnabled(connected and snap.get("key") in ("armed", "moving", "arming"))
        self.ack_btn.setEnabled(bool(snap.get("can_ack")) and connected)
        self.arm_btn.setEnabled(bool(snap.get("can_arm")) and connected)
        self.arm_btn.setToolTip("" if snap.get("can_arm") else "Arming is offered only when connected, disarmed, with no latched fault "
                                                                 "and the e-stop loop closed.")
        f = self.facts
        if not connected:
            for v in f.values():
                v.setText("—")
        else:
            f["firmware"].setText(f"build {snap.get('firmware_build')} · protocol {snap.get('protocol')}")
            f["session"].setText(f"{snap.get('session'):#06x}" if snap.get("session") else "none")
            f["loop"].setText("OPEN" if snap.get("loop_open") else "closed")
            f["loop"].setStyleSheet(f"color: {T.ERR};" if snap.get("loop_open") else "")
            f["servos"].setText("driven · holding" if snap.get("attached") else "not driven since boot")
            f["fault"].setText(snap.get("fault") or "none")
            f["rejected"].setText(str(snap.get("rejected") if snap.get("rejected") is not None else "—"))
            pose = snap.get("commanded_deg") or []
            f["pose"].setText("   ".join(f"{n} {v:.1f}°" for n, v in zip(br.JOINT_NAMES, pose)) if pose else "—")
        self.log.set_rows(snap.get("activity") or [], "Nothing yet. Choose a controller and connect; the " +
                          arm_link.SIM_LABEL.lower() + " is available for practice.")
