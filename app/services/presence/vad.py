"""Voice-activity detection and the end-of-request endpointer.

* `SileroVad`: the Silero model through sherpa-onnx, one decision per 32 ms window.
* `EnergyVad`: a fallback when the model or runtime is missing: speech is a window well above an adaptive noise
  floor. Less reliable in noise; the settings say which one is in use.
* `Endpointer`: turns per-window decisions into "the request has ended" (enough silence after enough speech),
  "nobody spoke" (time-out before any speech) or "too long" (hard cap). Pure, clocked by audio time, so it is
  tested exactly without real time.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, List, Optional

import numpy as np

SAMPLE_RATE = 16000
WINDOW = 512                       # samples per decision (32 ms), Silero's window at 16 kHz


class EnergyVad:
    name = "energy"

    def __init__(self, ratio: float = 3.0, floor: float = 0.004, adapt: float = 0.05):
        self.ratio, self.noise, self.adapt = ratio, floor, adapt
        self.min_floor = floor

    def is_speech(self, window: np.ndarray) -> bool:
        rms = float(np.sqrt(np.mean(np.square(window.astype(np.float64))))) if len(window) else 0.0
        speech = rms > self.noise * self.ratio
        if not speech:              # follow the background level only while it is quiet
            self.noise = max(self.min_floor, (1 - self.adapt) * self.noise + self.adapt * rms)
        return speech

    def reset(self) -> None:
        self.noise = self.min_floor


class SileroVad:
    name = "silero"

    def __init__(self, model_path: str, threshold: float = 0.5, factory: Optional[Callable[[str, float], Any]] = None):
        self._model = (factory or _silero_model)(model_path, threshold)

    def is_speech(self, window: np.ndarray) -> bool:
        return bool(self._model.is_speech(window))

    def reset(self) -> None:
        self._model.reset()


def _silero_model(path: str, threshold: float) -> Any:
    import sherpa_onnx

    c = sherpa_onnx.VadModelConfig()
    c.silero_vad.model = path
    c.silero_vad.threshold = threshold
    c.silero_vad.min_silence_duration = 0.1
    c.silero_vad.min_speech_duration = 0.1
    c.silero_vad.window_size = WINDOW
    c.sample_rate = SAMPLE_RATE
    c.num_threads = 1
    return sherpa_onnx.VadModel.create(c)


def make_vad(model_path: str) -> Any:
    """Silero when it loads, otherwise the energy fallback."""
    try:
        return SileroVad(model_path)
    except Exception:
        return EnergyVad()


class Windower:
    """Re-chunks arbitrary blocks into exact WINDOW-sample windows."""

    def __init__(self) -> None:
        self._rest = np.zeros(0, dtype=np.float32)

    def push(self, block: np.ndarray) -> List[np.ndarray]:
        buf = np.concatenate([self._rest, block.astype(np.float32, copy=False)])
        n = len(buf) // WINDOW
        self._rest = buf[n * WINDOW:]
        return [buf[i * WINDOW:(i + 1) * WINDOW] for i in range(n)]

    def reset(self) -> None:
        self._rest = np.zeros(0, dtype=np.float32)


@dataclass
class EndpointConfig:
    silence_s: float = 0.8          # quiet after speech that ends the request
    min_speech_s: float = 0.25      # speech needed before a pause can end it
    no_speech_s: float = 6.0        # nobody spoke: give up
    max_s: float = 30.0             # hard cap on one request


class Endpointer:
    """Feed one VAD decision per window; `result` becomes "ended", "no_speech" or "too_long"."""

    def __init__(self, cfg: Optional[EndpointConfig] = None):
        self.cfg = cfg or EndpointConfig()
        self.reset()

    def reset(self) -> None:
        self.t = 0.0
        self.speech_s = 0.0
        self.silence_run = 0.0
        self.started_at: Optional[float] = None
        self.ended_at: Optional[float] = None
        self.result: Optional[str] = None

    def feed(self, speech: bool, dur: float = WINDOW / SAMPLE_RATE) -> Optional[str]:
        if self.result:
            return self.result
        self.t += dur
        if speech:
            if self.started_at is None:
                self.started_at = self.t - dur
            self.speech_s += dur
            self.silence_run = 0.0
        else:
            self.silence_run += dur
        if self.started_at is not None and self.speech_s >= self.cfg.min_speech_s and self.silence_run >= self.cfg.silence_s:
            self.result, self.ended_at = "ended", self.t - self.silence_run
        elif self.started_at is None and self.t >= self.cfg.no_speech_s:
            self.result = "no_speech"
        elif self.t >= self.cfg.max_s:
            self.result, self.ended_at = "too_long", self.t
        return self.result
