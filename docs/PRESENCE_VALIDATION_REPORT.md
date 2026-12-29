# Presence validation report

Every figure states where it was measured. "Synthetic" means generated speech or simulated input in a Linux
container, not a person at a real microphone. Nothing here has been checked on a physical Windows desktop with a
real microphone and speakers yet; that is listed under "Not yet validated".

## Phase B — state engine, talk shortcut, Private mode

| Check | Where | Result |
|---|---|---|
| Phase machine: every transition, refusals, Private lock-out, time-outs, latency log, 4-thread stress | `tests/test_presence.py` (Linux container) | pass |
| Display state for every Cockpit state × phase | same | pass |
| X11 system-wide shortcut: registers, fires on a simulated key press (XTest), ignores plain Space, detects a second grab as a conflict, frees the combination on stop | same, under Xvfb | pass |
| X11 shortcut latency, simulated key press → callback | Xvfb, 5 runs | 0.25–0.33 ms (median 0.27 ms) |
| Real main window under Xvfb: shortcut registered system-wide; simulated press opens Talk in the Companion | `test_window_system_wide_shortcut_on_x11` | pass |
| Private mode: tray/settings stay in step, the real whisper.cpp recorder refuses to start, the shortcut explains why, setting remembered | window tests (offscreen and Xvfb) | pass |
| Invalid shortcut refused with a sentence; valid one stored in canonical form | window tests | pass |
| Windows `RegisterHotKey`: registers, second registration reported as conflict (1409), freed on stop | `test_windows_global_shortcut_registers_and_detects_conflict`, Windows CI run 52496253818 (commit b02fa02) | suite passed on Windows (1007 passed, 5 skipped); the run did not list skip reasons, so `-rs` was added to show them from the next run |
| Full suite | Linux container | 1009 passed, 3 skipped |
| Desktop self-test | Linux container, offscreen | ok |

## Phases C–D — wake word, voice activity, hands-free submission

| Check | Where | Result |
|---|---|---|
| Model download: pinned archive SHA-256, only the 4 named files extracted, each SHA-256 and size checked; tampered, missing, oversized and path-escaping members refused; nothing kept on failure | `tests/test_presence_voice.py` | pass |
| Engine with stand-in microphone: wake → record → end on silence → transcribe; nobody speaks → back to monitoring; shortcut opens the microphone only for the request and closes it after; second press ends at once; Private mode closes the stream and drops the recording; device failure and transcription failure reported with sentences; queue overflow counted | same | pass |
| Transcript assessment (send / box / drop) | same | pass |
| Real main window: shortcut → hands-free request sent; review mode → box; "Thank you." on short audio dropped; listening and transcribing shown; microphone closed afterwards | `tests/test_presence.py` window tests (offscreen and Xvfb) | pass |
| Real models end to end (real spotter + Silero VAD + engine, synthetic speech) | `test_real_models_end_to_end` (opt-in locally) and `diagnostics --ci-check` | Linux container: pass; Windows CI: see below |
| `diagnostics --ci-check` with the app's own downloaded Alba voice, Linux container, no whisper.cpp | 6 renditions of "Prometheus." + request | 5/6 woke and were recorded and ended by silence |
| Wake → listening (stream already open) | same | 0.06–0.08 ms (Linux container) |
| Analysis per 100 ms block (spotter or VAD) | same | median 0.6–0.8 ms, p95 6–10 ms; 0 blocks dropped |
| Desktop self-test: Private mode refuses the microphone, endpointing works, the sherpa-onnx runtime loads | `python -m app --self-test` (and the packaged Windows build in CI) | Linux: ok |

### Wake-word accuracy on synthetic speech (Linux container)

Three Piper voices (Alba, Ryan, Lessac), 10 renditions each of "Prometheus." + pause + request and of
"Prometheus, request" (60 positives), and 15 decoy sentences × 3 voices × 2 (90 negatives) including near-words
("Pro methods use less energy", "Promise me this", "the Prometric centre", "Prometheans are rare"):

| Sensitivity | Detected | False triggers |
|---|---|---|
| low | 52/60 (87 %) | 0/90 |
| balanced (default) | 53/60 (88 %) | 2/90 (both "Pro methods …") |
| high | 55/60 (92 %) | 4/90 (all "Pro methods …") |

Isolated "Prometheus." in the Alba voice alone: 7/12 at balanced, 9/12 at high, so detection depends on the voice.
Extra spellings of the keyword (PROMETHIUS, PRO METHEUS, PROMETHEOUS) did not change detection and were not
adopted. These are synthetic voices in silence: real voices, accents, distance, rooms and background noise are not
covered, and false wakes over hours of real audio are not measured yet.

## Phase A — wake-word engine evaluation (synthetic)

sherpa-onnx keyword spotter (zipformer gigaspeech 3.3M, int8), 3 Piper voices × 3 speeds, 6 positive phrases and
10 decoys (54 positives, 90 negatives): 51/54 detected, 0/90 false triggers at threshold 0.20, score 1.5.
Processing per 100 ms of audio: median 0.17 ms, p95 about 5.8 ms (Linux container CPU). Synthetic speech only; real
voices, accents, rooms and background noise are not covered by this.

## Not yet validated

Physical Windows desktop, real microphone and speakers (the engine has only been fed recorded audio; on the CI
machines there is no microphone), a person's voice, false wakes over hours of real audio, end-of-speech to text
with whisper.cpp on real hardware (CI measures it on synthetic speech), barge-in with real echo, CPU and memory
over a long session, any cloud voice or model provider (not reachable from this environment).
