"""Barge-in: hearing the person over Prometheus's own voice.

* `ReferenceBuffer`: what the speaker is playing, resampled to 16 kHz and stamped with the time it was handed to
  the device, so a microphone block can be paired with the playback it contains.
* `EchoCanceller`: a partitioned-block frequency-domain adaptive filter (overlap-save, normalised LMS per bin)
  that learns the speaker-to-microphone path and subtracts the predicted echo. It keeps what it learned between
  replies (same room, same devices), and slows its learning when the residual is much louder than the predicted
  echo (someone is talking over it), so it does not learn the person's voice as echo.
* `BargeInDetector`: fires when the echo-cancelled residual stays well above its own floor for long enough and
  sounds like speech. Pure and clocked by audio, so it is measured exactly on recorded or synthetic audio.

Everything runs on the analysis thread; nothing is stored or sent.
"""

from __future__ import annotations

import collections
import threading
from dataclasses import dataclass
from typing import Callable, Optional, Tuple

import numpy as np

SAMPLE_RATE = 16000
VOICE_BAND_HZ = (150.0, 1200.0)


def to_16k(audio: np.ndarray, sr: int) -> np.ndarray:
    audio = np.asarray(audio, dtype=np.float32)
    if sr == SAMPLE_RATE or len(audio) == 0:
        return audio
    n = int(round(len(audio) * SAMPLE_RATE / sr))
    return np.interp(np.linspace(0, len(audio) - 1, n), np.arange(len(audio)), audio).astype(np.float32)


class _StreamResampler:
    """Linear resampling to 16 kHz across consecutive chunks (resampling each chunk alone drifts and leaves
    seams, which an echo canceller cannot follow)."""

    def __init__(self):
        self.reset(SAMPLE_RATE)

    def reset(self, sr: int) -> None:
        self.sr = int(sr)
        self.step = self.sr / SAMPLE_RATE        # input samples per output sample
        self.next = 0.0                          # input position of the next output sample (stream index)
        self.seen = 0                            # input samples consumed before the current chunk
        self.prev: Optional[float] = None        # the sample at index seen - 1

    def feed(self, chunk: np.ndarray) -> Tuple[np.ndarray, float]:
        """Return (16 kHz samples, seconds from the chunk's start to the first of them)."""
        if self.sr == SAMPLE_RATE:
            return chunk.astype(np.float32, copy=False), 0.0
        n = len(chunk)
        ext = np.concatenate([[chunk[0] if self.prev is None else self.prev], chunk]).astype(np.float64)
        last = self.seen + n - 1                 # highest input index available now
        if self.next > last:
            pos = np.zeros(0)
        else:
            count = int(np.floor((last - self.next) / self.step)) + 1
            pos = self.next + self.step * np.arange(count)
        out = np.interp(pos - (self.seen - 1), np.arange(n + 1), ext).astype(np.float32) if len(pos) else np.zeros(0, np.float32)
        lead = (float(pos[0]) - self.seen) / self.sr if len(pos) else 0.0
        if len(pos):
            self.next = float(pos[-1]) + self.step
        self.seen += n
        self.prev = float(chunk[-1])
        return out, lead


class ReferenceBuffer:
    """Playback samples on a 16 kHz timeline anchored to monotonic time. Thread-safe: the player writes, the
    analysis thread reads."""

    def __init__(self, seconds: float = 4.0):
        self._lock = threading.Lock()
        self._cap = int(seconds * SAMPLE_RATE)
        self._buf = np.zeros(self._cap, dtype=np.float32)
        self._end_t: Optional[float] = None      # time of the sample just after the newest one
        self._filled = 0
        self.latency_s = 0.0                     # extra device output latency, added to the hand-over time
        self.on_push: Optional[Callable[[], None]] = None
        self._rs = _StreamResampler()

    def push(self, samples: np.ndarray, sr: int, t: float) -> None:
        """`samples` were handed to the output device at monotonic time `t`."""
        samples = np.asarray(samples, dtype=np.float32).reshape(-1)
        if not len(samples):
            return
        with self._lock:
            start = t + self.latency_s
            continues = self._end_t is not None and abs(start - self._end_t) <= 0.002 + len(samples) / max(sr, 1) * 0.02
            if not continues or sr != self._rs.sr:
                self._rs.reset(sr)               # a new segment: the resampler starts afresh
            x, lead = self._rs.feed(samples)     # one stream across chunks: no seams, no drift
            n0 = len(x)
            if not n0:
                return
            if continues:
                new_end = self._end_t + n0 / SAMPLE_RATE
            else:
                start += lead
                gap = 0 if self._end_t is None else int(round((start - self._end_t) * SAMPLE_RATE))
                if self._end_t is None or gap >= self._cap or gap < 0:   # long silence, or time went back
                    self._buf[:] = 0
                    self._filled = 0
                elif gap > 0:
                    x = np.concatenate([np.zeros(gap, np.float32), x])
                new_end = start + n0 / SAMPLE_RATE
            x = x[-self._cap:]
            self._buf = np.roll(self._buf, -len(x))
            self._buf[-len(x):] = x
            self._filled = min(self._cap, self._filled + len(x))
            self._end_t = new_end
        hook = self.on_push
        if hook is not None:
            hook()

    def read(self, t: float, n: int) -> np.ndarray:
        """The `n` reference samples that were sounding from time `t` (zeros where nothing was playing)."""
        out = np.zeros(n, dtype=np.float32)
        with self._lock:
            if self._end_t is None:
                return out
            start_idx = self._cap - int(round((self._end_t - t) * SAMPLE_RATE))
            lo, hi = max(start_idx, self._cap - self._filled), min(start_idx + n, self._cap)
            if hi > lo:
                out[lo - start_idx:hi - start_idx] = self._buf[lo:hi]
        return out

    def active(self, t: float, window_s: float = 0.6) -> bool:
        """Whether anything has played within `window_s` before `t` (the echo tail is still in the room)."""
        with self._lock:
            return self._end_t is not None and t - self._end_t < window_s

    def clear(self) -> None:
        with self._lock:
            self._buf[:] = 0
            self._end_t = None
            self._filled = 0


class EchoCanceller:
    """Partitioned-block FDAF. `block` samples per call (256 = 16 ms); `taps` long echo path (4096 = 256 ms)."""

    def __init__(self, block: int = 256, taps: int = 4096, mu: float = 0.9, beta: float = 0.9, double_talk_ratio: float = 4.0,
                 norm_partitions: bool = True):
        self.N = block
        self.P = max(1, taps // block)
        self.mu, self.beta, self.dt_ratio = mu, beta, double_talk_ratio
        self.W = np.zeros((self.P, block + 1), dtype=np.complex128)
        self.X = np.zeros((self.P, block + 1), dtype=np.complex128)
        self.xbuf = np.zeros(2 * block)
        self.pow = np.full(block + 1, 1e-3)
        self.adapted = 0                         # blocks learned with real playback (convergence)
        self.norm = float(self.P) if norm_partitions else 1.0
        self.erle = 1.0                          # smoothed microphone / residual energy ratio (linear)
        # the voice band, where a person's voiced speech is strong and the canceller converges best (fricatives
        # and other high-frequency sounds are learned slowly, and their leftover echo must not look like a person)
        f = np.fft.rfftfreq(block, 1.0 / SAMPLE_RATE)
        self._band = (f >= VOICE_BAND_HZ[0]) & (f <= VOICE_BAND_HZ[1])
        self._win = np.hanning(block)
        self._wnorm = 2.0 / float(np.sum(self._win ** 2))
        self.band = (0.0, 0.0)                   # last block, in the voice band: (echo estimate, residual) energy
        self.erle_band = 1.0                     # smoothed echo reduction in the voice band (linear)

    def flush(self) -> None:
        """A new reply after silence: forget the recent playback (else the end of the last reply would be
        cancelled as a ghost echo from the next one's first words), keep the learned room."""
        self.X[:] = 0
        self.xbuf[:] = 0

    def process(self, x: np.ndarray, d: np.ndarray) -> Tuple[np.ndarray, float, float]:
        """x: reference block, d: microphone block (both `block` samples). Returns (residual, echo estimate
        energy, residual energy)."""
        N = self.N
        self.xbuf = np.concatenate([self.xbuf[N:], x.astype(np.float64)])
        Xk = np.fft.rfft(self.xbuf)
        self.X = np.roll(self.X, 1, axis=0)
        self.X[0] = Xk
        y = np.fft.irfft((self.W * self.X).sum(axis=0))[N:]
        e = d.astype(np.float64) - y
        ey, ee = float(np.mean(y * y)), float(np.mean(e * e))
        eyb, eeb, edb = (self._band_energy(v) for v in (y, e, d.astype(np.float64)))
        self.band = (eyb, eeb)
        xp = np.abs(Xk) ** 2
        if float(np.mean(x.astype(np.float64) ** 2)) > 1e-7:        # learn only while something plays
            self.pow = self.beta * self.pow + (1 - self.beta) * xp
            ed = float(np.mean(d.astype(np.float64) ** 2))
            # someone talking over the echo: only judged once the filter has converged (else the residual is
            # always larger than the still-small echo estimate and learning would stall)
            talking = self.erle > 4.0 and ee > self.dt_ratio * max(ey, 1e-9)
            if not talking and ed > 1e-8:
                self.erle = 0.95 * self.erle + 0.05 * min(1000.0, ed / max(ee, 1e-12))
                if edb > 1e-9:
                    self.erle_band = 0.95 * self.erle_band + 0.05 * min(1000.0, edb / max(eeb, 1e-12))
            mu = self.mu * (0.05 if talking else 1.0)
            E = np.fft.rfft(np.concatenate([np.zeros(N), e]))
            G = mu * E / (self.norm * self.pow + 1e-6)
            grad = np.fft.irfft(np.conj(self.X) * G, axis=1)
            grad[:, N:] = 0                                          # gradient constraint (linear convolution)
            self.W += np.fft.rfft(grad, axis=1)
            self.adapted += 1
        return e.astype(np.float32), ey, ee

    def _band_energy(self, v: np.ndarray) -> float:
        """Mean-square energy of `v` within the voice band (comparable to np.mean(v ** 2))."""
        F = np.fft.rfft(v * self._win)
        return float(np.sum(np.abs(F[self._band]) ** 2) * self._wnorm / len(v))

    def reset(self) -> None:
        self.W[:] = 0
        self.X[:] = 0
        self.xbuf[:] = 0
        self.adapted = 0
        self.erle = 1.0
        self.erle_band = 1.0


@dataclass
class BargeInConfig:
    margin_db: float = 8.0        # residual above what the remaining echo plus noise should be
    min_abs: float = 2e-5         # ignore anything quieter than this (mean square; about -47 dBFS)
    sustain_s: float = 0.08       # how much of the recent window must be loud ...
    window_s: float = 0.25        # ... within this window (speech has gaps between syllables)
    max_erle_db: float = 7.0      # never assume the canceller removes more than this (distortion, unlearned sounds)


class BargeInDetector:
    """Per-block decisions on the residual. `feed` returns True once, at the block that confirms barge-in.

    Expected residual = echo estimate / measured echo reduction (what the canceller leaves of Prometheus's voice,
    capped so loudspeaker distortion does not look like a person) + the larger of the room's noise (tracked while
    nothing plays) and the residual's own recent floor (tracked while playing).
    A person talking stands out above that by `margin_db` for `sustain_s` of the last `window_s`; an optional
    voice-activity check confirms it sounds like speech."""

    def __init__(self, cfg: Optional[BargeInConfig] = None, vad: Optional[Callable[[np.ndarray], bool]] = None):
        self.cfg = cfg or BargeInConfig()
        self.vad = vad
        self.reset()

    def reset(self) -> None:
        self.noise = 1e-7
        self.floor: Optional[float] = None       # the residual's own floor while playing (misadjustment, distortion)
        self.recent: "collections.deque[Tuple[float, bool]]" = collections.deque()
        self.t = 0.0
        self.fired_at: Optional[float] = None

    def feed(self, residual: np.ndarray, echo_energy: float, erle: float = 1.0) -> bool:
        er = float(np.mean(residual.astype(np.float64) ** 2)) if len(residual) else 0.0
        return self.feed_energy(er, echo_energy, erle, len(residual) / SAMPLE_RATE, residual)

    def feed_energy(self, er: float, echo_energy: float, erle: float, dur: float,
                    residual: Optional[np.ndarray] = None) -> bool:
        """The same decision from energies (the engine passes the voice band's)."""
        cfg = self.cfg
        self.t += dur
        reduction = min(max(erle, 1.0), 10 ** (cfg.max_erle_db / 10))
        expected = echo_energy / reduction + max(self.noise, self.floor or 0.0)
        loud = er > cfg.min_abs and er > expected * 10 ** (cfg.margin_db / 10)
        speech = loud and (self.vad is None or residual is None or self.vad(residual))
        if not speech:
            if echo_energy < 1e-7:                # nothing playing: this is the room's own noise
                self.noise = 0.9 * self.noise + 0.1 * max(er, 1e-9) if er < 4 * self.noise else self.noise * 1.05
            # minimum statistics: follows the residual down at once, up by 2 % a block (about 4 dB a second), so a
            # fading reply's leftover does not look like a person, and a person (much faster) still stands out
            self.floor = max(er, 1e-10) if self.floor is None else max(1e-10, min(self.floor * 1.02, er))
        self.recent.append((dur, speech))
        span = sum(d for d, _ in self.recent)
        while self.recent and span - self.recent[0][0] >= cfg.window_s:
            span -= self.recent.popleft()[0]
        loud_s = sum(d for d, sp in self.recent if sp)
        if self.fired_at is None and speech and loud_s >= cfg.sustain_s:
            self.fired_at = self.t
            return True
        return False
