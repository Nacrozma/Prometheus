# Presence architecture

Status: **Phases A–E implemented** (audit, prototype, state engine, talk shortcut, Private mode, local wake word,
voice-activity endpointing, hands-free submission, barge-in with echo cancellation). Later phases are listed at the
end as planned, not implemented. Design reference: `docs/redesign/prototypes/presence/`.
Audit and decisions: `docs/PRESENCE_ARCHITECTURE_AUDIT.md`.

## One authority per concern

| Concern | Owner | Notes |
|---|---|---|
| Conversation state (thinking, working, speaking, approval, fault) | Companion events, summarised by `app/services/cockpit.py` | Unchanged. Presence never stores a copy. |
| Voice pipeline phase (off, private, monitoring, wake, capturing, transcribing, error) | `app/services/presence/state.py` `VoicePipeline` | Thread-safe; changes only on named events; refusals are recorded with a reason. |
| What the orb shows | `state.display_state(cockpit_state, phase, interrupted, approval_waiting)` | Computed, stored nowhere. Order: Private > waiting approval > wake/listening/transcribing > conversation. |
| Microphone permission | `app/services/presence/privacy.py` `GATE` | One process-wide gate; every recorder checks it before opening the device. |
| Talk shortcut | `app/services/presence/hotkey.py` `GlobalHotkey` | System-wide where the OS allows it; one talk path in the window. |
| What the speaker is playing (echo reference) | `app/services/presence/echo.py` `ReferenceBuffer`, written by the speech player's tap | 4 s ring in memory, never stored. |

## Voice pipeline events

`wake_detected`, `capture_started`, `talk_pressed`, `speech_ended`, `transcript_ready`, `barge_in`, `cancel`,
`failed`, `private_on`, `private_off`, `wake_enabled`, `wake_disabled` (table `TRANSITIONS`). Time-outs (wake 3 s,
capture 30 s, transcription 60 s) are applied by the owner through `expire()`; nothing moves by itself.
Latency is measured from these real events (`LatencyLog`: wake→listening, hotkey→listening,
barge-in→listening, end of speech→text), median and p95.

The audio engine (below) drives the pipeline from real audio, including `barge_in` when someone talks over a reply.

## Audio engine — the one microphone owner (`app/services/presence/audio.py`)

* One capture stream (sounddevice/PortAudio, 16 kHz mono, 60 ms blocks) feeds a bounded queue (5 s); if analysis
  falls behind, the oldest blocks are dropped and counted. PortAudio's callback only stamps the block with its
  capture time (from PortAudio's ADC time) and copies it.
* One analysis thread opens and closes the device **from the phase**: open while monitoring, waking or capturing,
  and (barge-in on) while Prometheus is speaking; closed otherwise and always in Private mode. Closing empties the queue and the pre-roll, so nothing recorded
  survives it.
* Monitoring: each block goes to the wake-word spotter. A detection (outside its 2 s cool-down) sends
  `wake_detected` and starts the request at once (the stream is already running).
* Shortcut: `talk_pressed` starts a request, with 0.3 s of pre-roll if the stream was already open; pressing again
  ends it at once.
* Capturing: blocks are recorded and re-windowed into 32 ms windows for voice-activity detection; the endpointer
  ends the request after 0.8 s of quiet following at least 0.25 s of speech, gives up after 6 s with no speech
  (back to monitoring, nothing transcribed), and caps a request at 30 s.
* The recording is transcribed on its own thread with the existing whisper.cpp engine (`local_stt.transcribe`,
  temp files deleted), then zeroed. The text goes to the GUI thread as `Heard`.
* Failures (no PortAudio, no device, model will not load, transcription error) become the pipeline's error phase
  or `Heard.error` with a sentence; the next action tries again.
* The engine exists only when voice input (whisper.cpp + model) is set up. With the wake word off it opens the
  microphone only for a shortcut request.

## Barge-in: talking over a reply (`echo.py`, Phase E)

Opt-in (`presence_barge_in`, default off). Pressing the talk shortcut while Prometheus speaks already interrupted
it; this lets a voice do the same.

* **Reference.** `SoundDevicePlayer` plays in fixed 20 ms blocks and hands every chunk to `tap(samples, sr, t)`, `t`
  being when the chunk reaches the speaker (PortAudio's DAC time). `PresenceBridge.reference.push` writes it to a
  `ReferenceBuffer`: a 4 s, 16 kHz ring on a monotonic timeline, with a streaming resampler (Piper plays at
  22.05 kHz; resampling each chunk alone drifted and left seams, which a canceller cannot follow).
* **Microphone open while speaking.** A reference push wakes the analysis thread; with barge-in on and not Private,
  the engine opens the stream for as long as audio plays (plus 0.6 s), and preloads the voice-activity model.
* **Echo canceller.** `EchoCanceller`: partitioned-block frequency-domain adaptive filter (overlap-save, per-bin
  normalised step, gradient constraint), 20 ms blocks, 260 ms echo path. The reference is read 20 ms *later* than
  the microphone's stamp: an echo must never reach the microphone before its reference sample (no filter can cancel
  that), and a later read only adds delay to learn. Adaptation slows to 5 % while someone talks over it. A new
  reply flushes the filter's recent playback (else the last reply's end is subtracted from the next one's first
  words as a ghost echo) but keeps the learned room for the session.
* **Decision.** `BargeInDetector`, in the voice band (150–1200 Hz, where voiced speech is strong and the canceller
  converges best; fricatives it learns slowly would otherwise look like a person): the residual must exceed what is
  expected (echo estimate ÷ measured echo reduction, capped at 7 dB because distortion and unlearned sounds are
  not removed, plus the larger of the room's noise and the residual's own recent floor) by 8 dB, for 80 ms of the
  last 250 ms. Not armed until 4 s of playback have been learned (once per session).
* **Action.** On the analysis thread: `stop_speech()` (the speech service's thread-safe `stop`: queue dropped,
  player aborted within one block), then `barge_in` → capturing, with the residual (Prometheus's voice removed) as
  the pre-roll, then the usual endpointing, transcription and hands-free submission. The Companion's state line says
  "Stopped speaking. Listening", the status bar says why. The wake word is never checked while anything plays, so
  Prometheus cannot wake itself by saying its name.
* **Cost.** About 0.6 ms of analysis per 60 ms block (median, this container), 2 % of one core.

## Wake word and voice activity (`wake.py`, `vad.py`, `models.py`)

* Spotter: sherpa-onnx keyword spotter (zipformer GigaSpeech 3.3M, int8, Apache-2.0), keyword given as the model's
  BPE tokens `▁PRO ME TH E US`. Sensitivity presets low / balanced (default) / high map to threshold and boost.
  Runs in-process (Python package `sherpa-onnx==1.12.40`, bundled in the installer; the models are not).
* Voice activity: Silero VAD (MIT) through sherpa-onnx; an energy detector with an adaptive noise floor is the
  fallback when the model is missing.
* Models: downloaded only when the wake word is turned on (about 18 MB) from the official sherpa-onnx GitHub
  releases through `local_stt.download` (allowed hosts, size cap, archive SHA-256). From the archive only the four
  files the spotter needs are extracted by exact name, each size-capped and SHA-256-checked; no archive is kept.
  Stored in `<data>/presence/models/`.

## Hands-free submission (`transcript.py`, `MainWindow._presence_heard`)

* `assess(text, speech_s, hands_free)` strips a leading "Prometheus", rejects empty text and typical whisper
  hallucinations on short audio ("Thank you.", "you"), keeps text that sounds cut off (ends on "and", "the" …)
  or is too short in the box with the reason, and otherwise marks it to send.
* Settings → Presence → After you speak: **hands-free** (default) sends complete requests by themselves;
  **review** always puts the words in the box. A request while a reply is still running goes into the box.
* In the Cockpit or ORBIT, wake-word words go into that page's box (not sent).
* When the wake word is heard while another app is in front, the window comes forward.

## What shows the voice state (real events only)

The Companion's sun and state line (`presence_phase`: Listening / Turning your words into text), the Cockpit
(derived from the Companion, as before), the tray tooltip ("listening for “Prometheus”", "Private mode:
microphone off"), Settings → Presence's status line, and the microphone level from the engine (the sun's audio
reaction follows real input). The desktop-wide orb (Phase F) will use `display_state`.

## Talk shortcut

* Windows: `RegisterHotKey` (with `MOD_NOREPEAT`) on its own thread and message loop; error 1409 is reported as
  "already used by another app". Released with `WM_QUIT` before the window closes.
* Linux on X11: `XGrabKey` on the root window via libX11, with CapsLock/NumLock variants, on its own thread and
  display connection; `BadAccess` is reported as a conflict. The Xlib error handler is installed only around
  the grab and restored.
* Wayland without X11, macOS: not registered; the status says so and the in-window shortcut still works.
* Debounced (0.35 s) against key auto-repeat. The callback crosses to the GUI thread as a queued signal
  (`app/ui/presence_bridge.py`).
* `MainWindow._presence_talk` is the single path for the system-wide shortcut and the in-window one: in the
  Cockpit or ORBIT it talks there; elsewhere it opens the Companion's Talk (words go into the box to check).
  If voice input is not set up, or Private mode is on, it says so instead of doing nothing.

## Private mode

Tray menu ("Private mode (microphone off)") and Settings → Presence. Turning it on closes the Companion's and
ORBIT's open microphones, makes every recorder refuse to start (`LocalVoiceThread`, the Python Whisper recorder),
moves the pipeline to `private`, and is remembered across restarts (`presence_private`).

## Settings

`presence_hotkey` (default `Ctrl+Shift+Space`, stored in canonical form), `presence_hotkey_global` (default on),
`presence_private` (default off), `presence_wake` (default **off**: always-listening is opt-in),
`presence_wake_sensitivity` (default balanced), `presence_submit` (default hands_free), `presence_barge_in`
(default **off**: the microphone would be open while Prometheus speaks). Settings → Presence shows what the system
answered for the shortcut and what the wake word is doing.

## Shutdown order

The shortcut is released first, a model download is cancelled and the audio engine stopped
(`PresenceBridge.shutdown`), then the existing order (reminders, gestures, orb,
Companion, arm, ORBIT, speech, tray).

## Planned (not implemented yet)

F desktop orb overlay and spoken-reply engine ·
G optional premium voice · H optional Anthropic provider and routing profiles · I desktop awareness ·
J risk-tiered actions and conversational approvals · K proactive notifications · L engineering integration.
