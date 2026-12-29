"""The Qt side of Presence: owns the voice pipeline's phase machine, the system-wide shortcut and the audio engine
(the one microphone owner for hands-free voice), and re-emits their events, which arrive on background threads,
as queued Qt signals on the GUI thread.

It decides nothing about the conversation: the main window routes `talk` and `heard` to the Companion, the
Cockpit or ORBIT, so there is one talk path whatever pressed it.

The engine exists only once voice input (whisper.cpp + a model) is set up. With the wake word off it opens the
microphone only for a request (shortcut); with the wake word on (and its models downloaded) it also listens
for "Prometheus" in memory.
"""

from __future__ import annotations

import threading
from typing import Callable, Dict, Optional

from PyQt6.QtCore import QObject, QThread, QTimer, pyqtSignal

from ..services import local_stt
from ..services.presence import models
from ..services.presence import state as S
from ..services.presence.audio import AudioEngine, SoundDeviceSource
from ..services.presence.echo import ReferenceBuffer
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

    #: a hands-free request was transcribed (Heard; GUI thread)
    heard = pyqtSignal(object)
    #: microphone level while the engine records, 0..1 (GUI thread)
    level = pyqtSignal(float)
    #: wake word / model / voice-input status changed (dict from voice_status)
    voice_changed = pyqtSignal(dict)
    #: model download progress: (what, done bytes, total bytes)
    setup_progress = pyqtSignal(str, int, int)
    #: the person talked over a reply; the speech was already stopped (GUI thread)
    barged_in = pyqtSignal()
    #: the microphone indicator changed (presence.state.microphone dict): phase changes and the device opening
    mic_changed = pyqtSignal(dict)

    _hotkey_hit = pyqtSignal()           # from the hotkey thread
    _phase_hit = pyqtSignal(object)      # from whichever thread sent the event
    _heard_hit = pyqtSignal(object)      # from the transcription thread
    _level_hit = pyqtSignal(float)       # from the analysis thread
    _barge_hit = pyqtSignal()            # from the analysis thread
    _mic_hit = pyqtSignal(bool)          # from the analysis thread: the device opened / closed

    def __init__(self, settings, parent: Optional[QObject] = None, backend: Optional[str] = None,
                 data_dir: str = "", source_factory: Optional[Callable[[], object]] = None,
                 transcriber: Optional[Callable] = None):
        super().__init__(parent)
        self.settings = settings
        self._backend = backend
        self.data_dir = data_dir
        self._source_factory = source_factory or SoundDeviceSource
        self._transcriber = transcriber
        self.engine: Optional[AudioEngine] = None
        #: what the speaker plays (the speech player's tap writes it); the echo canceller's reference
        self.reference = ReferenceBuffer()
        #: stops speaking now; must be thread-safe (the main window sets SpeechService.stop)
        self.stop_speech: Callable[[], None] = lambda: None
        self._setup: Optional[_ModelSetup] = None
        self._last_level = 0.0
        self.pipeline = S.VoicePipeline(wake_enabled=False)
        self._hotkey: Optional[GlobalHotkey] = None
        self.shortcut = HotkeyStatus(False, "none", self.combo())
        self._hotkey_hit.connect(self.talk.emit)
        self._phase_hit.connect(self._on_transition)
        self._heard_hit.connect(self.heard.emit)
        self._level_hit.connect(self.level.emit)
        self._barge_hit.connect(self.barged_in.emit)
        self._device_open = False
        self._mic_hit.connect(self._on_mic)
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
        if t.after not in S.RECORDING:
            self.level.emit(0.0)
        if {t.before, t.after} & {S.OFF, S.MONITORING, S.PRIVATE, S.ERROR}:
            self.voice_changed.emit(self.voice_status())
        self.mic_changed.emit(S.microphone(t.after, self._device_open))
        self.transition.emit(t)

    # ----- hands-free voice -----
    def stt_ready(self) -> bool:
        return bool(self.data_dir) and bool(local_stt.status(self.data_dir)["ready"])

    def wake_wanted(self) -> bool:
        return bool(self.settings.get("presence_wake"))

    def voice_status(self) -> Dict[str, object]:
        m = models.status(self.data_dir) if self.data_dir else {"ready": False, "runtime": False, "text": ""}
        stt = self.stt_ready()
        listening = self.pipeline.phase in (S.MONITORING, S.WAKE, S.CAPTURING)
        if not stt:
            text = "Needs voice input first: Settings → Voice → Set up voice input."
        elif not self.wake_wanted():
            text = "Off. The talk shortcut still works: speak, and it stops by itself when you finish."
        elif not m["ready"]:
            text = m["text"] if not m.get("runtime", True) else "The wake word needs an 18 MB download (official sherpa-onnx releases, checked by SHA-256)."
        elif self.private():
            text = "Paused: Private mode is on."
        elif self.pipeline.phase == S.ERROR:
            text = self.pipeline.snapshot().error or "The microphone stopped."
        elif listening:
            text = "Listening for “Prometheus” on this computer. Audio is checked in memory and thrown away until you say it."
        else:
            text = "Starting…"
        return {"stt": stt, "models": m, "wake": self.wake_wanted(), "listening": listening,
                "downloading": self._setup is not None, "text": text}

    def _ensure_engine(self) -> Optional[AudioEngine]:
        if self.engine is None and self.stt_ready():
            from ..services.presence.vad import make_vad
            from ..services.presence.wake import WakeDetector

            data = self.data_dir
            sens = lambda: str(self.settings.get("presence_wake_sensitivity") or "balanced")
            transcribe = self._transcriber or (lambda pcm: local_stt.transcribe(data, pcm))
            self.engine = AudioEngine(
                self.pipeline, self._source_factory,
                (lambda: WakeDetector(data, sens())) if models.status(data)["ready"] else None,
                lambda: make_vad(models.vad_path(data)), transcribe, self._heard_hit.emit, self._on_level,
                reference=self.reference, on_barge_in=self._on_barge_in,
                barge_in_enabled=lambda: bool(self.settings.get("presence_barge_in")), on_mic=self._mic_hit.emit)
            self.engine.start()
        return self.engine

    def microphone(self) -> Dict[str, str]:
        """The indicator the orb and tray show: the phase, and whether the device is really open."""
        return S.microphone(self.pipeline.phase, self._device_open)

    def _on_mic(self, is_open: bool) -> None:
        if is_open != self._device_open:
            self._device_open = is_open
            self.mic_changed.emit(self.microphone())

    def _on_barge_in(self) -> None:                     # analysis thread: stop first, tell the GUI after
        try:
            self.stop_speech()
        finally:
            self._barge_hit.emit()

    def _on_level(self, rms: float) -> None:            # analysis thread: only while recording, at most ~10/s
        if self.pipeline.phase in S.RECORDING:
            lvl = min(1.0, rms * 5.5)
            if abs(lvl - self._last_level) > 0.02:
                self._last_level = lvl
                self._level_hit.emit(lvl)

    def start_voice(self) -> Dict[str, object]:
        """Apply the wake-word setting: build (or rebuild) the engine and monitor, or stop monitoring."""
        if self.engine is not None:
            self.engine.stop()
            self.engine = None
        wake = self.wake_wanted() and self.stt_ready() and models.status(self.data_dir)["ready"] if self.data_dir else False
        self.pipeline.set_wake(bool(wake))
        if self.pipeline.phase == S.ERROR:
            self.pipeline.send("cancel", "settings changed")
        if wake or self.stt_ready():
            self._ensure_engine()
        st = self.voice_status()
        self.voice_changed.emit(st)
        return st

    def can_talk(self) -> bool:
        """Whether the shortcut talks through the engine (hands-free endpointing)."""
        return self._ensure_engine() is not None

    def talk_now(self) -> None:
        eng = self._ensure_engine()
        if eng is not None:
            if self.pipeline.phase == S.ERROR:
                self.pipeline.send("cancel", "trying again")
            eng.talk()

    def setup_models(self) -> None:
        if self._setup is not None or not self.data_dir:
            return
        self._setup = _ModelSetup(self.data_dir)
        self._setup.progress.connect(self.setup_progress.emit)
        self._setup.done.connect(self._setup_done)
        self._setup.start()
        self.voice_changed.emit(self.voice_status())

    def _setup_done(self, error: str) -> None:
        job, self._setup = self._setup, None
        if job is not None:
            job.wait(2000)
        st = self.start_voice()
        if error:
            st = dict(st, text=f"Download failed: {error}")
            self.voice_changed.emit(st)

    def shutdown(self) -> None:
        self._timer.stop()
        self.stop_shortcut()
        if self._setup is not None:
            self._setup.cancel.set()
            self._setup.wait(3000)
            self._setup = None
        if self.engine is not None:
            self.engine.stop()
            self.engine = None


class _ModelSetup(QThread):
    progress = pyqtSignal(str, int, int)
    done = pyqtSignal(str)               # "" or the error sentence

    def __init__(self, data_dir: str):
        super().__init__()
        self.data_dir = data_dir
        self.cancel = threading.Event()

    def run(self) -> None:
        try:
            models.setup(self.data_dir, lambda what, got, total: self.progress.emit(what, got, total), self.cancel)
            self.done.emit("")
        except local_stt.Cancelled:
            self.done.emit("cancelled")
        except Exception as e:           # SetupError has a sentence; anything else is named
            self.done.emit(str(e) or type(e).__name__)
