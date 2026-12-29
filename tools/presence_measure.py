"""Presence measurements that can be taken without a microphone or a model provider (median and p95).

    python tools/presence_measure.py orb --n 300
    python tools/presence_measure.py speech --voice <folder with a Piper .onnx, tokens.txt, espeak-ng-data> --n 20
    python tools/presence_measure.py idle --seconds 30          (needs PROMETHEUS_HOME/PROMETHEUS_WORKSPACE scratch folders)

orb     the floating orb's state change: from the state signal to the orb repainted (offscreen Qt).
speech  a reply's first sentence available -> its audio ready, with the local Piper voice in process; this is what the
        voice adds after the model's first sentence. It does not include speech recognition or the model.
idle    the desktop app's process: resident memory and CPU share while the window is open and idle.

Prints one JSON object. Wake-word, recognition and barge-in timings come from `diagnostics` and the tests instead.
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


def stats(ms):
    s = sorted(ms)
    return {"n": len(s), "median_ms": round(statistics.median(s), 3), "p95_ms": round(s[max(0, int(round(0.95 * len(s))) - 1)], 3),
            "max_ms": round(s[-1], 3)}


def orb(n: int) -> dict:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PyQt6.QtCore import QObject, pyqtSignal
    from PyQt6.QtWidgets import QApplication

    from app.ui.orb_window import FloatingOrb

    app = QApplication.instance() or QApplication(sys.argv)

    class Settings(dict):
        def get(self, k, d=None):
            return super().get(k, d)

        def set(self, k, v):
            self[k] = v

    class Source(QObject):
        changed = pyqtSignal(str)

    src, w = Source(), FloatingOrb(Settings())
    w.show()
    app.processEvents()
    seen = {}
    src.changed.connect(lambda s: (w.set_state(s, 0, ""), w.repaint(), seen.__setitem__("t", time.perf_counter())))
    states = ["IDLE", "THINKING", "SPEAKING", "WORKING", "LISTENING", "ERROR"]
    out = []
    for i in range(n):
        t0 = time.perf_counter()
        src.changed.emit(states[i % len(states)])
        out.append((seen["t"] - t0) * 1000)
        app.processEvents()
    return {"orb_state_update": stats(out), "platform": "offscreen Qt (" + sys.platform + ")"}


def speech(voice: str, n: int) -> dict:
    import numpy as np
    import sherpa_onnx

    from app.services.presence.spoken import SpokenReply

    onnx = [f for f in os.listdir(voice) if f.endswith(".onnx")][0]
    tts = sherpa_onnx.OfflineTts(sherpa_onnx.OfflineTtsConfig(model=sherpa_onnx.OfflineTtsModelConfig(
        vits=sherpa_onnx.OfflineTtsVitsModelConfig(model=os.path.join(voice, onnx), tokens=os.path.join(voice, "tokens.txt"),
                                                   data_dir=os.path.join(voice, "espeak-ng-data")),
        num_threads=max(1, min(4, (os.cpu_count() or 2) - 1)))))
    replies = ["It will be cloudy in Paris tomorrow, around twelve degrees.",
               "Your bracket meets two of its three requirements.",
               "On it.",
               "The test run failed in the motor driver module.",
               "Sure, I have set a reminder for nine tomorrow morning."]
    tts.generate("Warm up.")                     # the first call loads the model; the app keeps it loaded
    out, audio_s = [], []
    for i in range(n):
        text = replies[i % len(replies)]
        t0 = time.perf_counter()
        line = SpokenReply("voice", by_voice=True).feed(text)
        pcm = np.asarray(tts.generate(line or text).samples, np.float32)
        out.append((time.perf_counter() - t0) * 1000)
        audio_s.append(len(pcm) / tts.sample_rate)
    return {"first_sentence_to_audio": stats(out), "audio_seconds_median": round(statistics.median(audio_s), 2),
            "voice": os.path.basename(os.path.normpath(voice)), "threads": max(1, min(4, (os.cpu_count() or 2) - 1)),
            "cpus": os.cpu_count()}


def idle(seconds: float) -> dict:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    if not (os.environ.get("PROMETHEUS_HOME") and os.environ.get("PROMETHEUS_WORKSPACE")):
        raise SystemExit("set PROMETHEUS_HOME and PROMETHEUS_WORKSPACE to scratch folders first")
    import psutil
    from PyQt6.QtCore import QTimer
    from PyQt6.QtWidgets import QApplication

    import app.application as A

    proc, result = psutil.Process(), {}

    def measure():
        app = QApplication.instance()
        win = [w for w in app.topLevelWidgets() if w.__class__.__name__ == "MainWindow"][0]
        if win.launch is not None:
            win.launch.finish()
        win.resize(1440, 900)
        end = time.monotonic() + 3
        while time.monotonic() < end:
            app.processEvents()
            time.sleep(0.01)
        rss0, cpu0, t0 = proc.memory_info().rss, sum(proc.cpu_times()[:2]), time.monotonic()
        samples = []
        while time.monotonic() - t0 < seconds:
            app.processEvents()
            time.sleep(0.02)
            if len(samples) < 1000 and int((time.monotonic() - t0) * 10) % 10 == 0:
                samples.append(proc.memory_info().rss)
        cpu = sum(proc.cpu_times()[:2]) - cpu0
        result.update(rss_start_mb=round(rss0 / 2**20, 1), rss_end_mb=round(proc.memory_info().rss / 2**20, 1),
                      cpu_percent_of_one_core=round(100 * cpu / (time.monotonic() - t0), 2), seconds=seconds,
                      note="window open and idle; no microphone (wake word off); polling loop of this tool included")
        win.quit()

    orig = QApplication.exec
    QApplication.exec = lambda self: (QTimer.singleShot(1500, measure), orig())[1]
    try:
        A.main(["prometheus"])
    except SystemExit:
        pass
    return result


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="what", required=True)
    o = sub.add_parser("orb")
    o.add_argument("--n", type=int, default=300)
    s = sub.add_parser("speech")
    s.add_argument("--voice", required=True)
    s.add_argument("--n", type=int, default=20)
    i = sub.add_parser("idle")
    i.add_argument("--seconds", type=float, default=30)
    a = ap.parse_args(argv)
    out = orb(a.n) if a.what == "orb" else speech(a.voice, a.n) if a.what == "speech" else idle(a.seconds)
    print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
