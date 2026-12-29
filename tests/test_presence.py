"""Presence: the voice-pipeline phase machine, the display state and the system-wide shortcut."""

from __future__ import annotations

import ctypes
import json
import ctypes.util
import os
import shutil
import subprocess
import sys
import textwrap
import threading
import time

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from app.services.presence import hotkey as H  # noqa: E402
from app.services.presence import state as S  # noqa: E402


class Clock:
    def __init__(self):
        self.t = 100.0

    def __call__(self):
        return self.t


# ------------------------------------------------------------------------------------------------ phases
def test_starts_off_or_monitoring():
    assert S.VoicePipeline().phase == S.OFF
    assert S.VoicePipeline(wake_enabled=True).phase == S.MONITORING


def test_wake_flow_to_transcript_returns_to_monitoring():
    p = S.VoicePipeline(wake_enabled=True)
    for ev, after in [("wake_detected", S.WAKE), ("capture_started", S.CAPTURING), ("speech_ended", S.TRANSCRIBING),
                      ("transcript_ready", S.MONITORING)]:
        t = p.send(ev)
        assert t.accepted and t.after == after, ev


def test_without_wake_word_the_pipeline_rests_off():
    p = S.VoicePipeline(wake_enabled=False)
    assert not p.send("wake_detected").accepted          # no wake word: a detection cannot move it
    assert p.send("talk_pressed").after == S.CAPTURING
    assert p.send("talk_pressed").after == S.TRANSCRIBING  # second press ends the turn now
    assert p.send("transcript_ready").after == S.OFF


def test_private_mode_blocks_everything_until_turned_off():
    p = S.VoicePipeline(wake_enabled=True)
    p.send("capture_started")
    assert p.send("private_on").after == S.PRIVATE
    snap = p.snapshot()
    assert not snap.mic_open and not snap.recording
    for ev in ("wake_detected", "talk_pressed", "capture_started", "barge_in", "speech_ended", "wake_enabled", "cancel"):
        t = p.send(ev)
        assert not t.accepted and p.phase == S.PRIVATE, ev
        assert "Private mode" in t.reason
    assert p.send("private_off").after == S.MONITORING


def test_private_off_respects_wake_preference_changed_meanwhile():
    p = S.VoicePipeline(wake_enabled=True)
    p.send("private_on")
    p.set_wake(False)                      # stored while private, not applied
    assert p.phase == S.PRIVATE
    assert p.send("private_off").after == S.OFF


def test_refused_events_change_nothing_and_are_recorded():
    p = S.VoicePipeline()
    t = p.send("speech_ended")
    assert not t.accepted and t.before == t.after == S.OFF
    assert p.snapshot(history=5).history[-1].reason


def test_unknown_event_is_a_programming_error():
    with pytest.raises(ValueError):
        S.VoicePipeline().send("open_the_pod_bay_doors")


def test_barge_in_marks_interrupted_until_the_turn_ends():
    p = S.VoicePipeline(wake_enabled=True)
    p.send("barge_in")
    snap = p.snapshot()
    assert snap.phase == S.CAPTURING and snap.interrupted
    assert S.display_state("speaking", snap.phase, snap.interrupted) == "interrupted"
    p.send("speech_ended")
    assert not p.snapshot().interrupted


def test_failure_records_error_and_cancel_recovers():
    p = S.VoicePipeline(wake_enabled=True)
    p.send("failed", "Microphone unplugged")
    snap = p.snapshot()
    assert snap.phase == S.ERROR and snap.error == "Microphone unplugged"
    assert p.send("cancel").after == S.MONITORING
    assert p.snapshot().error == ""


def test_timeouts_only_when_overdue():
    clock = Clock()
    p = S.VoicePipeline(wake_enabled=True, clock=clock)
    p.send("wake_detected")
    clock.t += S.TIMEOUTS[S.WAKE] - 0.1
    assert p.expire() is None
    clock.t += 0.2
    t = p.expire()
    assert t is not None and t.after == S.MONITORING and t.detail == "timed out"
    assert p.expire() is None              # monitoring has no time-out


def test_latency_is_measured_from_real_events():
    clock = Clock()
    p = S.VoicePipeline(wake_enabled=True, clock=clock)
    for ms in (120, 180, 150):
        p.send("wake_detected")
        clock.t += ms / 1000
        p.send("capture_started")
        p.send("speech_ended")
        clock.t += 0.9
        p.send("transcript_ready")
    s = p.latency.summary()
    assert s["wake_to_listening"]["n"] == 3
    assert s["wake_to_listening"]["median"] == pytest.approx(150, abs=0.01)
    assert s["speech_end_to_text"]["median"] == pytest.approx(900, abs=0.01)


def test_percentile_and_bad_samples():
    assert S.percentile([], 50) == 0
    assert S.percentile([1, 2, 3, 4], 50) == 2.5
    assert S.percentile(list(range(101)), 95) == 95
    log = S.LatencyLog()
    log.record("x", -1)
    log.record("x", float("nan"))
    assert log.summary() == {}


def test_listeners_get_transitions_and_a_broken_one_is_contained():
    p = S.VoicePipeline(wake_enabled=True)
    got = []
    p.subscribe(lambda t: 1 / 0)
    unsub = p.subscribe(got.append)
    p.send("wake_detected")
    unsub()
    p.send("capture_started")
    assert [t.event for t in got] == ["wake_detected"]


def test_thread_safety_under_concurrent_events():
    p = S.VoicePipeline(wake_enabled=True)
    events = ["wake_detected", "capture_started", "speech_ended", "transcript_ready", "barge_in", "cancel",
              "talk_pressed"]

    def hammer(seed):
        for i in range(400):
            p.send(events[(i * seed) % len(events)])

    threads = [threading.Thread(target=hammer, args=(k,)) for k in (1, 3, 5, 7)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert p.phase in S.PHASES
    # every accepted transition chains from the previous one's end state
    hist = [t for t in p.snapshot(history=200).history if t.accepted]
    for a, b in zip(hist, hist[1:]):
        assert b.before == a.after


def test_every_transition_target_is_a_phase():
    for ev, table in S.TRANSITIONS.items():
        for src, dst in table.items():
            assert src in S.PHASES or src == "*", (ev, src)
            assert dst in S.PHASES or dst == S._IDLE, (ev, dst)


# ------------------------------------------------------------------------------------------------ display
@pytest.mark.parametrize("cockpit, phase, interrupted, approval, expected", [
    ("idle", S.MONITORING, False, False, "dormant"),
    ("success", S.OFF, False, False, "dormant"),
    ("idle", S.WAKE, False, False, "wake"),
    ("idle", S.CAPTURING, False, False, "listening"),
    ("speaking", S.CAPTURING, True, False, "interrupted"),
    ("idle", S.TRANSCRIBING, False, False, "transcribing"),
    ("thinking", S.MONITORING, False, False, "thinking"),
    ("working", S.MONITORING, False, False, "working"),
    ("speaking", S.MONITORING, False, False, "speaking"),
    ("working", S.CAPTURING, False, True, "approval"),
    ("approval", S.MONITORING, False, False, "approval"),
    ("fault", S.MONITORING, False, False, "error"),
    ("idle", S.ERROR, False, False, "error"),
    ("thinking", S.ERROR, False, False, "thinking"),      # a voice failure does not hide a running reply
    ("disconnected", S.OFF, False, False, "offline"),
    ("thinking", S.PRIVATE, False, True, "private"),      # Private wins: the person asked for it
])
def test_display_state(cockpit, phase, interrupted, approval, expected):
    assert S.display_state(cockpit, phase, interrupted, approval) == expected
    assert S.describe(expected)["label"]


def test_every_cockpit_state_maps():
    from app.services import cockpit as C

    for key in C.STATES:
        assert S.display_state(key, S.OFF) in S.DISPLAY


def test_microphone_indicator_follows_the_phase_only():
    assert S.microphone(S.CAPTURING)["dot"] == "recording"
    assert S.microphone(S.WAKE)["dot"] == "recording"
    assert S.microphone(S.MONITORING)["dot"] == "monitoring"
    assert S.microphone(S.PRIVATE)["dot"] == "private"
    assert S.microphone(S.PRIVATE, device_open=True)["dot"] == "private"
    assert S.microphone(S.OFF, device_open=True)["dot"] == "monitoring"      # barge-in: open while it speaks
    assert "talk over a reply" in S.microphone(S.OFF, device_open=True)["text"]
    assert S.microphone(S.CAPTURING, device_open=True)["dot"] == "recording"
    assert S.microphone(S.OFF)["dot"] == "off"


# ------------------------------------------------------------------------------------------------ shortcut parsing
@pytest.mark.parametrize("text, mods, key", [
    ("Ctrl+Shift+Space", {"ctrl", "shift"}, "Space"),
    ("control + alt + p", {"ctrl", "alt"}, "P"),
    ("Win+F13", {"win"}, "F13"),
    ("Super+Return", {"win"}, "Enter"),
    ("Ctrl+1", {"ctrl"}, "1"),
])
def test_parse(text, mods, key):
    c = H.parse(text)
    assert c.modifiers == frozenset(mods) and c.key == key


@pytest.mark.parametrize("text", ["", "Space", "Shift+A", "Ctrl+A+B", "Ctrl+F25", "Ctrl+é", "Ctrl+Shift"])
def test_parse_refuses_with_a_sentence(text):
    with pytest.raises(ValueError) as e:
        H.parse(text)
    assert str(e.value).endswith(".")


def test_text_is_canonical():
    assert H.parse("shift+ctrl+space").text == "Ctrl+Shift+Space"


def test_windows_codes():
    mods, vk = H.windows_codes(H.parse("Ctrl+Shift+Space"))
    assert mods == 0x0002 | 0x0004 | H.MOD_NOREPEAT and vk == 0x20
    assert H.windows_codes(H.parse("Alt+F1"))[1] == 0x70
    assert H.windows_codes(H.parse("Ctrl+K"))[1] == ord("K")


def test_x11_codes():
    assert H.x11_codes(H.parse("Ctrl+Shift+Space")) == ((1 << 2) | 1, "space")
    assert H.x11_codes(H.parse("Alt+PageUp")) == (1 << 3, "Prior")
    assert H.x11_codes(H.parse("Win+K")) == (1 << 6, "k")


def test_no_backend_reports_honestly():
    hk = H.GlobalHotkey("Ctrl+Shift+Space", lambda: None, backend="none")
    st = hk.start()
    assert not st.active and st.error
    assert "Prometheus is in front" in H.HotkeyStatus(False, "none", "Ctrl+Shift+Space").sentence()


def test_debounce():
    clock = Clock()
    hits = []
    hk = H.GlobalHotkey("Ctrl+Shift+Space", lambda: hits.append(1), backend="none", clock=clock)
    hk._fire()
    clock.t += 0.1
    hk._fire()                         # auto-repeat
    clock.t += H.DEBOUNCE_S
    hk._fire()
    assert len(hits) == 2 and hk.status.presses == 2


def test_failing_callback_does_not_break_the_shortcut():
    hk = H.GlobalHotkey("Ctrl+Shift+Space", lambda: 1 / 0, backend="none")
    hk._fire()
    assert hk.status.presses == 1


# ------------------------------------------------------------------------------------------------ X11, for real
_X11_SCRIPT = textwrap.dedent(r"""
    import ctypes, ctypes.util, sys, threading, time
    sys.path.insert(0, sys.argv[1])
    from app.services.presence import hotkey as H

    hits = threading.Event()
    hk = H.GlobalHotkey("Ctrl+Shift+Space", hits.set)
    st = hk.start()
    assert st.backend == "x11" and st.active, st

    # a second client grabbing the same combination is refused: reported as a conflict
    other = H.GlobalHotkey("Ctrl+Shift+Space", lambda: None)
    st2 = other.start()
    assert not st2.active and st2.conflict, st2
    other.stop()

    # press Ctrl+Shift+Space through XTest, as a keyboard would
    x = ctypes.CDLL(ctypes.util.find_library("X11"))
    xt = ctypes.CDLL(ctypes.util.find_library("Xtst"))
    x.XOpenDisplay.restype = ctypes.c_void_p
    x.XStringToKeysym.restype = ctypes.c_ulong
    x.XKeysymToKeycode.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
    xt.XTestFakeKeyEvent.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_int, ctypes.c_ulong]
    x.XFlush.argtypes = [ctypes.c_void_p]
    d = x.XOpenDisplay(None)
    codes = [x.XKeysymToKeycode(d, x.XStringToKeysym(s)) for s in (b"Control_L", b"Shift_L", b"space")]
    t0 = time.perf_counter()
    for c in codes: xt.XTestFakeKeyEvent(d, c, 1, 0)
    for c in reversed(codes): xt.XTestFakeKeyEvent(d, c, 0, 0)
    x.XFlush(d)
    assert hits.wait(3), "the grabbed shortcut never fired"
    print("latency_ms", round((time.perf_counter() - t0) * 1000, 2))

    # a plain Space (no modifiers) is not captured
    hits.clear()
    xt.XTestFakeKeyEvent(d, codes[2], 1, 0); xt.XTestFakeKeyEvent(d, codes[2], 0, 0); x.XFlush(d)
    time.sleep(0.6)
    assert not hits.is_set(), "plain Space was captured"
    hk.stop()
    assert not hk.status.active

    # after stop the combination is free again
    again = H.GlobalHotkey("Ctrl+Shift+Space", lambda: None)
    assert again.start().active
    again.stop()
    print("ok")
""")


@pytest.mark.skipif(not sys.platform.startswith("linux") or not shutil.which("xvfb-run")
                    or not ctypes.util.find_library("Xtst"), reason="needs Linux, xvfb-run and libXtst")
def test_x11_global_shortcut_grabs_fires_and_detects_conflict(tmp_path):
    script = tmp_path / "x11_hotkey.py"
    script.write_text(_X11_SCRIPT, encoding="utf-8")
    env = {k: v for k, v in os.environ.items() if k not in ("WAYLAND_DISPLAY", "DISPLAY")}
    out = subprocess.run(["xvfb-run", "-a", sys.executable, "-I", str(script), ROOT], capture_output=True,
                         text=True, timeout=60, env=env)
    assert out.returncode == 0 and "ok" in out.stdout, out.stdout + out.stderr


# ------------------------------------------------------------------------------------------------ Windows, for real
@pytest.mark.skipif(sys.platform != "win32", reason="Windows RegisterHotKey")
def test_windows_global_shortcut_registers_and_detects_conflict():  # pragma: no cover - Windows CI
    combo = "Ctrl+Alt+Shift+F13"          # unlikely to be owned by anything on a CI machine
    hits = threading.Event()
    hk = H.GlobalHotkey(combo, hits.set)
    st = hk.start()
    assert st.backend == "windows" and st.active, st
    other = H.GlobalHotkey(combo, lambda: None)
    st2 = other.start()
    assert not st2.active and st2.conflict, st2
    other.stop()
    hk.stop()
    assert not hk.status.active
    again = H.GlobalHotkey(combo, lambda: None)
    assert again.start().active       # unregistered on stop: free again
    again.stop()


# ------------------------------------------------------------------------------------------------ the real window
_WINDOW_SCRIPT = textwrap.dedent(r"""
    import ctypes, ctypes.util, json, os, sys, time
    sys.path.insert(0, sys.argv[1])
    from PyQt6.QtCore import QTimer
    from PyQt6.QtWidgets import QApplication
    import app.application as A
    from app.services.presence.privacy import GATE
    out = {}

    def check():
        app = QApplication.instance()
        win = [w for w in app.topLevelWidgets() if w.__class__.__name__ == "MainWindow"][0]
        st = win.presence.shortcut
        out["backend"], out["active"] = st.backend, st.active
        out["status_text"] = win.settings_page.presence.status.text()
        comp = win.companion
        titles = lambda: [n["title"] for n in win.notifications.items]

        # no voice input set up: the shortcut says so instead of failing silently
        comp.mic.setEnabled(False)
        win._presence_talk()
        out["no_voice_told"] = "Voice input is not set up" in titles()

        # a working recorder (stand-in: no microphone in CI): the shortcut opens Talk in the Companion
        class Rec:
            started = 0
            def start_recording(self):
                self.started += 1
                return True
            def stop_recording(self): pass
            def isRunning(self): return False
            def wait(self, *_a): return True
        comp.voice = Rec()
        comp.mic.setEnabled(True)
        win.go("Home")
        win._presence_talk()
        app.processEvents()
        out["talk_opened"] = win.current_section() == "Companion" and comp.listening() and comp.voice.started == 1
        win._presence_talk()
        out["talk_closed"] = not comp.listening()

        # the system-wide shortcut, pressed through XTest, reaches the same path (X11 only)
        if st.active and st.backend == "x11":
            x = ctypes.CDLL(ctypes.util.find_library("X11")); xt = ctypes.CDLL(ctypes.util.find_library("Xtst"))
            x.XOpenDisplay.restype = ctypes.c_void_p
            x.XStringToKeysym.restype = ctypes.c_ulong
            x.XKeysymToKeycode.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
            xt.XTestFakeKeyEvent.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_int, ctypes.c_ulong]
            x.XFlush.argtypes = [ctypes.c_void_p]
            d = x.XOpenDisplay(None)
            codes = [x.XKeysymToKeycode(d, x.XStringToKeysym(s)) for s in (b"Control_L", b"Shift_L", b"space")]
            before = comp.voice.started
            for c in codes: xt.XTestFakeKeyEvent(d, c, 1, 0)
            for c in reversed(codes): xt.XTestFakeKeyEvent(d, c, 0, 0)
            x.XFlush(d)
            end = time.monotonic() + 3
            while time.monotonic() < end and comp.voice.started == before:
                app.processEvents(); time.sleep(0.02)
            out["global_press"] = comp.voice.started == before + 1 and comp.listening()
            comp.set_listening(False)

        # Private mode: every recorder refuses, the shortcut says why, and it is remembered
        if win.private_action is not None:
            win.private_action.setChecked(True)
        else:
            win.presence.set_private(True)
        out["gate_private"] = GATE.private and win.settings.get("presence_private")
        from app.ui.voice_setup import LocalVoiceThread
        real = LocalVoiceThread(win.core.paths()["data"])
        out["recorder_refused"] = real.start_recording() is False and not real.isRunning()
        win._presence_talk()
        out["private_told"] = "Private mode is on" in titles() and not comp.listening()
        out["settings_synced"] = win.settings_page.presence.private.isChecked()
        win.presence.set_private(False)
        out["gate_open"] = not GATE.private

        # a bad shortcut is refused with a sentence; a good one is stored in canonical form
        ps = win.settings_page.presence
        ps.combo.setText("Shift+A"); ps._apply()
        out["bad_refused"] = "typing" in ps.status.text() and win.settings.get("presence_hotkey") == "Ctrl+Shift+Space"
        ps.combo.setText("alt+ctrl+p"); ps._apply()
        out["good_stored"] = win.settings.get("presence_hotkey") == "Ctrl+Alt+P"

        # hands-free: the engine records through a stand-in microphone (none in CI), stops by itself on silence,
        # and the Companion sends a complete request, puts it in the box in review mode, and drops noise
        import threading
        import numpy as np
        from app.services.presence import audio as AU
        class Src:
            opened = 0
            def start(self, on_block, on_error):
                Src.opened += 1
                speech = [(0.3 * np.sin(np.arange(AU.BLOCK) * 0.3)).astype(np.float32)] * 8
                def run():
                    for b in speech + [np.zeros(AU.BLOCK, np.float32)] * 25:
                        on_block(b); time.sleep(0.004)
                threading.Thread(target=run, daemon=True).start()
            def stop(self): pass
        P = win.presence
        P._source_factory = Src
        P.stt_ready = lambda: True
        P._transcriber = lambda pcm: "What is on my calendar today?"
        P.start_voice()
        sent = []
        comp.send = lambda text=None: sent.append(text)          # stand-in for the model call
        phases = []
        P.transition.connect(lambda t: phases.append(t.after))
        def wait(cond, t=6):
            end = time.monotonic() + t
            while time.monotonic() < end and not cond():
                app.processEvents(); time.sleep(0.01)
            return cond()
        win.go("Home")
        win._presence_talk()
        out["hands_free_sent"] = wait(lambda: sent == ["What is on my calendar today?"]) and win.current_section() == "Companion"
        out["listening_shown"] = "capturing" in phases and "transcribing" in phases
        out["mic_closed_after"] = wait(lambda: P.pipeline.phase == "off" and not P.engine.mic_open)
        win.settings.set("presence_submit", "review")
        win._presence_talk()
        out["review_box"] = wait(lambda: comp.input.text() == "What is on my calendar today?") and len(sent) == 1
        win.settings.set("presence_submit", "hands_free")
        comp.input.clear()
        P._transcriber = lambda pcm: "Thank you."
        P.start_voice()
        win._presence_talk()
        wait(lambda: P.pipeline.phase == "transcribing", 3)
        out["noise_dropped"] = wait(lambda: P.pipeline.phase == "off") and len(sent) == 1 and comp.input.text() == ""
        out["voice_status"] = P.voice_status()["text"]
        # barge-in: the speech player feeds the echo canceller's reference; talking over a reply stops it
        svc = win.speech.service
        out["tap_wired"] = getattr(svc.player, "tap", None) == P.reference.push and P.stop_speech == svc.stop
        stopped = []
        P.stop_speech = lambda: stopped.append(1)
        win.settings.set("presence_barge_in", True)
        win.go("Settings")
        P._on_barge_in()                                          # what the engine calls when it fires
        P.pipeline.send("barge_in", "talked over the reply")
        out["barge_in_shown"] = wait(lambda: "Stopped speaking" in comp.state_line.text()) and stopped == [1] \
            and "talked over the reply" in win.statusBar().currentMessage() and win.current_section() == "Companion"
        P.pipeline.send("cancel", "test")

        # Phase F — the spoken track: brief for a voice request, on-device voice only when Speak replies is off,
        # and nothing more of a reply after the person talked over it
        from app.services.presence import spoken as SPK
        said = []
        class TTS:                                                 # stand-in for SpeechBridge
            enabled, local, is_busy = False, True, False
            def speak(self, text, force=False):
                said.append((text, force)); return True
            def stop(self):
                said.append(("<stop>", False))
        real_tts = comp.tts
        comp.tts = TTS()
        comp.spoken = SPK.SpokenReply("voice", True, "", SPK.SessionVoice())
        for sentence in ["Paris will be sunny tomorrow.", "Rain is unlikely.", "Here is the table:", "Row one."]:
            comp._speak_sentence(sentence)
        comp._say(comp.spoken.finish())
        out["spoken_brief"] = [t for t, _ in said] == ["Paris will be sunny tomorrow.", "Rain is unlikely.", SPK.ON_SCREEN] \
            and all(f for _, f in said)
        said.clear()
        comp.tts.local = False
        comp.spoken = SPK.SpokenReply("voice", True)
        comp._speak_sentence("Hello.")
        out["online_not_forced"] = said == []
        comp.tts.local = True
        comp.spoken = SPK.SpokenReply("voice", True)
        comp._speak_sentence("One.")
        win._presence_barged_in()
        comp._speak_sentence("Two.")
        comp._say(comp.spoken.finish())
        out["hush_after_barge_in"] = [t for t, _ in said] == ["One.", "<stop>"]
        comp.tts = real_tts
        comp.spoken = None

        # Phase F — the floating orb: always over every app, sizes, the voice phase, the microphone dot, captions
        ps.orb.setCurrentIndex(ps.orb.findData("always")); app.processEvents()
        out["orb_always"] = bool(win.settings.get("cockpit_orb")) and win.settings.get("presence_orb_mode") == "always" \
            and win.orb.isVisible() and win.orb_btn.isChecked()
        ps.orb_size.setCurrentIndex(ps.orb_size.findData("large")); app.processEvents()
        out["orb_large"] = win.orb.width() == 128
        seen = []
        P.transition.connect(lambda t: seen.append((t.after, win.orb.display, win.orb.mic.get("dot"), win.orb.caption.label)))
        P._transcriber = lambda pcm: "What is on my calendar today?"
        P.stop_speech = svc.stop
        win.settings.set("presence_barge_in", False)
        sent.clear()
        P.start_voice()
        win._presence_talk()
        out["orb_heard_caption"] = wait(lambda: sent == ["What is on my calendar today?"]) \
            and win.orb.caption.label == "YOU" and "calendar" in win.orb.caption.text and win.orb.caption.isVisible()
        out["orb_listening"] = any(a == "capturing" and d == "listening" and dot == "recording" and lab == "LISTENING" for a, d, dot, lab in seen) \
            and any(a == "transcribing" and d == "transcribing" for a, d, _dot, _lab in seen)
        out["orb_mic_closed"] = wait(lambda: P.pipeline.phase == "off" and win.orb.mic.get("dot") == "off")
        comp.spoken_line.emit("Paris will be sunny tomorrow.")
        out["orb_spoken_caption"] = win.orb.caption.label == "PROMETHEUS" and "Paris" in win.orb.caption.text
        win.presence.set_private(True); app.processEvents()
        out["orb_private"] = win.orb.mic.get("dot") == "private" and win.orb.display == "private"
        win.presence.set_private(False); app.processEvents()
        out["spoken_rows"] = ps.aloud.isChecked() and ps.spoken.currentData() == "voice" and ps.call_me.text() == ""
        ps.call_me.setText("  Sam<b> "); ps._set_name()
        out["call_me_clean"] = win.settings.get("presence_call_me") == "Samb"
        ps.orb.setCurrentIndex(ps.orb.findData("off")); app.processEvents()
        out["orb_off"] = not win.orb.isVisible() and not win.settings.get("cockpit_orb") and not win.orb_btn.isChecked()

        # Phase I: desktop awareness and "look at my screen"
        from PyQt6.QtGui import QColor, QImage
        ctx = win.core.p.DESKTOP_CONTEXT_FN
        block = (ctx() or "") if ctx else ""
        out["aware_context"] = "DESKTOP CONTEXT" in block and "Time here" in block and "untrusted" in block and "Last app" not in block
        class SeeingRouter:
            configured = True
            def sees_images(self): return True
            def why_no_vision(self, c=None): return "No model on this route can read images."
        class BlindRouter(SeeingRouter):
            def sees_images(self): return False
        real_router = win.core.p.llm_router
        intercept = lambda t: type(comp).send(comp, t)          # the real Companion.send (comp.send is a stand-in here)
        shots = []
        comp.send = lambda text=None, image=None, shown=False: shots.append((text, image))
        win.core.p.llm_router = BlindRouter()
        comp.input.clear(); intercept("Prometheus, look at my screen")
        out["look_blind_refused"] = win._look is None and comp.input.text() == "Prometheus, look at my screen" and not shots
        win.core.p.llm_router = SeeingRouter()
        img = QImage(2400, 1200, QImage.Format.Format_RGB32); img.fill(QColor("#336699"))
        win._screen_grab = lambda: img
        comp.input.clear(); intercept("what's on my screen?")
        out["look_countdown"] = win._look is not None and not shots
        out["look_sent"] = (wait(lambda: bool(shots), 6) and shots[0][0] == "what's on my screen?" and shots[0][1].width == 1568
                            and shots[0][1].height == 784 and shots[0][1].data_url.startswith("data:image/jpeg;base64,"))
        out["look_window_back"] = win.isVisible() and win._look is None
        intercept("look at my screen")
        comp.stop()
        wait(lambda: False, 2.2)                                   # past the countdown: nothing may be taken
        out["look_cancelled"] = win._look is None and comp.input.text() == "look at my screen" and len(shots) == 1
        comp.input.clear()
        win.presence.set_private(True); app.processEvents()
        intercept("look at my screen")
        out["look_private"] = win._look is None and comp.input.text() == "look at my screen" and len(shots) == 1
        out["aware_private_none"] = ctx() is None
        win.presence.set_private(False); app.processEvents(); comp.input.clear()
        started = []
        comp._start = lambda attach_image=None: started.append(attach_image)   # no model call
        intercept("how do I take a screenshot?")
        out["look_only_when_asked"] = (win._look is None and started == [None] and len(shots) == 1
                                       and comp.messages[-1] == {"role": "user", "content": "how do I take a screenshot?"})
        win.core.p.llm_router = real_router
        out["aware_rows"] = ps.aware_prom.isChecked() and ps.aware_app.currentData() == "off" and ps.screen_look.isChecked()

        # Phase J: risk tiers on the card, approvals in words (typed and spoken), single use, stale, critical, expiry
        import risk as R
        from app.services.presence.audio import Heard
        class GateWorker:
            def __init__(self): self.answers, self.pending_risk = [], None
            def provide_confirmation(self, ok): self.answers.append(ok)
            def isRunning(self): return True
            def request_stop(self): pass
        gw = GateWorker()
        comp.worker = gw
        comp.send = type(comp).send.__get__(comp)                 # the real send again
        def card(tool, args):
            gw.pending_risk = R.classify(tool, args, win.core.paths()["workspace"], dangerous=True)
            comp._confirm(tool, json.dumps(args)); app.processEvents()
            return comp.pending
        p1 = card("write_file", {"path": "zz_new.md", "content": "x"})
        out["card_tier_shown"] = comp.card is not None and comp.card.badge.text() == "MODERATE"
        comp.send("yes"); app.processEvents()
        out["typed_yes_approves"] = gw.answers == [True] and comp.card is None and p1.answered == "approved"
        out["replay_ignored"] = comp.approval_words("yes") == "none" and gw.answers == [True]
        p2 = card("execute_shell", {"command": "git status"})
        comp.send("yes"); app.processEvents()
        out["high_needs_approve"] = gw.answers == [True] and comp.card is not None
        stale = Heard("approve", 0.6, "talk", "", started=p2.shown_at - 2.0)
        win._presence_heard(stale); app.processEvents()
        out["stale_voice_rejected"] = gw.answers == [True] and comp.card is not None
        win._presence_heard(Heard("approve", 0.6, "talk", "", started=p2.shown_at + 0.5)); app.processEvents()
        out["voice_approve"] = gw.answers == [True, True] and comp.card is None
        p3 = card("execute_shell", {"command": "rm -rf build"})
        out["critical_code"] = (comp.card.badge.text() == "CRITICAL" and not comp.card.allow.isEnabled()
                                and comp.approval_words("approve", by_voice=True) == "asked" and gw.answers == [True, True])
        comp.card.code_box.setText(p3.code.lower()); app.processEvents()
        out["critical_code_unlocks"] = comp.card.allow.isEnabled()
        comp.card.allow.click(); app.processEvents()
        out["critical_approved_on_card"] = gw.answers == [True, True, True]
        p4 = card("write_file", {"path": "zz_other.md", "content": "y"})
        comp.send("yes to all"); app.processEvents()
        out["no_blanket"] = comp.card is not None and len(gw.answers) == 3
        comp._expire(p4.id); app.processEvents()
        out["expired_denied"] = gw.answers[-1] is False and comp.card is None and p4.answered == "denied"
        with open(win.core.p.audit_log.path, encoding="utf-8") as f:
            audit = f.read()
        out["audited"] = ("approved by typed reply" in audit and "approved by voice" in audit and "approved by the card" in audit
                          and "no answer within 3 minutes" in audit)
        comp.worker = None

        # Phase K: proactive notices from real events, merged repeats, persistent history, morning brief
        win.notifications.clear()
        job = {"id": "j1", "text": "Stretch break", "next_fire": "2026-12-30T10:00"}
        win.core.drain_due = lambda: [dict(job)]
        win.check_reminders(); win.check_reminders(); app.processEvents()
        rows = [i for i in win.notifications.items if i["title"].startswith("Reminder")]
        out["reminder_announced_once"] = len(rows) == 1 and rows[0]["count"] == 2 and rows[0]["priority"] == "urgent"
        win.core.drain_due = lambda: []
        out["history_on_disk"] = os.path.exists(win.notifications.path) and "Stretch break" in open(win.notifications.path, encoding="utf-8").read()
        import time as _t
        win.settings.set("presence_brief", "07:00"); win.settings.set("presence_brief_last", "")
        win.proactive.local = lambda _x=None: _t.struct_time((2026, 12, 30, 9, 0, 0, 2, 364, 0))
        win._maybe_brief(); app.processEvents()
        out["brief_once"] = (any(i.get("key") == "brief:" + _t.strftime("%Y-%m-%d") for i in win.notifications.items)
                             and win.settings.get("presence_brief_last") == "2026-12-30" and "Morning brief" in comp.view.toPlainText())
        n_before = len(win.notifications.items)
        win._maybe_brief(); app.processEvents()
        out["brief_not_twice"] = len(win.notifications.items) == n_before
        win.proactive.local = _t.localtime
        out["notice_rows"] = (ps.quiet.currentData() == "off" and ps.quiet.count() == 5 and ps.brief.count() == 8
                              and not ps.notice_voice.isChecked())
        # Phase L: a real tool result from the worker's signal becomes an engineering notice; a quieted kind stays in history
        n0 = len(win.notifications.items)
        comp.tool_detail.emit("execute_shell", {"command": "python -m pytest -q"},
                              {"status": "nonzero_exit", "returncode": 1, "stdout": "==== 1 failed, 3 passed in 0.2s ====", "stderr": ""})
        app.processEvents()
        row = win.notifications.items[0] if win.notifications.items else {}
        out["eng_test_failure_noticed"] = len(win.notifications.items) == n0 + 1 and row.get("title") == "Tests failed" and "1 failed" in row.get("body", "")
        comp.tool_detail.emit("execute_shell", {"command": "ls"}, {"status": "success", "returncode": 0, "stdout": "", "stderr": ""})
        app.processEvents()
        out["eng_no_invented_event"] = len(win.notifications.items) == n0 + 1
        ps.notice_kinds["engineering"].setChecked(False)
        out["eng_kind_setting"] = win.settings.get("presence_notice_off") == ["engineering"] and len(ps.notice_kinds) == 4
        comp.tool_detail.emit("execute_shell", {"command": "cargo build"}, {"status": "nonzero_exit", "returncode": 101, "stdout": "", "stderr": ""})
        app.processEvents()
        out["eng_quieted_still_in_history"] = win.notifications.items[0].get("title") == "Build failed"
        ps.notice_kinds["engineering"].setChecked(True)
        print("RESULT" + json.dumps(out), flush=True)
        comp.voice = None
        win.quit()

    def guarded():
        try:
            check()
        except BaseException:
            import traceback
            traceback.print_exc()
            sys.stdout.flush(); sys.stderr.flush()
            os._exit(3)

    _orig = QApplication.exec
    QApplication.exec = lambda self: (QTimer.singleShot(1500, guarded), _orig())[1]
    sys.exit(A.main(["prometheus"]))
""")


def _run_window(tmp_path, xvfb: bool):
    script = tmp_path / "window.py"
    script.write_text(_WINDOW_SCRIPT, encoding="utf-8")
    env = {k: v for k, v in os.environ.items() if k not in ("WAYLAND_DISPLAY", "DISPLAY", "QT_QPA_PLATFORM")}
    env.update(PROMETHEUS_HOME=str(tmp_path / "home"), PROMETHEUS_WORKSPACE=str(tmp_path / "ws"))
    from app.credentials import KNOWN_KEYS

    for k in KNOWN_KEYS:
        env.pop(k, None)
    if xvfb:
        cmd = ["xvfb-run", "-a", "-s", "-screen 0 1440x900x24", sys.executable, str(script), ROOT]
        env["QT_QPA_PLATFORM"] = "xcb"
    else:
        cmd = [sys.executable, str(script), ROOT]
        env["QT_QPA_PLATFORM"] = "offscreen"
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=240, env=env, cwd=str(tmp_path))
    line = next((l for l in r.stdout.splitlines() if l.startswith("RESULT")), None)
    assert line, f"exit {r.returncode}\n{r.stdout[-2000:]}\n{r.stderr[-3000:]}"
    return json.loads(line[6:])


_COMMON = ("no_voice_told", "talk_opened", "talk_closed", "gate_private", "recorder_refused", "private_told",
           "settings_synced", "gate_open", "bad_refused", "good_stored", "hands_free_sent", "listening_shown",
           "mic_closed_after", "review_box", "noise_dropped", "tap_wired", "barge_in_shown",
           "spoken_brief", "online_not_forced", "hush_after_barge_in", "orb_always", "orb_large", "orb_heard_caption",
           "orb_listening", "orb_mic_closed", "orb_spoken_caption", "orb_private", "spoken_rows", "call_me_clean", "orb_off",
           "aware_context", "look_blind_refused", "look_countdown", "look_sent", "look_window_back", "look_cancelled",
           "look_private", "aware_private_none", "look_only_when_asked", "aware_rows",
           "card_tier_shown", "typed_yes_approves", "replay_ignored", "high_needs_approve", "stale_voice_rejected",
           "voice_approve", "critical_code", "critical_code_unlocks", "critical_approved_on_card", "no_blanket",
           "expired_denied", "audited", "reminder_announced_once", "history_on_disk", "brief_once", "brief_not_twice",
           "notice_rows", "eng_test_failure_noticed", "eng_no_invented_event", "eng_kind_setting", "eng_quieted_still_in_history")


def test_window_talk_shortcut_private_mode_and_settings(tmp_path):
    out = _run_window(tmp_path, xvfb=False)
    for k in _COMMON:
        assert out[k], k
    if sys.platform.startswith("linux"):
        assert out["backend"] == "none" and not out["active"]      # offscreen: no display to register with
        assert "Prometheus is in front" in out["status_text"] or "X11" in out["status_text"]


@pytest.mark.skipif(not sys.platform.startswith("linux") or not shutil.which("xvfb-run")
                    or not ctypes.util.find_library("Xtst"), reason="needs Linux, xvfb-run and libXtst")
def test_window_system_wide_shortcut_on_x11(tmp_path):
    out = _run_window(tmp_path, xvfb=True)
    assert out["backend"] == "x11" and out["active"], out
    assert "works from any app" in out["status_text"]
    assert out["global_press"]
    for k in _COMMON:
        assert out[k], k
