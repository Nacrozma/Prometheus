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
| Windows `RegisterHotKey`: registers, second registration reported as conflict (1409), freed on stop | `test_windows_global_shortcut_registers_and_detects_conflict` | runs on the Windows CI VM (result recorded below once the run finishes) |
| Full suite | Linux container | 1009 passed, 3 skipped |
| Desktop self-test | Linux container, offscreen | ok |

## Phase A — wake-word engine evaluation (synthetic)

sherpa-onnx keyword spotter (zipformer gigaspeech 3.3M, int8), 3 Piper voices × 3 speeds, 6 positive phrases and
10 decoys (54 positives, 90 negatives): 51/54 detected, 0/90 false triggers at threshold 0.20, score 1.5.
Processing per 100 ms of audio: median 0.17 ms, p95 about 5.8 ms (Linux container CPU). Synthetic speech only; real
voices, accents, rooms and background noise are not covered by this.

## Not yet validated

Physical Windows desktop, real microphone and speakers, a person's voice, false wakes over hours of real audio,
barge-in with real echo, CPU and memory over a long session, any cloud voice or model provider (not reachable from
this environment).
