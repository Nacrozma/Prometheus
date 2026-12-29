"""End-to-end Presence check on recorded audio: the real wake-word spotter, the real voice-activity detector, the
real phase machine and (if installed) real whisper.cpp, fed through the same AudioEngine the app uses.

    python -m app.services.presence.diagnostics --ci-check <presence-data> [<tts-folder> [<stt-folder>]]

The Windows workflow runs it after the speech checks: it downloads the Presence models for real (pinned SHA-256),
synthesises "Prometheus, …" with the local Piper voice, and checks that the wake word is found, the request is
recorded and ended by silence, and (with whisper.cpp) transcribed. Synthetic speech: it proves the pipeline and
the packaging, not accuracy for a person in a room.
"""

from __future__ import annotations

import sys
import threading
import time
from typing import Callable, Dict, Optional

import numpy as np

from . import models, state as S
from .audio import ArraySource, AudioEngine, Heard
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
    return 0 if understood >= 1 else 1


if __name__ == "__main__":
    if len(sys.argv) >= 3 and sys.argv[1] == "--ci-check":
        sys.exit(_ci_check(sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else None, sys.argv[4] if len(sys.argv) > 4 else None))
    print(__doc__)
