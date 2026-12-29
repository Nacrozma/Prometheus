"""The Qt side of Presence: owns the voice pipeline's phase machine and the system-wide shortcut, and re-emits
their events (which arrive on background threads) as queued Qt signals on the GUI thread.

It decides nothing about the conversation: the main window routes `talk` to the Companion, the Cockpit or ORBIT,
exactly as the in-app shortcut does, so there is one talk path whatever pressed it.
"""

from __future__ import annotations

from typing import Optional

from PyQt6.QtCore import QObject, QTimer, pyqtSignal

from ..services.presence import state as S
from ..services.presence.hotkey import DEFAULT_COMBO, GlobalHotkey, HotkeyStatus, parse
from ..services.presence.privacy import GATE


class PresenceBridge(QObject):
    #: the system-wide shortcut was pressed (GUI thread)
    talk = pyqtSignal()
    #: a voice-pipeline transition was accepted (GUI thread)
    transition = pyqtSignal(object)
    #: Private mode turned on or off
    private_changed = pyqtSignal(bool)
    #: the system-wide shortcut's registration changed
    shortcut_changed = pyqtSignal(object)

    _hotkey_hit = pyqtSignal()           # from the hotkey thread
    _phase_hit = pyqtSignal(object)      # from whichever thread sent the event

    def __init__(self, settings, parent: Optional[QObject] = None, backend: Optional[str] = None):
        super().__init__(parent)
        self.settings = settings
        self._backend = backend
        self.pipeline = S.VoicePipeline(wake_enabled=False)
        self._hotkey: Optional[GlobalHotkey] = None
        self.shortcut = HotkeyStatus(False, "none", self.combo())
        self._hotkey_hit.connect(self.talk.emit)
        self._phase_hit.connect(self._on_transition)
        self.pipeline.subscribe(self._phase_hit.emit)
        self._timer = QTimer(self)        # time-outs only while a timed phase is active
        self._timer.setInterval(250)
        self._timer.timeout.connect(self.pipeline.expire)
        if bool(settings.get("presence_private")):
            self.set_private(True, save=False)

    # ----- shortcut -----
    def combo(self) -> str:
        text = str(self.settings.get("presence_hotkey") or DEFAULT_COMBO)
        try:
            return parse(text).text
        except ValueError:
            return DEFAULT_COMBO

    def start_shortcut(self) -> HotkeyStatus:
        """(Re)register the system-wide shortcut from the settings. Off in settings: nothing is registered."""
        self.stop_shortcut()
        combo = self.combo()
        if not bool(self.settings.get("presence_hotkey_global")):
            self.shortcut = HotkeyStatus(False, "none", combo, error=f"{combo} works only while Prometheus is in front (system-wide is off).")
        else:
            self._hotkey = GlobalHotkey(combo, self._hotkey_hit.emit, backend=self._backend)
            self.shortcut = self._hotkey.start()
            if not self.shortcut.active:
                self._hotkey.stop()
                self._hotkey = None
        self.shortcut_changed.emit(self.shortcut)
        return self.shortcut

    def set_combo(self, text: str) -> HotkeyStatus:
        """Validate, store and register a new combination. Raises ValueError (with a sentence) if invalid."""
        combo = parse(text).text
        self.settings.set("presence_hotkey", combo)
        return self.start_shortcut()

    def stop_shortcut(self) -> None:
        if self._hotkey is not None:
            self._hotkey.stop()
            self._hotkey = None

    # ----- Private mode -----
    def private(self) -> bool:
        return GATE.private

    def set_private(self, on: bool, save: bool = True) -> None:
        on = bool(on)
        GATE.set_private(on)
        in_private = self.pipeline.phase == S.PRIVATE
        if on and not in_private:
            self.pipeline.send("private_on")
        elif not on and in_private:
            self.pipeline.send("private_off")
        if save:
            self.settings.set("presence_private", on)
        self.private_changed.emit(on)

    # ----- state -----
    def display(self, cockpit_state: str, approval_waiting: bool) -> str:
        snap = self.pipeline.snapshot()
        return S.display_state(cockpit_state, snap.phase, snap.interrupted, approval_waiting)

    def _on_transition(self, t: S.Transition) -> None:
        if t.after in S.TIMEOUTS:
            self._timer.start()
        else:
            self._timer.stop()
        self.transition.emit(t)

    def shutdown(self) -> None:
        self._timer.stop()
        self.stop_shortcut()
