"""The Presence audio engine: the one owner of the microphone stream.

One capture stream (16 kHz mono, 100 ms blocks) feeds a bounded queue; one analysis thread reads it and, by the
voice pipeline's phase, runs the wake-word spotter (monitoring) or records the request with voice-activity
endpointing (wake / capturing). The recording is transcribed on a separate worker thread so the analysis thread
never blocks. Text is handed to `on_text`; the device is opened and closed only by the analysis thread, from the
phase: open while monitoring, waking or capturing; closed otherwise (and always in Private mode).

Failures (no device, PortAudio missing, a model that will not load) move the pipeline to its error phase with a
sentence; Prometheus stays usable and the next action tries again once.
"""

from __future__ import annotations

import collections
import queue
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Deque, List, Optional

import numpy as np

from . import state as S
from .privacy import GATE
from .vad import WINDOW, EndpointConfig, Endpointer, Windower

SAMPLE_RATE = 16000
BLOCK = 1600                    # 100 ms
QUEUE_BLOCKS = 50               # 5 s of audio; older blocks are dropped (and counted) if analysis falls behind
PREROLL_S = 0.3                 # kept before a shortcut press, so the first syllable is not lost


class SourceError(RuntimeError):
    pass


class SoundDeviceSource:
    """The real microphone through sounddevice (PortAudio)."""

    def __init__(self, device: Optional[Any] = None):
        self.device = device
        self._stream = None

    def start(self, on_block: Callable[[np.ndarray], None], on_error: Callable[[str], None]) -> None:
        try:
            import sounddevice as sd
        except Exception as e:      # OSError when the PortAudio library is missing
            raise SourceError(f"No audio input is available ({type(e).__name__}: {e}).") from None

        def cb(indata, frames, time_info, status):   # PortAudio's thread: copy and hand over, nothing else
            if status and status.input_overflow:
                pass                                    # counted as a drop by the queue side if it matters
            on_block(indata[:, 0].copy())

        try:
            self._stream = sd.InputStream(samplerate=SAMPLE_RATE, channels=1, dtype="float32", blocksize=BLOCK,
                                          device=self.device, callback=cb,
                                          finished_callback=lambda: None)
            self._stream.start()
        except Exception as e:
            self._stream = None
            raise SourceError(f"The microphone could not be opened ({e}).") from None

    def stop(self) -> None:
        s, self._stream = self._stream, None
        if s is not None:
            try:
                s.stop()
                s.close()
            except Exception:
                pass

    @property
    def active(self) -> bool:
        return self._stream is not None and bool(getattr(self._stream, "active", False))


@dataclass
class Capture:
    """One request being recorded."""
    origin: str                                    # "wake", "talk" or "barge_in"
    blocks: List[np.ndarray] = field(default_factory=list)
    endpointer: Endpointer = field(default_factory=Endpointer)
    windower: Windower = field(default_factory=Windower)
    announced: bool = False                        # capture_started is sent with the first recorded block

    def pcm(self) -> np.ndarray:
        return np.concatenate(self.blocks) if self.blocks else np.zeros(0, dtype=np.float32)

    @property
    def speech_s(self) -> float:
        return self.endpointer.speech_s


@dataclass(frozen=True)
class Heard:
    text: str
    speech_s: float
    origin: str
    error: str = ""


class AudioEngine:
    def __init__(self, pipeline: S.VoicePipeline, source_factory: Callable[[], Any],
                 wake_factory: Optional[Callable[[], Any]], vad_factory: Callable[[], Any],
                 transcriber: Callable[[np.ndarray], str], on_heard: Callable[[Heard], None],
                 on_level: Optional[Callable[[float], None]] = None, endpoint: Optional[EndpointConfig] = None,
                 clock: Callable[[], float] = time.monotonic):
        self.pipeline = pipeline
        self._source_factory = source_factory
        self._wake_factory = wake_factory
        self._vad_factory = vad_factory
        self._transcribe = transcriber
        self._on_heard = on_heard
        self._on_level = on_level
        self._endpoint = endpoint or EndpointConfig()
        self._clock = clock
        self._q: "queue.Queue[np.ndarray]" = queue.Queue(maxsize=QUEUE_BLOCKS)
        self._preroll: Deque[np.ndarray] = collections.deque(maxlen=max(1, int(PREROLL_S * SAMPLE_RATE / BLOCK)))
        self._stop = threading.Event()
        self._wakeup = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._source = None
        self._source_error = ""
        self._wake = None
        self._vad = None
        self._capture: Optional[Capture] = None
        self._requests: "queue.Queue[str]" = queue.Queue()
        self._workers: List[threading.Thread] = []
        self.dropped = 0
        self.blocks = 0
        self.timing = S.LatencyLog()
        pipeline.subscribe(lambda _t: self._wakeup.set())

    # ----- lifecycle (any thread) -----
    def start(self) -> None:
        if self._thread is None:
            self._stop.clear()
            self._thread = threading.Thread(target=self._run, name="presence-audio", daemon=True)
            self._thread.start()

    def stop(self, timeout: float = 3.0) -> None:
        self._stop.set()
        self._wakeup.set()
        t, self._thread = self._thread, None
        if t is not None:
            t.join(timeout)
        for w in list(self._workers):
            w.join(timeout)
        self._close_source()

    def talk(self) -> None:
        """The talk shortcut or button: start a request, or end the one being recorded."""
        self._requests.put("talk")
        self._wakeup.set()

    def barge_in(self) -> None:
        """Speech detected over Prometheus's own voice (Phase E sends this)."""
        self._requests.put("barge_in")
        self._wakeup.set()

    @property
    def mic_open(self) -> bool:
        return self._source is not None

    # ----- the analysis thread -----
    def _run(self) -> None:
        while not self._stop.is_set():
            self._handle_requests()
            self._reconcile()
            if self._source is None:
                self._wakeup.wait(0.1)
                self._wakeup.clear()
                continue
            try:
                block = self._q.get(timeout=0.1)
            except queue.Empty:
                continue
            self._process(block)
        self._close_source()

    def _handle_requests(self) -> None:
        while True:
            try:
                req = self._requests.get_nowait()
            except queue.Empty:
                return
            phase = self.pipeline.phase
            if req == "talk":
                if phase == S.CAPTURING and self._capture is not None:
                    self.pipeline.send("talk_pressed")          # ends the turn now
                    self._finish_capture("ended")
                else:
                    t = self.pipeline.send("talk_pressed")
                    if t.accepted and t.after == S.CAPTURING:
                        self._begin_capture("talk", preroll=True)
            elif req == "barge_in":
                t = self.pipeline.send("barge_in")
                if t.accepted and self._capture is None:
                    self._begin_capture("barge_in", preroll=True)

    def _want_open(self) -> bool:
        phase = self.pipeline.phase
        return not GATE.private and phase in S.MIC_OPEN

    def _reconcile(self) -> None:
        if self._capture is not None and self.pipeline.phase not in (S.WAKE, S.CAPTURING):
            self._capture = None                    # cancelled elsewhere (time-out, Private mode): drop it
        want = self._want_open()
        if want and self._source is None:
            self._open_source()
        elif not want and self._source is not None:
            self._close_source()
        if self.pipeline.phase == S.MONITORING and self._wake is None and self._wake_factory is not None:
            try:
                self._wake = self._wake_factory()
                self._ensure_vad()                  # loaded now, so listening starts the moment the wake word ends
            except Exception as e:
                self.pipeline.send("failed", f"The wake-word model could not be loaded ({type(e).__name__}).")

    def _open_source(self) -> None:
        allowed, reason = GATE.check()
        if not allowed:
            return
        src = self._source_factory()
        try:
            src.start(self._enqueue, self._source_failed)
        except SourceError as e:
            self.pipeline.send("failed", str(e))
            return
        self._source = src

    def _close_source(self) -> None:
        src, self._source = self._source, None
        if src is not None:
            src.stop()
        while not self._q.empty():                  # nothing recorded survives a close
            try:
                self._q.get_nowait()
            except queue.Empty:
                break
        self._preroll.clear()

    def _enqueue(self, block: np.ndarray) -> None:   # PortAudio's thread
        try:
            self._q.put_nowait(block)
        except queue.Full:
            try:
                self._q.get_nowait()
                self.dropped += 1
                self._q.put_nowait(block)
            except (queue.Empty, queue.Full):
                self.dropped += 1

    def _source_failed(self, message: str) -> None:
        self.pipeline.send("failed", message)

    def _process(self, block: np.ndarray) -> None:
        t0 = time.perf_counter()
        self.blocks += 1
        if self._on_level is not None:
            self._on_level(float(np.sqrt(np.mean(np.square(block, dtype=np.float64)))) if len(block) else 0.0)
        phase = self.pipeline.phase
        if phase == S.MONITORING and self._wake is not None:
            det = self._wake.accept(block)
            if det is not None and not det.ignored:
                t = self.pipeline.send("wake_detected", det.keyword)
                if t.accepted:
                    self._begin_capture("wake", preroll=False)   # the request follows the wake word
        elif phase in (S.WAKE, S.CAPTURING) and self._capture is not None:
            self._record(block)
        else:
            self._preroll.append(block)
        self.timing.record("analysis_block_ms", (time.perf_counter() - t0) * 1000.0)

    def _ensure_vad(self) -> None:
        if self._vad is None:
            self._vad = self._vad_factory()

    def _begin_capture(self, origin: str, preroll: bool) -> None:
        self._ensure_vad()
        self._vad.reset()
        cap = Capture(origin, endpointer=Endpointer(self._endpoint))
        if preroll:
            cap.blocks.extend(self._preroll)
        self._preroll.clear()
        self._capture = cap
        if self._source is not None:                # the stream is already running: listening starts now
            cap.announced = True
            self.pipeline.send("capture_started", origin)

    def _record(self, block: np.ndarray) -> None:
        cap = self._capture
        if not cap.announced:                       # audio is really arriving: now it is "listening"
            cap.announced = True
            self.pipeline.send("capture_started", cap.origin)
        cap.blocks.append(block)
        for w in cap.windower.push(block):
            result = cap.endpointer.feed(self._vad.is_speech(w), WINDOW / SAMPLE_RATE)
            if result:
                self._finish_capture(result)
                return

    def _finish_capture(self, result: str) -> None:
        cap, self._capture = self._capture, None
        if cap is None:
            return
        if self._wake is not None:
            self._wake.reset()                      # the request's own words cannot re-trigger the wake word
        if result == "no_speech":
            self.pipeline.send("cancel", "nobody spoke")
            return
        if self.pipeline.phase == S.CAPTURING:
            self.pipeline.send("speech_ended", result)
        pcm = cap.pcm()
        w = threading.Thread(target=self._transcribe_worker, args=(pcm, cap.speech_s, cap.origin),
                             name="presence-stt", daemon=True)
        self._workers = [x for x in self._workers if x.is_alive()] + [w]
        w.start()

    def _transcribe_worker(self, pcm: np.ndarray, speech_s: float, origin: str) -> None:
        try:
            text = self._transcribe(pcm)
            err = ""
        except Exception as e:
            text, err = "", str(e) or type(e).__name__
        finally:
            pcm[:] = 0                              # the recording is not kept once it is text
        self.pipeline.send("transcript_ready", "" if err else text)
        try:
            self._on_heard(Heard(text, speech_s, origin, err))
        except Exception:
            pass


class ArraySource:
    """Plays recorded 16 kHz audio into the engine as if it came from a microphone (tests and diagnostics).
    `speed` 1.0 is real time; higher is faster. Pads with silence afterwards so endpointing can finish."""

    def __init__(self, pcm: np.ndarray, speed: float = 1.0, tail_s: float = 3.0):
        self.pcm = np.concatenate([pcm.astype(np.float32), np.zeros(int(tail_s * SAMPLE_RATE), dtype=np.float32)])
        self.speed = speed
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self.started_at: Optional[float] = None
        self.finished = threading.Event()

    def start(self, on_block: Callable[[np.ndarray], None], on_error: Callable[[str], None]) -> None:
        self._stop.clear()

        def run():
            self.started_at = time.monotonic()
            for i in range(0, len(self.pcm), BLOCK):
                if self._stop.is_set():
                    return
                on_block(self.pcm[i:i + BLOCK].copy())
                due = self.started_at + (i + BLOCK) / SAMPLE_RATE / self.speed
                delay = due - time.monotonic()
                if delay > 0:
                    time.sleep(delay)
            self.finished.set()

        self._thread = threading.Thread(target=run, name="presence-array-source", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        t, self._thread = self._thread, None
        if t is not None and t is not threading.current_thread():
            t.join(2.0)
