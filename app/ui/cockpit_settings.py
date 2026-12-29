"""Settings → Cockpit: the rows and the camera consent dialog from the mockup.

Every row writes one desktop setting (app/settings.py) and says what it does. Hand gestures can only be turned
on after the consent dialog (an "I understand" box gates its button) and only when opencv-python and mediapipe
are installed; otherwise the row says why it is unavailable and stays off.
"""

from __future__ import annotations

from typing import Callable, Optional

from PyQt6.QtCore import QRectF, QSize, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QPainter
from PyQt6.QtWidgets import (QAbstractButton, QCheckBox, QDialog, QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget)

from ..services import gestures
from . import theme as T


class Switch(QAbstractButton):
    """An on/off switch (a checkable button drawn as a track and a knob); keyboard and screen-reader friendly."""

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setFixedSize(QSize(30, 18))

    def sizeHint(self) -> QSize:
        return QSize(30, 18)

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        on, en = self.isChecked(), self.isEnabled()
        track = QColor(T.BORDER_WARM if on else T.BORDER_STRONG)
        if on:
            track = QColor(168, 107, 45, 200)
        if not en:
            track.setAlphaF(0.4)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(track)
        p.drawRoundedRect(QRectF(0, 0, 30, 18), 9, 9)
        knob = QColor(T.ACCENT if on else "#C9CCD6")
        if not en:
            knob.setAlphaF(0.5)
        p.setBrush(knob)
        p.drawEllipse(QRectF(15 if on else 3, 3, 12, 12))
        if self.hasFocus():
            from PyQt6.QtGui import QPen

            p.setPen(QPen(QColor(T.FOCUS), 1.5))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(QRectF(0.75, 0.75, 28.5, 16.5), 8.5, 8.5)
        p.end()


class SettingRow(QFrame):
    def __init__(self, title: str, text: str, control: QWidget, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setObjectName("cockpitSetting")
        h = QHBoxLayout(self)
        h.setContentsMargins(12, 10, 12, 10)
        h.setSpacing(16)
        v = QVBoxLayout()
        v.setSpacing(2)
        self.title = QLabel(title)
        self.title.setStyleSheet(f"font-size: 13px; font-weight: 600; color: {T.TEXT}; background: transparent;")
        self.text = QLabel(text)
        self.text.setWordWrap(True)
        self.text.setStyleSheet(f"font-size: 12px; color: {T.TEXT_SECONDARY}; background: transparent;")
        v.addWidget(self.title)
        v.addWidget(self.text)
        h.addLayout(v, 1)
        h.addWidget(control, 0, Qt.AlignmentFlag.AlignVCenter)
        control.setAccessibleName(title)
        control.setAccessibleDescription(text)
        self.control = control

    def _fit_height(self) -> None:
        # a word-wrapped label does not grow its row by itself inside a scroll area: ask it for its height
        # (the label's own width is updated after this row's resize, so work it out from the row's width)
        lay = self.layout()
        m = lay.contentsMargins()
        text_w = self.width() - m.left() - m.right() - lay.spacing() - self.control.sizeHint().width()
        need = m.top() + m.bottom() + self.title.sizeHint().height() + 2 + self.text.heightForWidth(max(1, text_w))
        if self.minimumHeight() != need:
            self.setMinimumHeight(need)

    def resizeEvent(self, e) -> None:
        super().resizeEvent(e)
        self._fit_height()

    def set_text(self, text: str) -> None:
        self.text.setText(text)
        self.control.setAccessibleDescription(text)
        self._fit_height()


class CameraConsent(QDialog):
    """Asked before the camera is ever opened. The button stays disabled until the box is ticked."""

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setWindowTitle("Turn on the camera for hand gestures?")
        self.setModal(True)
        self.setObjectName("cameraConsent")
        self.setMinimumWidth(440)
        v = QVBoxLayout(self)
        v.setContentsMargins(20, 18, 20, 16)
        v.setSpacing(10)
        eb = QLabel("EXPERIMENTAL")
        eb.setStyleSheet(f"font-size: 11px; letter-spacing: 0.12em; font-weight: 600; color: {T.WARN};")
        v.addWidget(eb)
        t = QLabel("Turn on the camera for hand gestures?")
        t.setStyleSheet(f"font-size: 16px; font-weight: 600; color: {T.TEXT};")
        t.setWordWrap(True)
        v.addWidget(t)
        for line in gestures.CONSENT_TEXT:
            b = QLabel(f"•  {line}")
            b.setWordWrap(True)
            b.setStyleSheet(f"font-size: 12px; color: {T.TEXT_SECONDARY};")
            v.addWidget(b)
        self.box = QCheckBox("I understand the camera will be on while gestures are on.")
        v.addWidget(self.box)
        row = QHBoxLayout()
        row.addStretch(1)
        self.keep = QPushButton("Keep it off")
        self.keep.clicked.connect(self.reject)
        self.ok = QPushButton("Turn the camera on")
        self.ok.setObjectName("primary")
        self.ok.setEnabled(False)
        self.ok.clicked.connect(self.accept)
        self.box.toggled.connect(self.ok.setEnabled)
        row.addWidget(self.keep)
        row.addWidget(self.ok)
        v.addLayout(row)
        self.keep.setDefault(True)


class CockpitSettings(QWidget):
    """The Cockpit section's body. `changed(key)` fires after a setting is written."""

    changed = pyqtSignal(str)
    reset_orb = pyqtSignal()

    def __init__(self, settings, ask_consent: Optional[Callable[[], bool]] = None, availability=gestures.availability, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.settings = settings
        self.ask_consent = ask_consent or self._ask
        self.availability = availability
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(8)
        self.setMaximumWidth(820)
        self.setStyleSheet(f"#cockpitSetting {{ background: {T.SURFACE}; border: 1px solid {T.RAISED}; border-radius: 10px; }}")

        def switch(key: str) -> Switch:
            s = Switch()
            s.setChecked(bool(settings.get(key)))
            s.toggled.connect(lambda on, k=key: self._set(k, on))
            return s

        self.open_at_start = switch("cockpit_open_at_start")
        v.addWidget(SettingRow("Open at start", "Start Prometheus on the Cockpit instead of the last section you used.", self.open_at_start))
        self.orb = switch("cockpit_orb")
        v.addWidget(SettingRow("Floating orb", "A small always-on-top sun that shows the real state over other apps. Click opens the Cockpit. It hides while the main window is in front.", self.orb))
        reset = QPushButton("Reset position")
        reset.clicked.connect(self._reset)
        v.addWidget(SettingRow("Orb position", "Saved with the screen it is on. Bottom-right of the primary screen if that screen is gone.", reset))
        self.rate = QPushButton()
        self.rate.setCheckable(True)
        self.rate.setChecked(settings.get("cockpit_telemetry") == "slow")
        self.rate.toggled.connect(self._rate)
        self._rate_text()
        v.addWidget(SettingRow("Telemetry refresh", "Processor and network every 1 s; memory every 2 s; disk every 30 s (Slow: five times less often). Paused while the Cockpit is hidden.", self.rate))
        self.estop = switch("cockpit_interrupt_estop")
        v.addWidget(SettingRow("Interrupt also e-stops the arm", "When a controller link is open, Interrupt sends E-STOP too. The arm then needs an acknowledgement and a deliberate arm.", self.estop))
        self.gestures = Switch()
        ok, why = availability()
        self.gestures.setChecked(bool(settings.get("cockpit_gestures")) and ok)
        self.gestures.setEnabled(ok)
        self.gestures.toggled.connect(self._gestures)
        text = "Off. Turning it on asks first and shows CAMERA ON while it runs." + ("" if ok else f" {why}")
        self.gesture_row = SettingRow("Hand gestures (experimental)", text, self.gestures)
        v.addWidget(self.gesture_row)

    def _set(self, key: str, value) -> None:
        self.settings.set(key, value)
        self.changed.emit(key)

    def _reset(self) -> None:
        self.settings.set("cockpit_orb_pos", {})
        self.reset_orb.emit()
        self.changed.emit("cockpit_orb_pos")

    def _rate_text(self) -> None:
        self.rate.setText("Slow" if self.rate.isChecked() else "Normal")

    def _rate(self, slow: bool) -> None:
        self._rate_text()
        self._set("cockpit_telemetry", "slow" if slow else "normal")

    def _ask(self) -> bool:
        return CameraConsent(self.window()).exec() == QDialog.DialogCode.Accepted

    def _gestures(self, on: bool) -> None:
        if on:
            ok, _why = self.availability()
            if not ok or not self.ask_consent():
                self.gestures.blockSignals(True)
                self.gestures.setChecked(False)
                self.gestures.blockSignals(False)
                return
            self.settings.set("cockpit_gesture_consent", True)
        self._set("cockpit_gestures", on)
