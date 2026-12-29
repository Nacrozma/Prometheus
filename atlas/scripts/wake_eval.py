"""Synthetic evaluation of the wake word "ATLAS" (developer tool; not part of the app).

Renders positive phrases and near-miss decoys with Piper voices (sherpa-onnx TTS), adds light noise, and feeds
them in 100 ms blocks (as ATLAS does) to the sherpa-onnx keyword spotter at several sensitivity settings. Reports
detections, false triggers and processing time per block. Synthetic voices in a clean signal: real voices, accents,
rooms and microphones are not covered, so the result chooses a starting point and nothing more.

    python -I scripts/wake_eval.py --model <kws dir> --voices <dir with vits-piper-* folders> [--json out.json]

Needs: pip install sherpa-onnx==1.12.40 numpy (the version ATLAS pins).
"""

from __future__ import annotations

import argparse
import glob
import json
import os
import statistics
import time

import numpy as np
import sherpa_onnx

RATE = 16_000
BLOCK = RATE // 10
KEYWORD = "▁AT LA S @ATLAS"
POSITIVES = [
    "Atlas.",
    "Atlas, what is on my list today?",
    "Hey Atlas, open my tasks.",
    "Okay Atlas, remind me at five.",
    "Atlas, are you there?",
    "Atlas. Read me the last message.",
]
DECOYS = [
    "Atlanta is warm in May.",
    "At last, the train arrived.",
    "Our team will outlast them.",
    "Alice and Dallas are friends.",
    "The attic has old boxes.",
    "At least we tried.",
    "Let's drive to the Atlantic coast.",
    "Address it to the office.",
    "Battle us if you dare.",
    "Tell us a story about the sea.",
    "I sat last in the line.",
    "We had lettuce at lunch.",
    "That cutlass is very old.",
    "The atlantic salmon was fresh.",
    "Put the plates on the table, thanks.",
]
#: Ordinary speech with no keyword in it, for a false-trigger rate per hour (each voice reads all of it).
ORDINARY = [
    "This morning I checked the weather, made a cup of tea and read through the notes from yesterday's meeting.",
    "The library closes at six on weekdays, so we should leave a little earlier if we want to return the books.",
    "Last summer we drove along the coast, stopping at small villages and eating far too much ice cream.",
    "Please move the dentist appointment to Thursday afternoon and send a short message to let them know.",
    "The report needs another section on costs, and the charts should use the same colours as last time.",
    "At the end of the day, what matters most is that everyone gets home safely and has time to rest.",
    "She said the train was late again, so the whole team started the workshop about twenty minutes after nine.",
    "Remember to water the plants, take out the recycling and lock the back door before you go to bed.",
    "Our neighbours adopted a small grey cat, and it already spends most afternoons asleep on their window sill.",
    "If the battery runs low, plug the laptop in and let it charge for at least an hour before the call.",
    "We talked about the plan for next quarter, the budget for travel and who will lead the new project.",
    "The museum has a collection of old maps, globes and navigation instruments from the sixteenth century.",
]
SPEEDS = (0.9, 1.0, 1.15)
GRID = [(t, s) for t in (0.05, 0.10, 0.15, 0.20, 0.25) for s in (1.0, 1.25, 1.5, 2.0)]


def tts_for(voice_dir: str) -> sherpa_onnx.OfflineTts:
    model = glob.glob(os.path.join(voice_dir, "*.onnx"))[0]
    cfg = sherpa_onnx.OfflineTtsConfig(
        model=sherpa_onnx.OfflineTtsModelConfig(
            vits=sherpa_onnx.OfflineTtsVitsModelConfig(
                model=model, tokens=os.path.join(voice_dir, "tokens.txt"), data_dir=os.path.join(voice_dir, "espeak-ng-data")
            ),
            num_threads=2,
        )
    )
    return sherpa_onnx.OfflineTts(cfg)


def render(tts, text: str, speed: float, rng: np.random.Generator) -> np.ndarray:
    a = tts.generate(text, sid=0, speed=speed)
    x = np.asarray(a.samples, dtype=np.float32)
    if a.sample_rate != RATE:  # linear resampling is enough for this purpose
        n = int(len(x) * RATE / a.sample_rate)
        x = np.interp(np.linspace(0, len(x) - 1, n), np.arange(len(x)), x).astype(np.float32)
    pad = np.zeros(int(0.4 * RATE), dtype=np.float32)
    x = np.concatenate([pad, x, np.zeros(int(0.8 * RATE), dtype=np.float32)])
    # Light background noise about 25 dB below the speech.
    rms = float(np.sqrt(np.mean(x**2)) or 1e-3)
    return (x + rng.normal(0, rms / 18, size=x.shape)).astype(np.float32)


def spotter(model_dir: str, keywords_file: str, threshold: float, score: float) -> sherpa_onnx.KeywordSpotter:
    m = lambda prefix: glob.glob(os.path.join(model_dir, f"{prefix}-*.int8.onnx"))[0]
    return sherpa_onnx.KeywordSpotter(
        tokens=os.path.join(model_dir, "tokens.txt"), encoder=m("encoder"), decoder=m("decoder"), joiner=m("joiner"),
        num_threads=1, keywords_file=keywords_file, keywords_score=score, keywords_threshold=threshold, max_active_paths=4,
    )


def count(kws, audio: np.ndarray, times: list[float]) -> int:
    stream = kws.create_stream()
    hits = 0
    for i in range(0, len(audio), BLOCK):
        t0 = time.perf_counter()
        stream.accept_waveform(RATE, audio[i : i + BLOCK])
        while kws.is_ready(stream):
            kws.decode_stream(stream)
            if kws.get_result(stream):
                hits += 1
                kws.reset_stream(stream)
        times.append((time.perf_counter() - t0) * 1000)
    return hits


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True)
    ap.add_argument("--voices", required=True)
    ap.add_argument("--json")
    args = ap.parse_args()
    rng = np.random.default_rng(7)
    voices = sorted(glob.glob(os.path.join(args.voices, "vits-piper-*")))
    pos, neg, ordinary = [], [], []
    for v in voices:
        tts = tts_for(v)
        for sp in SPEEDS:
            pos += [render(tts, t, sp, rng) for t in POSITIVES]
            neg += [render(tts, t, sp, rng) for t in DECOYS]
        ordinary.append(np.concatenate([render(tts, t, 1.0, rng) for t in ORDINARY]))
    neg_seconds = sum(len(x) for x in neg) / RATE
    ordinary_seconds = sum(len(x) for x in ordinary) / RATE
    kw_file = os.path.join(os.path.dirname(os.path.abspath(args.json or ".")) or ".", "atlas_keywords.txt")
    with open(kw_file, "w", encoding="utf-8") as f:
        f.write(KEYWORD + "\n")
    rows = []
    for threshold, score in GRID:
        kws = spotter(args.model, kw_file, threshold, score)
        times: list[float] = []
        detected = sum(1 for x in pos if count(kws, x, times) > 0)
        false = sum(count(kws, x, times) for x in neg)
        ordinary_false = sum(count(kws, x, times) for x in ordinary)
        times.sort()
        rows.append(
            {
                "threshold": threshold, "score": score, "detected": detected, "positives": len(pos), "false_triggers": false,
                "negatives": len(neg), "negative_minutes": round(neg_seconds / 60, 1),
                "ordinary_false_triggers": ordinary_false, "ordinary_minutes": round(ordinary_seconds / 60, 1),
                "ms_per_100ms_median": round(statistics.median(times), 3), "ms_per_100ms_p95": round(times[int(0.95 * (len(times) - 1))], 3),
            }
        )
        print(json.dumps(rows[-1]))
    if args.json:
        with open(args.json, "w", encoding="utf-8") as f:
            json.dump({"voices": [os.path.basename(v) for v in voices], "speeds": SPEEDS, "rows": rows}, f, indent=2)


if __name__ == "__main__":
    main()
