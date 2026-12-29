"""Presence Phase C/D: model download and extraction, wake detector, voice-activity endpointing, transcript
assessment, and the audio engine (single microphone owner) driven by recorded audio.

The engine tests use stand-in detectors so they are exact and fast. `test_real_models_end_to_end` runs the real
sherpa-onnx spotter and Silero VAD when PROMETHEUS_PRESENCE_MODELS names a folder holding the downloaded models
(and a Piper voice for synthetic speech); the Windows workflow runs the same path for real through
`python -m app.services.presence.diagnostics --ci-check`.
"""

import hashlib
import io
import os
import tarfile
import threading
import time

import numpy as np
import pytest

from app.services import local_stt
from app.services.presence import audio as A
from app.services.presence import models, transcript, vad, wake
from app.services.presence import state as S
from app.services.presence.privacy import GATE


# ----- models: pinned download and exact extraction -----
def _tar(members):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:bz2") as tf:
        for name, data in members.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tf.addfile(info, io.BytesIO(data))
    return buf.getvalue()


@pytest.fixture
def fake_kws(monkeypatch):
    payload = {local: f"{local} bytes".encode() for local in models.KWS_FILES}
    files = {local: (inner, hashlib.sha256(payload[local]).hexdigest(), 1000)
             for local, (inner, _sha, _cap) in models.KWS_FILES.items()}
    monkeypatch.setattr(models, "KWS_FILES", files)
    members = {inner: payload[local] for local, (inner, _s, _c) in files.items()}
    members["sherpa-onnx-kws-zipformer-gigaspeech-3.3M-2024-01-01/../../evil.txt"] = b"never written"
    return files, members


def test_extract_takes_only_the_named_files_and_checks_each(tmp_path, fake_kws):
    files, members = fake_kws
    arc = tmp_path / "a.tar.bz2"
    arc.write_bytes(_tar(members))
    models.extract_kws(str(arc), str(tmp_path / "kws"))
    assert sorted(os.listdir(tmp_path / "kws")) == sorted(files)
    assert not (tmp_path / "evil.txt").exists() and not (tmp_path.parent / "evil.txt").exists()


def test_extract_refuses_a_tampered_file(tmp_path, fake_kws):
    files, members = fake_kws
    inner = files["tokens.txt"][0]
    members[inner] = b"tampered"
    arc = tmp_path / "a.tar.bz2"
    arc.write_bytes(_tar(members))
    with pytest.raises(local_stt.SetupError, match="checksum"):
        models.extract_kws(str(arc), str(tmp_path / "kws"))
    assert not (tmp_path / "kws" / "tokens.txt").exists()
    assert not any(n.endswith(".part") for n in os.listdir(tmp_path / "kws"))


def test_extract_refuses_missing_or_oversized_members(tmp_path, fake_kws, monkeypatch):
    files, members = fake_kws
    gone = dict(members)
    del gone[files["joiner.int8.onnx"][0]]
    arc = tmp_path / "a.tar.bz2"
    arc.write_bytes(_tar(gone))
    with pytest.raises(local_stt.SetupError, match="no "):
        models.extract_kws(str(arc), str(tmp_path / "k1"))
    small = {k: (i, s, 3) for k, (i, s, _c) in files.items()}
    monkeypatch.setattr(models, "KWS_FILES", small)
    arc.write_bytes(_tar(members))
    with pytest.raises(local_stt.SetupError, match="expected size"):
        models.extract_kws(str(arc), str(tmp_path / "k2"))


class _Resp:
    def __init__(self, data):
        self._b = io.BytesIO(data)
        self.headers = {"Content-Length": str(len(data))}

    def read(self, n):
        return self._b.read(n)

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def test_setup_downloads_verifies_and_reports_ready(tmp_path, fake_kws, monkeypatch):
    files, members = fake_kws
    arc = _tar(members)
    vad_bytes = b"silero"
    monkeypatch.setattr(models, "KWS_ARCHIVE", models.KWS_ARCHIVE.__class__(
        "k", "k", models.KWS_ARCHIVE.url, hashlib.sha256(arc).hexdigest(), 1))
    monkeypatch.setattr(models, "VAD", models.VAD.__class__("v", "v", models.VAD.url, hashlib.sha256(vad_bytes).hexdigest(), 1))
    asked = []

    def opener(req, timeout=60):
        asked.append(req.full_url)
        return _Resp(arc if req.full_url == models.KWS_ARCHIVE.url else vad_bytes)

    monkeypatch.setattr(models, "runtime_available", lambda: (True, ""))
    st = models.setup(str(tmp_path), opener=opener)
    assert st["ready"] and models.verify(str(tmp_path))
    assert asked == [models.KWS_ARCHIVE.url, models.VAD.url]
    assert not os.path.exists(os.path.join(models.folder(str(tmp_path)), "download"))   # no archive kept
    models.setup(str(tmp_path), opener=opener)                                            # nothing missing: no download
    assert len(asked) == 2


def test_setup_refuses_a_wrong_archive_and_keeps_nothing(tmp_path, fake_kws):
    _files, members = fake_kws

    def opener(req, timeout=60):
        return _Resp(_tar(members))          # does not match the pinned archive SHA-256

    with pytest.raises(local_stt.SetupError, match="checksum"):
        models.setup(str(tmp_path), opener=opener)
    assert not os.path.exists(models.kws_dir(str(tmp_path)))


def test_pinned_sources_are_official_and_allowed():
    for asset in (models.KWS_ARCHIVE, models.VAD):
        assert asset.url.startswith("https://github.com/k2-fsa/sherpa-onnx/releases/download/")
        assert asset.url.startswith(local_stt.ALLOWED_HOSTS) and len(asset.sha256) == 64


# ----- wake detector -----
class FakeSpotter:
    """Reports the keyword when a chunk's peak is above 0.5."""

    def __init__(self):
        self.loud = False
        self.ready = False

    def create_stream(self):
        return object()

    def is_ready(self, stream):
        r, self.ready = self.ready, False
        return r

    def decode_stream(self, stream):
        pass

    def get_result(self, stream):
        r, self.loud = ("PROMETHEUS" if self.loud else ""), False
        return r

    def reset_stream(self, stream):
        pass


class FakeStream:
    def __init__(self, sp):
        self.sp = sp

    def accept_waveform(self, sr, chunk):
        self.sp.ready = True
        self.sp.loud = float(np.max(np.abs(chunk))) > 0.5 if len(chunk) else False


def _detector(clock):
    sp = FakeSpotter()
    sp.create_stream = lambda: FakeStream(sp)
    return wake.WakeDetector("unused", clock=clock, factory=lambda d, s: sp)


def test_wake_detector_reports_once_then_ignores_inside_cooldown():
    now = [100.0]
    w = _detector(lambda: now[0])
    loud, quiet = np.full(1600, 0.9, np.float32), np.zeros(1600, np.float32)
    assert w.accept(quiet) is None
    d = w.accept(loud)
    assert d and d.keyword == "PROMETHEUS" and not d.ignored
    now[0] += 1.0
    assert w.accept(loud).ignored
    now[0] += 2.5
    assert not w.accept(loud).ignored
    assert w.counts() == {"detections": 2, "ignored": 1}
    assert w.timing.summary()["wake_chunk_ms"]["n"] == 4


def test_wake_detector_rejects_unknown_sensitivity():
    with pytest.raises(ValueError):
        wake.WakeDetector("x", "loud", factory=lambda d, s: FakeSpotter())


def test_sensitivity_presets_order():
    th = [wake.SENSITIVITY[k][0] for k in ("low", "balanced", "high")]
    assert th == sorted(th, reverse=True)     # higher sensitivity = lower threshold


# ----- voice activity and endpointing -----
def test_endpointer_ends_after_silence_following_speech():
    ep = vad.Endpointer(vad.EndpointConfig(silence_s=0.8, min_speech_s=0.25))
    w = vad.WINDOW / vad.SAMPLE_RATE
    for _ in range(int(1.0 / w)):
        assert ep.feed(True) is None
    n = 0
    while ep.feed(False) is None:
        n += 1
    assert ep.result == "ended" and abs((n + 1) * w - 0.8) < w
    assert abs(ep.ended_at - 1.0) < w


def test_endpointer_needs_enough_speech_before_a_pause_counts():
    ep = vad.Endpointer(vad.EndpointConfig(silence_s=0.3, min_speech_s=0.5, no_speech_s=60))
    for _ in range(3):
        ep.feed(True)                         # ~0.1 s: a click, not a request
    for _ in range(30):
        ep.feed(False)
    assert ep.result is None


def test_endpointer_gives_up_when_nobody_speaks_and_caps_long_requests():
    ep = vad.Endpointer(vad.EndpointConfig(no_speech_s=1.0))
    while ep.feed(False) is None:
        pass
    assert ep.result == "no_speech"
    ep = vad.Endpointer(vad.EndpointConfig(max_s=2.0))
    while ep.feed(True) is None:
        pass
    assert ep.result == "too_long" and ep.t >= 2.0


def test_energy_vad_separates_speech_from_a_noise_floor():
    rng = np.random.default_rng(1)
    e = vad.EnergyVad()
    noise = lambda: (rng.standard_normal(vad.WINDOW) * 0.003).astype(np.float32)
    assert not any(e.is_speech(noise()) for _ in range(30))
    tone = (0.2 * np.sin(np.arange(vad.WINDOW) * 0.2)).astype(np.float32)
    assert e.is_speech(tone)


def test_windower_rechunks_exactly():
    w = vad.Windower()
    out = w.push(np.ones(1600, np.float32)) + w.push(np.ones(1600, np.float32))
    assert [len(x) for x in out] == [vad.WINDOW] * (3200 // vad.WINDOW)


def test_make_vad_falls_back_to_energy_when_the_model_is_missing(tmp_path):
    assert vad.make_vad(str(tmp_path / "none.onnx")).name == "energy"


# ----- transcript assessment -----
@pytest.mark.parametrize("text,speech,hands_free,submit,why", [
    ("What time is it in Tokyo?", 1.5, True, True, ""),
    ("Prometheus, what time is it?", 1.5, True, True, ""),
    ("Thank you.", 0.4, True, False, "noise"),
    ("", 1.0, True, False, "Nothing"),
    ("[BLANK_AUDIO]", 1.0, True, False, "Nothing"),
    ("Remind me to call the dentist and", 2.0, True, False, "cut off"),
    ("Open my calendar", 1.0, False, False, "Review first"),
    ("Thank you very much for the summary.", 2.0, True, True, ""),
])
def test_assess(text, speech, hands_free, submit, why):
    v = transcript.assess(local_stt.clean_text(text), speech, hands_free)
    assert v.submit is submit
    assert why in v.reason
    assert not v.text.lower().startswith("prometheus")


# ----- the audio engine -----
class ListSource:
    """A microphone stand-in: pushes the given blocks when started; records opens and closes."""

    log = []

    def __init__(self, blocks, fail=None):
        self.blocks, self.fail = blocks, fail
        self._t = None
        self._stop = threading.Event()

    def start(self, on_block, on_error):
        if self.fail:
            raise A.SourceError(self.fail)
        ListSource.log.append("open")
        self._stop.clear()

        def run():
            for b in self.blocks:
                if self._stop.is_set():
                    return
                on_block(b)
                time.sleep(0.002)

        self._t = threading.Thread(target=run, daemon=True)
        self._t.start()

    def stop(self):
        ListSource.log.append("close")
        self._stop.set()


class LoudWake:
    """Detects the wake word on a block whose peak is 0.9 (a marker value)."""

    def __init__(self):
        self.resets = 0

    def accept(self, block):
        if len(block) and abs(float(block.max()) - 0.9) < 1e-6:
            return wake.Detection("PROMETHEUS", time.monotonic())
        return None

    def reset(self):
        self.resets += 1


class ThresholdVad:
    name = "test"

    def is_speech(self, w):
        return float(np.max(np.abs(w))) > 0.05

    def reset(self):
        pass


def _blocks(pattern):
    """'w' wake marker, 's' speech, '.' silence: one 100 ms block each."""
    out = []
    for c in pattern:
        if c == "w":
            out.append(np.full(A.BLOCK, 0.9, np.float32))
        elif c == "s":
            out.append((0.3 * np.sin(np.arange(A.BLOCK) * 0.3)).astype(np.float32))
        else:
            out.append(np.zeros(A.BLOCK, np.float32))
    return out


def _engine(pattern, wake_on=True, transcriber=None, endpoint=None, fail=None):
    pipe = S.VoicePipeline(wake_enabled=wake_on)
    heard = []
    done = threading.Event()
    src = ListSource(_blocks(pattern), fail=fail)
    eng = A.AudioEngine(pipe, lambda: src, LoudWake, ThresholdVad,
                        transcriber or (lambda pcm: f"{len(pcm)}"),
                        lambda h: (heard.append(h), done.set()),
                        endpoint=endpoint or vad.EndpointConfig(silence_s=0.5, min_speech_s=0.2, no_speech_s=1.5))
    return pipe, eng, heard, done


def _wait(cond, t=5.0):
    end = time.monotonic() + t
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.01)
    return False


@pytest.fixture(autouse=True)
def _gate_open():
    GATE.set_private(False)
    ListSource.log = []
    yield
    GATE.set_private(False)


def test_wake_word_records_the_request_until_silence_then_transcribes():
    pipe, eng, heard, done = _engine("..w" + "s" * 12 + "." * 30)
    seen = []
    pipe.subscribe(lambda t: seen.append(t.after) if t.accepted else None)
    eng.start()
    try:
        assert done.wait(5)
    finally:
        eng.stop()
    h = heard[0]
    assert h.origin == "wake" and not h.error
    samples = int(h.text)
    assert 12 * A.BLOCK <= samples <= (12 + 8) * A.BLOCK          # the request plus the silence that ended it
    assert seen[:3] == [S.WAKE, S.CAPTURING, S.TRANSCRIBING] and _wait(lambda: pipe.phase == S.MONITORING)
    lat = pipe.latency.summary()
    assert lat["wake_to_listening"]["n"] == 1 and lat["speech_end_to_text"]["n"] == 1
    assert ListSource.log[0] == "open"


def test_nobody_speaking_after_the_wake_word_goes_back_to_monitoring():
    pipe, eng, heard, done = _engine("..w" + "." * 40)
    eng.start()
    try:
        assert _wait(lambda: any(t.event == "cancel" and t.accepted for t in pipe.snapshot(50).history))
    finally:
        eng.stop()
    assert heard == [] and pipe.phase == S.MONITORING


def test_talk_without_wake_word_opens_the_microphone_only_for_the_request():
    pipe, eng, heard, done = _engine("s" * 10 + "." * 30, wake_on=False)
    eng.start()
    try:
        time.sleep(0.1)
        assert ListSource.log == []                                  # off: no stream at all
        eng.talk()
        assert done.wait(5)
        assert _wait(lambda: pipe.phase == S.OFF)
        assert _wait(lambda: ListSource.log == ["open", "close"])   # closed again after the request
    finally:
        eng.stop()
    assert heard[0].origin == "talk"


def test_pressing_talk_again_ends_the_request_at_once():
    pipe, eng, heard, done = _engine("s" * 300, wake_on=False,
                                     endpoint=vad.EndpointConfig(silence_s=5, no_speech_s=10, max_s=60))
    eng.start()
    try:
        eng.talk()
        assert _wait(lambda: pipe.phase == S.CAPTURING)
        time.sleep(0.15)
        eng.talk()
        assert done.wait(5)
    finally:
        eng.stop()
    assert heard[0].origin == "talk" and int(heard[0].text) < 300 * A.BLOCK


def test_private_mode_closes_the_stream_and_drops_the_recording():
    pipe, eng, heard, done = _engine("..w" + "s" * 400, endpoint=vad.EndpointConfig(silence_s=5, max_s=60))
    eng.start()
    try:
        assert _wait(lambda: pipe.phase == S.CAPTURING)
        GATE.set_private(True)
        pipe.send("private_on")
        assert _wait(lambda: not eng.mic_open)
        time.sleep(0.2)
    finally:
        eng.stop()
    assert heard == [] and pipe.phase == S.PRIVATE and ListSource.log[-1] == "close"


def test_a_microphone_that_cannot_open_is_an_error_with_a_sentence():
    pipe, eng, heard, done = _engine("", fail="The microphone could not be opened (busy).")
    eng.start()
    try:
        assert _wait(lambda: pipe.phase == S.ERROR)
    finally:
        eng.stop()
    assert "could not be opened" in pipe.snapshot().error


def test_a_transcription_failure_is_reported_not_swallowed():
    def boom(pcm):
        raise local_stt.SetupError("speech recognition failed (exit 3)")

    pipe, eng, heard, done = _engine("..w" + "s" * 8 + "." * 20, transcriber=boom)
    eng.start()
    try:
        assert done.wait(5)
    finally:
        eng.stop()
    assert "exit 3" in heard[0].error and heard[0].text == ""


def test_queue_overflow_drops_oldest_blocks_and_counts_them():
    pipe = S.VoicePipeline()
    eng = A.AudioEngine(pipe, lambda: None, None, ThresholdVad, lambda p: "", lambda h: None)
    for _ in range(A.QUEUE_BLOCKS + 7):
        eng._enqueue(np.zeros(A.BLOCK, np.float32))
    assert eng.dropped == 7 and eng._q.qsize() == A.QUEUE_BLOCKS


def test_source_failure_without_portaudio_is_a_source_error(monkeypatch):
    import builtins

    real = builtins.__import__

    def no_sd(name, *a, **k):
        if name == "sounddevice":
            raise OSError("PortAudio library not found")
        return real(name, *a, **k)

    monkeypatch.setattr(builtins, "__import__", no_sd)
    with pytest.raises(A.SourceError, match="No audio input"):
        A.SoundDeviceSource().start(lambda b: None, lambda m: None)


# ----- the real models (opt-in locally; the Windows workflow runs this path for real) -----
REAL = os.environ.get("PROMETHEUS_PRESENCE_MODELS", "")


@pytest.mark.skipif(not REAL, reason="set PROMETHEUS_PRESENCE_MODELS to a folder with the downloaded models and a Piper voice")
def test_real_models_end_to_end():
    import sherpa_onnx

    from app.services.presence import diagnostics as D

    voice = os.path.join(REAL, "vits-piper-en_US-ryan-medium")
    onnx = [f for f in os.listdir(voice) if f.endswith(".onnx")][0]
    tts = sherpa_onnx.OfflineTts(sherpa_onnx.OfflineTtsConfig(model=sherpa_onnx.OfflineTtsModelConfig(
        vits=sherpa_onnx.OfflineTtsVitsModelConfig(model=os.path.join(voice, onnx), tokens=os.path.join(voice, "tokens.txt"),
                                                   data_dir=os.path.join(voice, "espeak-ng-data")), num_threads=2)))
    sr = tts.sample_rate
    g = lambda s: np.array(tts.generate(s).samples, np.float32)
    ok = 0
    for _ in range(3):        # Piper speech varies per run; the spotter catches most renditions, not all
        pcm = D.resample(np.concatenate([np.zeros(sr, np.float32), g("Prometheus."), np.zeros(int(0.35 * sr), np.float32),
                                         g("What is the weather like in Paris tomorrow?")]), sr)
        rep = D.run_recording(REAL, pcm, lambda x: f"{len(x)}", speed=4.0, timeout=30)
        ok += rep["ok"]
        if rep["ok"]:
            assert rep["vad"] == "silero" and rep["heard"]["origin"] == "wake"
    assert ok >= 2
