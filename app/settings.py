"""Desktop-only settings (window behaviour, workspace, first run). Stored as JSON in the data folder,
written atomically. Provider keys are NOT stored here (see credentials.py); the assistant's own
settings stay in prometheus_config.json, owned by gui_config.py."""

from __future__ import annotations

import copy
import os
import sys
from typing import Any, Dict

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from state_io import atomic_write_json, quarantine_file, read_json_state  # noqa: E402

FILE_NAME = "desktop_settings.json"

DEFAULTS: Dict[str, Any] = {
    "version": 1,
    "first_run_done": False,
    "workspace": "",
    "close_to_tray": False,
    "launch_at_login": False,
    "show_notifications": True,
    "reduced_motion": False,
    "auto_approve": False,                  # low and moderate actions only; high and critical always ask
    "low_risk_auto": False,                 # run low-risk desktop actions (open a website / workspace document) without asking
    "global_shortcut": "",
    "window_geometry": [],
    "nav_collapsed": False,
    "last_section": "Home",
    #: Home sections the owner chose to hide (Customize on Home).
    "home_hidden": [],
    #: Companion panels shown beside the conversation (toggled in the Companion, remembered).
    "companion_history": True,
    #: Stellar Genesis, the start-up sequence (everyday version on normal starts; a still frame under Reduce motion).
    "launch_animation": True,
    #: The version (major.minor) whose full cinematic introduction has played; a feature update plays it once more.
    "launch_intro_seen": "",
    "companion_context": False,
    #: A folder to import data from at the next start (before the core loads its state).
    "pending_import": "",
    #: ORBIT: continuous conversation (listen again after each reply) or push-to-talk.
    "orbit_continuous": True,
    #: ORBIT: seconds of quiet that end your turn, and how quiet speech may be (0..1).
    "orbit_silence": 1.2,
    "orbit_sensitivity": 0.5,
    #: ORBIT: autonomy for new sessions (approval_first, balanced, advanced).
    "orbit_autonomy": "approval_first",
    #: Spoken replies (one shared speech service for Companion and ORBIT). speech_engine "" means "not
    #: decided yet": resolved once at start (upgrade keeps Microsoft online, fresh install starts local).
    "speech_enabled": True,
    "speech_engine": "",
    "speech_voice_local": "en_GB-alba-medium",
    "speech_voice_online": "en-US-ChristopherNeural",
    "speech_voice_premium": "JBFqnCBsd6RMkjVDRZzb",   # an ElevenLabs voice ID (premium voice, opt-in)
    "speech_premium_consent": False,                   # agreed to send reply text to ElevenLabs
    "speech_premium_usage": {},                        # {"month": "YYYY-MM", "chars": n}: counted by Prometheus
    "speech_speed": 1.0,
    #: ORBIT visual experience (each value really changes rendering; Reduce motion above overrides all motion).
    "orbit_fx_intensity": "spectacular",
    "orbit_fx_particles": "high",
    "orbit_fx_depth": "immersive",
    "orbit_fx_camera": "gentle",
    "orbit_fx_cinematic": True,
    "orbit_fx_energy": True,
    "orbit_fx_sound": False,
    "orbit_fx_volume": 0.5,
    #: the full entry sequence plays the first time; later entries are short
    "orbit_intro_seen": False,
    #: ORBIT: the last session, reopened when you return.
    "orbit_session": "",
    #: Cockpit (Overview → Cockpit; Settings → Cockpit)
    "cockpit_open_at_start": False,
    #: the floating orb is off until you turn it on: an always-on-top window is never opened unasked
    "cockpit_orb": False,
    "cockpit_orb_pos": {},          # {"screen", "dx", "dy"}: relative to the screen it was on
    "cockpit_telemetry": "normal",  # "normal" or "slow" (five times less often)
    "cockpit_interrupt_estop": True,
    "cockpit_gestures": False,      # experimental; needs opencv-python and mediapipe, and consent
    "cockpit_gesture_consent": False,
    #: Presence (docs/PRESENCE_ARCHITECTURE_AUDIT.md): the talk shortcut, registered system-wide when the
    #: system allows it, and Private mode (microphone closed for every recorder until turned off).
    "presence_hotkey": "Ctrl+Shift+Space",
    "presence_hotkey_global": True,
    "presence_private": False,
    "presence_wake": False,                 # always-listening wake word: opt-in
    "presence_wake_sensitivity": "balanced",
    "presence_submit": "hands_free",        # hands_free | review
    "presence_barge_in": False,             # interrupt a spoken reply by talking (echo-cancelled): opt-in
    "presence_spoken": "voice",             # shorten spoken replies: voice (requests made by voice) | always | never
    "presence_answer_aloud": True,          # answer a voice request aloud even when "Speak replies" is off
    "presence_call_me": "",                 # optional name used in the first spoken acknowledgement of a session
    "presence_orb_mode": "away",            # floating orb: away (only when Prometheus is not in front) | always
    "presence_orb_size": "default",         # small | default | large
    #: desktop awareness (Phase I): context added to each request, never stored
    "presence_aware_prometheus": True,      # time, workspace, files changed today, next reminder (Prometheus's own data)
    "presence_aware_app": "off",            # the last app used outside Prometheus: off | app | title (app + window title)
    "presence_screen_look": True,           # "look at my screen": one capture, only when your message asks, cancellable
    #: proactive notices (Phase K)
    "presence_quiet": "off",                # quiet hours preset (proactive.QUIET): only urgent notices break through
    "presence_brief": "off",                # morning brief time, or off
    "presence_brief_last": "",              # the date of the last brief (once a day)
    "presence_notice_voice": False,         # say urgent notices aloud (never during quiet hours)
    "presence_notice_off": [],              # notice categories kept to the history only (proactive.CATEGORIES)
}

TYPES = {k: type(v) for k, v in DEFAULTS.items()}


class DesktopSettings:
    def __init__(self, data_dir: str):
        self.path = os.path.join(data_dir, FILE_NAME)
        self.data: Dict[str, Any] = copy.deepcopy(DEFAULTS)
        self.load_error = ""
        self.load()

    def load(self) -> None:
        self.data = copy.deepcopy(DEFAULTS)
        if not os.path.exists(self.path):
            return
        try:
            raw = read_json_state(self.path)
            if not isinstance(raw, dict):
                raise ValueError("not a JSON object")
        except Exception as e:
            moved = quarantine_file(self.path)
            self.load_error = f"{type(e).__name__}: {e}" + (f" (kept as {os.path.basename(moved)})" if moved else "")
            return
        for k, v in raw.items():
            if k in DEFAULTS and isinstance(v, TYPES[k]) and not (TYPES[k] is int and isinstance(v, bool)):
                self.data[k] = v

    def get(self, key: str) -> Any:
        return self.data[key]

    def set(self, key: str, value: Any) -> bool:
        if key not in DEFAULTS:
            raise KeyError(key)
        if not isinstance(value, TYPES[key]):
            raise TypeError(f"{key} must be {TYPES[key].__name__}")
        self.data[key] = value
        return atomic_write_json(self.path, self.data, prefix="desktop_")
