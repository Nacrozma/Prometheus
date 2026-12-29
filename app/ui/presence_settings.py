"""Settings → Presence (docs/redesign/prototypes/presence/source/Settings-Presence.dc.html).

Rows: Private mode, the talk shortcut, the wake word (with its sensitivity and model download), what happens
after you speak, interrupting a reply by talking (barge-in), how replies are spoken (aloud for voice requests,
shortened, the name to use), and the floating orb (off / away / always, size). Each row writes one desktop setting and says what it does; status lines show what the system
really answered (shortcut registered or taken; models present; listening or why not).
"""

from __future__ import annotations

from typing import Optional

from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import QCheckBox, QComboBox, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout, QWidget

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
    SPOKEN = (("voice", "For voice requests"), ("always", "Always"), ("never", "Never: read everything"))
    AWARE_APP = (("off", "Off"), ("app", "The app's name"), ("title", "The app and its window title"))
    BRIEF = (("off", "Off"),) + tuple((t, t) for t in ("07:00", "07:30", "08:00", "08:30", "09:00", "09:30", "10:00"))
    ORB = (("off", "Off"), ("away", "When Prometheus is not in front"), ("always", "Always, over every app"))
    ORB_SIZE = (("small", "Small"), ("default", "Default"), ("large", "Large"))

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
        v.addWidget(SettingRow("Interrupt by talking", "Talk while Prometheus speaks to stop it and be heard. The microphone stays open while it speaks and its own voice is cancelled out; it learns your room in the first few seconds. Headphones work best; loud speakers or an echoing room can stop it by mistake.", self.barge))

        self.aloud = Switch()
        self.aloud.setAccessibleName("Answer voice requests aloud")
        self.aloud.setChecked(bool(settings.get("presence_answer_aloud")))
        self.aloud.toggled.connect(lambda on: self._set("presence_answer_aloud", on))
        v.addWidget(SettingRow("Answer voice requests aloud", "When you ask by voice, the answer is spoken even if Speak replies is off, with the voice on this computer (an online voice is used only when Speak replies is on). Typed requests follow Speak replies (Settings → Voice).", self.aloud))

        self.spoken = self._combo(self.SPOKEN, "presence_spoken", "Short spoken replies")
        v.addWidget(SettingRow("Short spoken replies", "Says the opening of the answer, then “The rest is on screen.” The written answer is always complete. Says “On it.” when a voice request starts a tool.", self.spoken))

        self.call_me = QLineEdit(str(settings.get("presence_call_me") or ""))
        self.call_me.setAccessibleName("Call me")
        self.call_me.setPlaceholderText("Optional")
        self.call_me.setMaxLength(40)
        self.call_me.setFixedWidth(170)
        self.call_me.editingFinished.connect(self._set_name)
        v.addWidget(SettingRow("Call me", "A name to use now and then when speaking (“On it, Sam.”). Kept in the settings file on this computer only.", self.call_me))

        self.orb = QComboBox()
        self.orb.setAccessibleName("Floating orb")
        for value, label in self.ORB:
            self.orb.addItem(label, value)
        self.orb.setCurrentIndex(max(0, self.orb.findData(self._orb_value())))
        self.orb.currentIndexChanged.connect(lambda _i: self._set_orb(self.orb.currentData()))
        v.addWidget(SettingRow("Floating orb", "A small sun over your other apps that shows what Prometheus is doing, a microphone dot while it listens, and a caption of what it heard and says. Click it to come back.", self.orb))

        self.orb_size = self._combo(self.ORB_SIZE, "presence_orb_size", "Orb size")
        v.addWidget(SettingRow("Orb size", "How big the floating orb is on every screen.", self.orb_size))

        # desktop awareness (Phase I)
        self.aware_prom = Switch()
        self.aware_prom.setAccessibleName("Know what you are doing in Prometheus")
        self.aware_prom.setChecked(self.settings.get("presence_aware_prometheus") is not False)
        self.aware_prom.toggled.connect(lambda on: self._set("presence_aware_prometheus", on))
        v.addWidget(SettingRow("What you're doing in Prometheus", "Each request includes the time, your workspace's name, up to three files changed there today and your next reminder, so “what was I working on?” has an answer. Read when you ask; sent with the request to your model provider; not stored.", self.aware_prom))
        self.aware_app = self._combo(self.AWARE_APP, "presence_aware_app", "The app you were using")
        v.addWidget(SettingRow("The app you were using", "Includes the last app you used outside Prometheus (and, if you choose, its window title, which can contain document names or email subjects). Read only when you switch away, wake Prometheus or send a message — never on a timer. Windows and Linux (X11); not available on macOS or Wayland.", self.aware_app))
        self.screen_look = Switch()
        self.screen_look.setAccessibleName("Look at my screen when asked")
        self.screen_look.setChecked(self.settings.get("presence_screen_look") is not False)
        self.screen_look.toggled.connect(lambda on: self._set("presence_screen_look", on))
        v.addWidget(SettingRow("Look at my screen when asked", "Only when your own message says so (“look at my screen”, “what's on my screen?”): a short countdown you can cancel, then one picture of the screen, sent with that message only and not kept. Needs a model that can read images. Private mode blocks it.", self.screen_look))

        # proactive notices (Phase K)
        from ..services.presence.proactive import QUIET_LABELS

        self.quiet = self._combo(QUIET_LABELS, "presence_quiet", "Quiet hours")
        v.addWidget(SettingRow("Quiet hours", "Only urgent notices (your reminders, an approval that is holding up work) appear during these hours; everything else waits in Activity and in the morning brief. Nothing is spoken during quiet hours.", self.quiet))
        self.brief = self._combo(self.BRIEF, "presence_brief", "Morning brief")
        v.addWidget(SettingRow("Morning brief", "Once a day at this time (or when Prometheus next runs after it): today's reminders, what arrived during quiet hours, files changed in your workspace since yesterday, and any approval still waiting. Made on this computer from your own data; nothing is sent.", self.brief))
        self.notice_voice = Switch()
        self.notice_voice.setAccessibleName("Say urgent notices aloud")
        self.notice_voice.setChecked(bool(self.settings.get("presence_notice_voice")))
        self.notice_voice.toggled.connect(lambda on: self._set("presence_notice_voice", on))
        v.addWidget(SettingRow("Say urgent notices aloud", "Reminders and waiting approvals are spoken when they arrive, with the voice on this computer (or your online voice if Speak replies is on). Never during quiet hours.", self.notice_voice))
        from ..services.presence.proactive import CATEGORIES

        kinds = QWidget()
        g = QGridLayout(kinds)
        g.setContentsMargins(0, 0, 0, 0)
        g.setHorizontalSpacing(14)
        off = self.settings.get("presence_notice_off") or []
        self.notice_kinds = {}
        for i, (key, text) in enumerate(CATEGORIES):
            box = QCheckBox(text)
            box.setChecked(key not in off)
            box.toggled.connect(lambda _on, k=key: self._notice_kind(k))
            g.addWidget(box, i // 2, i % 2)
            self.notice_kinds[key] = box
        v.addWidget(SettingRow("Which notices may interrupt", "Unticked kinds are still written to Activity, without a pop-up, caption or sound. Your reminders always come through.", kinds))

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

    def _notice_kind(self, key: str) -> None:
        self._set("presence_notice_off", [k for k, b in self.notice_kinds.items() if not b.isChecked()])

    def _set(self, key: str, value) -> None:
        self.settings.set(key, value)
        self.changed.emit(key)

    def _set_name(self) -> None:
        from ..services.presence.spoken import clean_name

        name = clean_name(self.call_me.text())
        self.call_me.setText(name)
        if name != str(self.settings.get("presence_call_me") or ""):
            self._set("presence_call_me", name)

    def _orb_value(self) -> str:
        if not self.settings.get("cockpit_orb"):
            return "off"
        return "always" if self.settings.get("presence_orb_mode") == "always" else "away"

    def _set_orb(self, value: str) -> None:
        if value != "off":
            self.settings.set("presence_orb_mode", value)
        self._set("cockpit_orb", value != "off")

    def show_orb(self) -> None:
        """The orb was turned on or off elsewhere (top bar, Settings → Cockpit)."""
        i = self.orb.findData(self._orb_value())
        if i != self.orb.currentIndex():
            self.orb.blockSignals(True)
            self.orb.setCurrentIndex(i)
            self.orb.blockSignals(False)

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
