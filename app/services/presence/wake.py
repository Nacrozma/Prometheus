"""The local wake word "Prometheus": a sherpa-onnx keyword spotter fed 16 kHz mono audio.

Audio given to the detector is decoded in memory and dropped; nothing is stored or sent. A detection inside the
cool-down after the previous one is ignored (and counted), so one utterance never triggers twice.

Sensitivity presets were chosen from the Phase A synthetic evaluation (docs/PRESENCE_VALIDATION_REPORT.md):
balanced detected 51/54 synthetic utterances with 0/90 false triggers on decoys. Real voices and rooms differ;
the diagnostics count detections and ignored triggers so the setting can be judged in use.
"""

from __future__ import annotations

import os
import threading
import time
from dataclasses import dataclass
from typing import Any, Callable, Dict, Optional, Tuple

from state_io import atomic_write_text

from . import models
from .state import LatencyLog

SAMPLE_RATE = 16000
#: BPE tokens of the keyword (sentencepiece, the model's own bpe.model) and the name reported on detection
KEYWORDS = ("▁PRO ME TH E US @PROMETHEUS",)
#: preset -> (keywords_threshold, keywords_score). Lower threshold / higher score = easier to trigger.
SENSITIVITY: Dict[str, Tuple[float, float]] = {"low": (0.30, 1.0), "balanced": (0.20, 1.5), "high": (0.12, 2.0)}
DEFAULT_SENSITIVITY = "balanced"
DEFAULT_COOLDOWN_S = 2.0


@dataclass(frozen=True)
class Detection:
    keyword: str
    at: float                  # monotonic seconds
    ignored: bool = False      # inside the cool-down


def spotter_factory(data_dir: str, sensitivity: str) -> Any:
    """Build the real sherpa-onnx KeywordSpotter (raises if the runtime or the model is missing)."""
    import sherpa_onnx

    d = models.kws_dir(data_dir)
    os.makedirs(models.folder(data_dir), exist_ok=True)
    kw = os.path.join(models.folder(data_dir), "keywords.txt")
    atomic_write_text(kw, "\n".join(KEYWORDS) + "\n")
    threshold, score = SENSITIVITY.get(sensitivity, SENSITIVITY[DEFAULT_SENSITIVITY])
    return sherpa_onnx.KeywordSpotter(
        tokens=os.path.join(d, "tokens.txt"), encoder=os.path.join(d, "encoder.int8.onnx"),
        decoder=os.path.join(d, "decoder.int8.onnx"), joiner=os.path.join(d, "joiner.int8.onnx"),
        num_threads=1, keywords_file=kw, keywords_score=score, keywords_threshold=threshold, max_active_paths=4)


class WakeDetector:
    """Feed it chunks with `accept`; it returns a Detection when the wake word ends. Not thread-safe: one
    analysis thread owns it (app/services/presence/audio.py)."""

    def __init__(self, data_dir: str, sensitivity: str = DEFAULT_SENSITIVITY, cooldown_s: float = DEFAULT_COOLDOWN_S,
                 clock: Callable[[], float] = time.monotonic, factory: Callable[[str, str], Any] = spotter_factory):
        if sensitivity not in SENSITIVITY:
            raise ValueError(f"unknown sensitivity {sensitivity!r}")
        self.sensitivity = sensitivity
        self.cooldown_s = float(cooldown_s)
        self._clock = clock
        self._spotter = factory(data_dir, sensitivity)
        self._stream = self._spotter.create_stream()
        self._last = -1e9
        self.detections = 0
        self.ignored = 0
        self.timing = LatencyLog()
        self._lock = threading.Lock()   # guards the counters read by the GUI

    def accept(self, chunk) -> Optional[Detection]:
        t0 = time.perf_counter()
        self._stream.accept_waveform(SAMPLE_RATE, chunk)
        found = ""
        while self._spotter.is_ready(self._stream):
            self._spotter.decode_stream(self._stream)
            r = self._spotter.get_result(self._stream)
            if r:
                found = r
                self._spotter.reset_stream(self._stream)
        self.timing.record("wake_chunk_ms", (time.perf_counter() - t0) * 1000.0)
        if not found:
            return None
        now = self._clock()
        with self._lock:
            if now - self._last < self.cooldown_s:
                self.ignored += 1
                return Detection(found, now, ignored=True)
            self._last = now
            self.detections += 1
        return Detection(found, now)

    def reset(self) -> None:
        """Forget partial audio (after capture, so the request's own words cannot re-trigger)."""
        self._stream = self._spotter.create_stream()

    def counts(self) -> Dict[str, int]:
        with self._lock:
            return {"detections": self.detections, "ignored": self.ignored}
