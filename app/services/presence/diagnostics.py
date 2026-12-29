"""End-to-end Presence check on recorded audio: the real wake-word spotter, the real voice-activity detector, the
real phase machine and (if installed) real whisper.cpp, fed through the same AudioEngine the app uses.

    python -m app.services.presence.diagnostics --ci-check <presence-data> [<tts-folder> [<stt-folder>]]

The Windows workflow runs it after the speech checks: it downloads the Presence models for real (pinned SHA-256),
synthesises "Prometheus, …" with the local Piper voice, and checks that the wake word is found, the request is
recorded and ended by silence, and (with whisper.cpp) transcribed. It then checks barge-in: a spoken reply played
through a simulated room into the microphone must not stop itself, and a voice talking over it must stop it and
start listening. Synthetic speech and a simulated room: it proves the pipeline, the echo canceller and the
packaging, not accuracy for a person in a real room.
"""

from __future__ import annotations

import sys
import threading
import time
from typing import Callable, Dict, Optional

import numpy as np

from . import models, state as S
from . import audio as A
from .audio import ArraySource, AudioEngine, Heard
from .echo import ReferenceBuffer
from .vad import make_vad
from .wake import WakeDetector

SAMPLE_RATE = 16000


def resample(audio: np.ndarray, sr: int) -> np.ndarray:
    if sr == SAMPLE_RATE:
        return audio.astype(np.float32)
    n = int(round(len(audio) * SAMPLE_RATE / sr))
    return np.interp(np.linspace(0, len(audio) - 1, n), np.arange(len(audio)), audio).astype(np.float32)


def run_recording(data_dir: str, pcm: np.ndarray, transcriber: Callable[[np.ndarray], str], speed: float = 4.0,
                  timeout: float = 60.0) -> Dict[str, object]:
    """Play `pcm` (16 kHz) through a monitoring pipeline; report what happened."""
    pipe = S.VoicePipeline(wake_enabled=True)
    heard: Dict[str, object] = {}
    done = threading.Event()
    phases = []
    pipe.subscribe(lambda t: phases.append(t.after) if t.accepted else None)
    src = ArraySource(pcm, speed=speed)

    def on_heard(h: Heard):
        heard.update(text=h.text, speech_s=round(h.speech_s, 2), origin=h.origin, error=h.error)
        done.set()

    eng = AudioEngine(pipe, lambda: src, lambda: WakeDetector(data_dir), lambda: make_vad(models.vad_path(data_dir)),
                      transcriber, on_heard)
    t0 = time.monotonic()
    eng.start()
    try:                                   # a missed wake word ends when the audio (and its tail) has played
        audio_s = len(src.pcm) / SAMPLE_RATE / speed
        end = t0 + timeout
        while time.monotonic() < end and not done.wait(0.1):
            if src.finished.is_set() and pipe.phase == S.MONITORING and time.monotonic() - t0 > audio_s + 1.0:
                break
    finally:
        eng.stop()
    vad_name = getattr(eng._vad, "name", "") if eng._vad is not None else ""
    return {"heard": heard, "phases": phases, "vad": vad_name, "seconds": round(time.monotonic() - t0, 2),
            "latency": pipe.latency.summary(), "analysis_ms": eng.timing.summary().get("analysis_block_ms", {}),
            "dropped_blocks": eng.dropped, "ok": bool(heard) and S.WAKE in phases and S.TRANSCRIBING in phases}


def simulated_room(seed: int = 0, delay_ms: float = 30.0) -> np.ndarray:
    """A small room's impulse response at 16 kHz: a direct path after `delay_ms`, then a decaying reverberant tail."""
    rng = np.random.default_rng(seed)
    n, d = 4000, int(delay_ms * SAMPLE_RATE / 1000)
    t = np.arange(n) / SAMPLE_RATE
    tail = rng.standard_normal(n) * np.exp(-6.9 * np.maximum(t - d / SAMPLE_RATE, 0) / 0.35)
    tail[:d + 8] = 0
    tail *= np.sqrt(1.0 / (10 ** 0.3 * np.sum(tail ** 2)))      # direct-to-reverberant ratio 3 dB
    tail[d] += 1.0
    return (0.7 * tail).astype(np.float32)


def run_barge_in(replies, sr: int, interruption: Optional[np.ndarray] = None, at_s: float = 2.0,
                 near_db: float = 0.0, seed: int = 0, vad_path: str = "") -> Dict[str, object]:
    """Play `replies` (Piper's own rate `sr`) one after another as Prometheus speaking: the reference is handed over
    in 512-sample chunks at `sr`, as the speech player's tap does; the microphone hears them through a simulated room
    and a slightly compressing loudspeaker. During the last reply, `interruption` (16 kHz) starts `at_s` seconds in,
    `near_db` relative to the echo's level. Drives the engine's analysis step on an audio clock (deterministic)."""
    room = simulated_room(seed)
    clock = [0.0]
    ref = ReferenceBuffer()
    stops = []
    pipe = S.VoicePipeline(wake_enabled=False)
    eng = AudioEngine(pipe, lambda: None, None, lambda: make_vad(vad_path), lambda p: "", lambda h: None,
                      clock=lambda: clock[0], reference=ref, on_barge_in=lambda: stops.append(clock[0]),
                      barge_in_enabled=lambda: True)
    rng = np.random.default_rng(seed)
    onset = None
    cost = []
    t_reply = 0.0
    for k, reply in enumerate(replies):
        last = k == len(replies) - 1
        t_reply = 100.0 * (k + 1)
        x16 = resample(reply, sr)
        mic = np.convolve(np.tanh(1.6 * x16) / 1.6, room)[:len(x16)].astype(np.float32)
        mic += rng.standard_normal(len(mic)).astype(np.float32) * 0.001
        if last and interruption is not None:
            loud = lambda v: v[np.abs(v) > 0.05 * np.abs(v).max()]
            y = interruption * np.sqrt(np.mean(loud(mic) ** 2) / np.mean(loud(interruption) ** 2)) * 10 ** (near_db / 20)
            i0 = int(at_s * SAMPLE_RATE)
            seg = y[:max(0, len(mic) - i0)]
            mic[i0:i0 + len(seg)] += seg
            onset = at_s + int(np.argmax(np.abs(y) > 0.05 * np.abs(y).max())) / SAMPLE_RATE
        handed = 0                                          # player chunks handed over so far
        for i in range(0, len(mic) - A.BLOCK + 1, A.BLOCK):
            t = t_reply + i / SAMPLE_RATE
            while handed < len(reply) and t_reply + handed / sr < t + 2 * A.BLOCK / SAMPLE_RATE:   # player runs ahead
                ref.push(reply[handed:handed + 512], sr, t_reply + handed / sr)
                handed += 512
            clock[0] = t + A.BLOCK / SAMPLE_RATE
            c0 = time.perf_counter()
            eng._process(mic[i:i + A.BLOCK].copy(), t)
            cost.append((time.perf_counter() - c0) * 1000.0)
            if stops:
                break
        if not last:
            clock[0] = t_reply + 50.0
            eng._process(np.zeros(A.BLOCK, np.float32), clock[0])     # silence between replies
        if stops:
            break
    stopped = (stops[0] - t_reply) if stops else None
    return {"stopped_at_s": None if stopped is None else round(stopped, 3), "onset_s": None if onset is None else round(onset, 3),
            "latency_ms": None if stopped is None or onset is None else round((stopped - onset) * 1000.0),
            "false_stop": stopped is not None and (onset is None or stopped < onset),
            "capturing": pipe.phase == S.CAPTURING, "erle_db": round(10 * float(np.log10(max(eng.aec.erle, 1e-9))), 1),
            "block_ms": {"median": round(float(np.median(cost)), 3), "p95": round(float(np.percentile(cost, 95)), 3)} if cost else {}}


def _ci_check(data_dir: str, tts_dir: Optional[str], stt_dir: Optional[str], attempts: int = 6) -> int:
    st = models.setup(data_dir)
    print("setup:", st, "verified:", models.verify(data_dir))
    if not st["ready"]:
        return 1
    if not tts_dir:
        return 0
    from app.services import local_stt, speech

    eng = speech.LocalEngine(tts_dir)
    have_stt = bool(stt_dir and local_stt.find_engine(stt_dir) and local_stt.installed_model(stt_dir))
    transcriber = (lambda x: local_stt.transcribe(stt_dir, x)) if have_stt else (lambda x: f"<{len(x) / SAMPLE_RATE:.1f} s recorded>")
    b, sr = eng.synth("What is the weather like in Paris tomorrow?", speech.DEFAULT_LOCAL_VOICE, 1.0)
    passed, understood = 0, 0
    for i in range(attempts):        # Piper speech differs on every synthesis; count how many renditions get through
        a, _ = eng.synth("Prometheus.", speech.DEFAULT_LOCAL_VOICE, 1.0)
        gap = np.zeros(int(0.35 * sr), dtype=np.float32)
        pcm = resample(np.concatenate([np.zeros(sr, np.float32), a, gap, b]), sr)
        rep = run_recording(data_dir, pcm, transcriber)
        text = str(rep["heard"].get("text", ""))
        ok = rep["ok"] and not rep["heard"].get("error")
        passed += ok
        understood += ok and (not have_stt or any(w in text.lower() for w in ("weather", "paris")))
        print(f"attempt {i + 1}: ok={ok} text={text!r} vad={rep['vad']} latency={rep['latency']} "
              f"analysis_ms={rep['analysis_ms']} dropped={rep['dropped_blocks']}", flush=True)
    print(f"end to end: {passed}/{attempts} renditions woke and were recorded; {understood} understood "
          f"({'whisper.cpp' if have_stt else 'no speech recognition installed'})")
    barge_ok = _ci_barge_in(eng, speech, models.vad_path(data_dir))
    return 0 if understood >= 1 and barge_ok else 1


def _ci_barge_in(eng, speech, vad_path: str) -> bool:
    voice = speech.DEFAULT_LOCAL_VOICE
    first, sr = eng.synth("Good morning. I have looked through your notes from yesterday, and there are three things "
                          "worth your attention before the meeting this afternoon.", voice, 1.0)
    reply, _ = eng.synth("The first is the budget. It was approved, but the figures for the second quarter have "
                         "changed, and the launch date has moved to the end of March.", voice, 1.0)
    stop, sr2 = eng.synth("Wait, stop. What about Friday?", voice, 1.1)
    alone = run_barge_in([first, reply], sr, vad_path=vad_path)
    talked = run_barge_in([first, reply], sr, interruption=resample(stop, sr2), at_s=2.0, vad_path=vad_path)
    print("barge-in, reply alone:", alone, flush=True)
    print("barge-in, talked over:", talked, flush=True)
    ok = alone["stopped_at_s"] is None and talked["capturing"] and not talked["false_stop"] \
        and talked["latency_ms"] is not None and talked["latency_ms"] < 1000
    print(f"barge-in: {'ok' if ok else 'FAILED'} (latency {talked['latency_ms']} ms from the voice's onset, "
          f"echo reduced {alone['erle_db']} dB)", flush=True)
    return ok


if __name__ == "__main__":
    if len(sys.argv) >= 3 and sys.argv[1] == "--ci-check":
        sys.exit(_ci_check(sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else None, sys.argv[4] if len(sys.argv) > 4 else None))
    print(__doc__)
