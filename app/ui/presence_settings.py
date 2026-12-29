"""Settings → Presence (docs/redesign/prototypes/presence/source/Settings-Presence.dc.html).

Phase B rows: Private mode and the talk shortcut. Each row writes one desktop setting and says what it does;
the shortcut row shows what the system really answered (registered, already used by another app, or not
possible on this system). Later phases add the wake word, microphone and orb rows here.
"""

from __future__ import annotations

from typing import Optional

from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout, QWidget

from ..services.presence.hotkey import HotkeyStatus, parse
from . import theme as T
from .cockpit_settings import SettingRow, Switch


class PresenceSettings(QWidget):
    #: a setting was written (key)
    changed = pyqtSignal(str)
    #: the person asked for this shortcut (already validated); the main window registers it
    shortcut_requested = pyqtSignal(str)

    def __init__(self, settings, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.settings = settings
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(8)
        self.setMaximumWidth(820)
        self.setStyleSheet(f"#cockpitSetting {{ background: {T.SURFACE}; border: 1px solid {T.RAISED}; border-radius: 10px; }}")

        self.private = Switch()
        self.private.setAccessibleName("Private mode")
        self.private.setChecked(bool(settings.get("presence_private")))
        self.private.toggled.connect(lambda on: self._set("presence_private", on))
        v.addWidget(SettingRow("Private mode", "Closes the microphone for everything (Talk, ORBIT, the shortcut) until you turn it off. Hiding the orb does not do this; Private mode does.", self.private))

        box = QWidget()
        h = QHBoxLayout(box)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(6)
        self.combo = QLineEdit(str(settings.get("presence_hotkey")))
        self.combo.setAccessibleName("Talk shortcut")
        self.combo.setFixedWidth(170)
        self.combo.returnPressed.connect(self._apply)
        apply = QPushButton("Apply")
        apply.clicked.connect(self._apply)
        h.addWidget(self.combo)
        h.addWidget(apply)
        v.addWidget(SettingRow("Talk shortcut", "Starts talking, or ends your turn. For example Ctrl+Shift+Space or Ctrl+Alt+P.", box))

        self.global_ = Switch()
        self.global_.setAccessibleName("Shortcut works from any app")
        self.global_.setChecked(bool(settings.get("presence_hotkey_global")))
        self.global_.toggled.connect(lambda on: self._set("presence_hotkey_global", on))
        v.addWidget(SettingRow("Works from any app", "Registers the shortcut with the system so it works while another app is in front. Off: only while Prometheus is in front.", self.global_))

        self.status = QLabel("")
        self.status.setObjectName("faint")
        self.status.setWordWrap(True)
        self.status.setAccessibleName("Shortcut status")
        v.addWidget(self.status)

    def _set(self, key: str, value) -> None:
        self.settings.set(key, value)
        self.changed.emit(key)

    def _apply(self) -> None:
        try:
            combo = parse(self.combo.text()).text
        except ValueError as e:
            self.status.setText(str(e))
            self.status.setStyleSheet(f"color: {T.WARN};")
            return
        self.combo.setText(combo)
        self.shortcut_requested.emit(combo)

    def show_status(self, st: HotkeyStatus) -> None:
        """What the system answered for the shortcut."""
        self.combo.setText(st.combo)
        text = st.sentence() + (f" {st.note}" if st.note and st.note not in st.sentence() else "")
        self.status.setText(text)
        self.status.setStyleSheet(f"color: {T.OK if st.active else T.WARN if st.conflict else T.TEXT_SECONDARY};")

    def show_private(self, on: bool) -> None:
        if self.private.isChecked() != on:
            self.private.blockSignals(True)
            self.private.setChecked(on)
            self.private.blockSignals(False)
