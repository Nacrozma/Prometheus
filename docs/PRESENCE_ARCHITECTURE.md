# Presence architecture

Status: **Phases A–B implemented** (audit, prototype, state engine, talk shortcut, Private mode). Later phases
are listed at the end as planned, not implemented. Design reference: `docs/redesign/prototypes/presence/`.
Audit and decisions: `docs/PRESENCE_ARCHITECTURE_AUDIT.md`.

## One authority per concern

| Concern | Owner | Notes |
|---|---|---|
| Conversation state (thinking, working, speaking, approval, fault) | Companion events, summarised by `app/services/cockpit.py` | Unchanged. Presence never stores a copy. |
| Voice pipeline phase (off, private, monitoring, wake, capturing, transcribing, error) | `app/services/presence/state.py` `VoicePipeline` | Thread-safe; changes only on named events; refusals are recorded with a reason. |
| What the orb shows | `state.display_state(cockpit_state, phase, interrupted, approval_waiting)` | Computed, stored nowhere. Order: Private > waiting approval > wake/listening/transcribing > conversation. |
| Microphone permission | `app/services/presence/privacy.py` `GATE` | One process-wide gate; every recorder checks it before opening the device. |
| Talk shortcut | `app/services/presence/hotkey.py` `GlobalHotkey` | System-wide where the OS allows it; one talk path in the window. |

## Voice pipeline events

`wake_detected`, `capture_started`, `talk_pressed`, `speech_ended`, `transcript_ready`, `barge_in`, `cancel`,
`failed`, `private_on`, `private_off`, `wake_enabled`, `wake_disabled` (table `TRANSITIONS`). Time-outs (wake 3 s,
capture 30 s, transcription 60 s) are applied by the owner through `expire()`; nothing moves by itself.
Latency is measured from these real events (`LatencyLog`: wake→listening, hotkey→listening,
barge-in→listening, end of speech→text), median and p95.

In Phase B the pipeline is driven by Private mode only: capture still uses the existing Talk recorders. Phases C–E
connect the wake detector, voice-activity detection and barge-in to it.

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
`presence_private` (default off). Settings → Presence shows what the system answered for the shortcut.

## Shutdown order

The shortcut is released first (`PresenceBridge.shutdown`), then the existing order (reminders, gestures, orb,
Companion, arm, ORBIT, speech, tray).

## Planned (not implemented yet)

C wake word (sherpa-onnx keyword spotter, on-demand model with pinned SHA-256) · D voice-activity detection and
hands-free submission · E barge-in with echo cancellation · F desktop orb overlay and spoken-reply engine ·
G optional premium voice · H optional Anthropic provider and routing profiles · I desktop awareness ·
J risk-tiered actions and conversational approvals · K proactive notifications · L engineering integration.
