"""Settings → Presence (docs/redesign/prototypes/presence/source/Settings-Presence.dc.html).

Rows: Private mode, the talk shortcut, the wake word (with its sensitivity and model download), what happens
after you speak, and interrupting a reply by talking (barge-in). Each row writes one desktop setting and says what it does; status lines show what the system
really answered (shortcut registered or taken; models present; listening or why not).
"""

from __future__ import annotations

from typing import Optional

from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout, QWidget

from ..services.presence.hotkey import HotkeyStatus, parse
from . import theme as T
from .cockpit_settings import SettingRow, Switch


class PresenceSettings(QWidget):
    #: a setting was written (key)
    changed = pyqtSignal(str)
    #: the person asked for this shortcut (already validated); the main window registers it
    shortcut_requested = pyqtSignal(str)
    #: the person asked to download the wake-word models
    download_requested = pyqtSignal()

    SENSITIVITY = (("low", "Low: fewer false starts"), ("balanced", "Balanced"), ("high", "High: hears you from further away"))
    SUBMIT = (("hands_free", "Send it by itself when it sounds complete"), ("review", "Put it in the box for me to check"))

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

        self.wake = Switch()
        self.wake.setAccessibleName("Wake word Prometheus")
        self.wake.setChecked(bool(settings.get("presence_wake")))
        self.wake.toggled.connect(lambda on: self._set("presence_wake", on))
        v.addWidget(SettingRow("Wake word “Prometheus”", "Listens on this computer for its name, then for your request. Audio is checked in memory and thrown away; nothing is recorded or sent until you say it. Private mode pauses it.", self.wake))

        self.sensitivity = self._combo(self.SENSITIVITY, "presence_wake_sensitivity", "Wake word sensitivity")
        v.addWidget(SettingRow("Sensitivity", "Higher hears you more easily and starts by mistake more often.", self.sensitivity))

        self.submit = self._combo(self.SUBMIT, "presence_submit", "After you speak")
        v.addWidget(SettingRow("After you speak", "Hands-free sends a complete request by itself; anything that sounds cut off or like noise goes into the box instead.", self.submit))

        self.barge = Switch()
        self.barge.setAccessibleName("Interrupt by talking")
        self.barge.setChecked(bool(settings.get("presence_barge_in")))
        self.barge.toggled.connect(lambda on: self._set("presence_barge_in", on))
        v.addWidget(SettingRow("Interrupt by talking", "While Prometheus speaks, the microphone stays open and its own voice is cancelled out, so talking over it stops the reply and starts listening. It learns your room during the first few seconds it speaks. Try it on your speakers first: loud speakers or an echoing room can stop it by mistake. Headphones work best.", self.barge))

        row = QWidget()
        rh = QHBoxLayout(row)
        rh.setContentsMargins(0, 0, 0, 0)
        rh.setSpacing(10)
        self.voice = QLabel("")
        self.voice.setWordWrap(True)
        self.voice.setAccessibleName("Wake word status")
        self.download = QPushButton("Download (18 MB)")
        self.download.setAccessibleName("Download the wake-word models")
        self.download.clicked.connect(self.download_requested.emit)
        self.download.hide()
        rh.addWidget(self.voice, 1)
        rh.addWidget(self.download)
        v.addWidget(row)

    def _combo(self, items, key: str, name: str) -> QComboBox:
        c = QComboBox()
        c.setAccessibleName(name)
        for value, label in items:
            c.addItem(label, value)
        i = c.findData(str(self.settings.get(key)))
        c.setCurrentIndex(max(0, i))
        c.currentIndexChanged.connect(lambda _i: self._set(key, c.currentData()))
        return c

    def show_voice(self, st: dict) -> None:
        """What the wake word and voice input are doing right now (PresenceBridge.voice_status)."""
        self.voice.setText(str(st.get("text", "")))
        listening = bool(st.get("listening"))
        self.voice.setStyleSheet(f"color: {T.OK if listening else T.TEXT_SECONDARY};")
        need = bool(st.get("stt")) and bool(st.get("wake")) and not st.get("models", {}).get("ready") and st.get("models", {}).get("runtime", True)
        self.download.setVisible(need)
        self.download.setEnabled(not st.get("downloading"))
        self.download.setText("Downloading…" if st.get("downloading") else "Download (18 MB)")

    def show_progress(self, what: str, got: int, total: int) -> None:
        name = "wake-word model" if what == "wake" else "voice detector"
        pct = int(100 * got / total) if total else 0
        self.voice.setText(f"Downloading the {name}: {pct}%")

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
