"""The shared speech service as Qt signals, owned by the main window and used by Companion and ORBIT.

Worker-thread callbacks become signals, so pages update their avatar and state on the UI thread. The pages
call `speak`, `stop` and read `is_busy` / `enabled`; they never create their own speech engine.
"""

from __future__ import annotations

from typing import Callable, Optional, Tuple

from PyQt6.QtCore import QObject, pyqtSignal

from ..services import speech as S


class SpeechBridge(QObject):
    level = pyqtSignal(float)  # real playback level 0..1
    speaking = pyqtSignal(bool)  # audio actually started / finished playing
    error = pyqtSignal(str)  # the chosen engine could not speak (or the premium voice fell back to the local one)
    usage = pyqtSignal(int)  # characters sent to the premium voice (counted on the GUI thread)
    _usage_hit = pyqtSignal(int)

    def __init__(self, data_dir: str, settings, service: Optional[S.SpeechService] = None, parent=None):
        super().__init__(parent)
        self.settings = settings
        self.service = service or S.SpeechService(data_dir, S.prefs_from(settings))
        self.service.on_level = self.level.emit
        self.service.on_speaking = self.speaking.emit
        self.service.on_error = self.error.emit
        self._key: Optional[str] = None
        self._creds = None
        prem = self.service.engines.get("premium")
        if isinstance(prem, S.PremiumEngine):
            prem.consent_fn = lambda: bool(settings.get("speech_premium_consent"))
            prem.key_fn = self.premium_key
            prem.on_usage = self._usage_hit.emit
        self._usage_hit.connect(self._count_usage)

    # --- premium voice ---
    def premium_key(self) -> str:
        """The ElevenLabs key: the environment (or .env) first, then the system credential store. Cached until
        `forget_key()`; never logged."""
        if self._key is None:
            import os

            key = os.environ.get(S.PREMIUM_KEY, "").strip()
            if not key:
                try:
                    from ..credentials import CredentialStore

                    self._creds = self._creds or CredentialStore()
                    key = (self._creds.get(S.PREMIUM_KEY) or "").strip() if self._creds.available else ""
                except Exception:
                    key = ""
            self._key = key
        return self._key

    def forget_key(self) -> None:
        self._key = None

    def _count_usage(self, chars: int) -> None:
        import time

        month = time.strftime("%Y-%m")
        u = self.settings.get("speech_premium_usage") or {}
        n = int(u.get("chars", 0)) if isinstance(u, dict) and u.get("month") == month else 0
        self.settings.set("speech_premium_usage", {"month": month, "chars": n + int(chars)})
        self.usage.emit(int(chars))

    def premium_usage(self) -> int:
        """Characters sent to ElevenLabs this calendar month, as counted by Prometheus."""
        import time

        u = self.settings.get("speech_premium_usage") or {}
        return int(u.get("chars", 0)) if isinstance(u, dict) and u.get("month") == time.strftime("%Y-%m") else 0

    @property
    def enabled(self) -> bool:
        return self.service.enabled

    @property
    def is_busy(self) -> bool:
        return self.service.is_busy

    @property
    def local(self) -> bool:
        """The chosen voice runs on this computer (nothing is sent anywhere to speak)."""
        return self.service.settings()["engine"] == "local"

    def speak(self, text: str, force: bool = False) -> bool:
        """`force` speaks even with Speak replies off: only for a voice request with "Answer voice requests aloud"
        on, and only with a voice on this computer (the Companion checks `local`)."""
        return self.service.speak(text, force=force)

    def stop(self) -> None:
        self.service.stop()

    def set_muted(self, muted: bool) -> None:
        self.service.set_muted(muted)

    def availability(self) -> Tuple[bool, str]:
        return self.service.availability()

    def describe(self) -> str:
        s = self.service.settings()
        if not s["enabled"]:
            return "Spoken replies: off"
        ok, why = self.availability()
        where = {"local": "on this computer", "premium": "ElevenLabs premium voice (reply text is sent to ElevenLabs)"}.get(
            s["engine"], "Microsoft online (reply text is sent to Microsoft)")
        return f"Spoken replies: {where}" + ("" if ok else f" — not ready: {why}")

    def test(self, done: Callable[[bool, str], None], owner=None) -> None:
        from .widgets import run_bg

        run_bg(lambda: self.service.test(), lambda r: done(*r), lambda m: done(False, m.splitlines()[0]), owner=owner or self)

    def shutdown(self) -> None:
        self.service.shutdown()
