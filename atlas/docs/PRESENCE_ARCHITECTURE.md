# ATLAS Presence — architecture

Status: **Phase B implemented** (state engine, talk shortcut, Private mode). Phases C–L are not implemented;
their plan is in [`PRESENCE_ARCHITECTURE_AUDIT.md`](PRESENCE_ARCHITECTURE_AUDIT.md) §16. Visual direction:
[`presence/README.md`](presence/README.md).

ATLAS Presence is how ATLAS listens, speaks and shows what it is doing. ATLAS is a general co-pilot. Presence
adds no engineering features, no second conversation history, memory store, router, task database or
approval system. It reuses the existing ones.

## Who owns what

| Layer | Owns | Files |
|---|---|---|
| Core (`atlas_core`) | The Presence state, its transitions and their history; Private mode (saved in settings, enforced); validating both shortcuts | `core/src/presence.rs`, `core/src/app.rs` (`presence_*`), `core/src/settings.rs`, `core/src/desktop.rs` |
| Shell (Tauri) | Registering the talk shortcut next to the summon shortcut; the tray's Talk and Private mode items; the four `presence_*` commands | `src-tauri/src/presence.rs`, `src-tauri/src/lib.rs`, `src-tauri/src/commands.rs` |
| Window (React) | Capturing audio only after the core said yes; reporting playback and errors; showing the state | `src/state/voice.ts`, `src/features/presence/*` |

The window never decides a state. It asks the core and displays the answer.

## States

`idle · wake_detected · listening · transcribing · thinking · speaking · interrupted · working ·
awaiting_approval · private · error`

The visible state is **derived**, never stored, from three things the engine tracks and the core's own records:

* **capture**: `off · wake_detected · listening · transcribing`, changed only by events the core accepts;
* **playback**: `idle · speaking · interrupted`;
* **activity**, read from the core when asked: active turns (`Atlas.turns`), running task steps and
  missions (`working`), and live approval waiters (`approvals::Broker::pending_count`).

Priority, highest first: capture states → speaking / interrupted → awaiting approval → error → working →
thinking → private → idle. A pending approval therefore always shows over an old error, and nothing hides the
microphone being on.

## Events and their rules

The window sends `presence_event`. A refused event changes nothing and is still recorded in the history:

| Event | Accepted when | Refused with |
|---|---|---|
| `listen_start {source}` (`window`, `global_shortcut`, `summon`, `wake`) | Capture is off and Private mode is off. Clears a previous error | `permission_denied` in Private mode; `conflict` if already capturing |
| `wake` | Capture is off, Private mode off (Phase C will send it) | same |
| `listen_end` | Listening | `conflict`: the recording is dropped, never transcribed |
| `transcribed` | Transcribing | `conflict`: a stale result is never turned into a draft |
| `listen_cancel` | Always | — |
| `speak_start`, `speak_end`, `interrupt`, `settle` | Always (`speak_end`, `interrupt` and `settle` only change state from the matching playback) | — |
| `failure {reason}` | Always. The reason is stripped of control characters and cut to 300 characters; capture goes off | — |
| `clear_error` | Always | — |

The core keeps the last 64 transitions (`presence_history`) with time, event, from, to, accepted and a note.
It also publishes the `presence` change topic, so every view refreshes from the same source.

## Private mode

* Saved in settings (`presence.private`), so it survives a restart. It can be turned on from Settings → Presence
  (`presence_set_private`) or the tray's check item, and either way it goes through `update_settings`.
* While it is on, the core refuses `listen_start` and `wake`, **and** `voice_transcribe` refuses outright. A
  window that tried to capture anyway would get no text.
* Turning it on forces capture off in the engine, and the window closes a microphone that is open at once.
* Speaking replies still works; typing still works. Turning it on or off is audited
  (`presence.private_on` / `presence.private_off`, no content).

## Talk shortcut

* `presence.talk_shortcut_enabled` (off by default) and `presence.talk_shortcut` (default Ctrl+Shift+Space).
* Validated by the core with the same rules as the summon shortcut (needs Ctrl, Alt or Win; letters and digits
  need two modifiers; system combinations refused). The two shortcuts must differ. Ctrl+Shift+Space is refused
  as the summon shortcut because it is the in-window talk key.
* The shell registers both and tells them apart by the hot-key id. A change that swaps the two releases
  both first. A conflict with another app is shown in Settings → Presence.
* Pressed: with Private mode on, the window shows "the microphone stays off". With ATLAS on screen, the
  window toggles listening without taking focus. With ATLAS hidden or from the tray, ATLAS comes forward and
  starts listening. One press is one toggle: the window ignores a second toggle within 350 ms, because the
  in-window key and the global one can both see the same press.

## Verified, and what is not

* Rust: 8 engine unit tests, `core/tests/presence.rs` (Private mode saved, enforced in transcription,
  audited, kept after a restart; activity from the core's records; shortcut validation and clash; old
  settings files load), and a shell test that two shortcuts can swap in one change.
* Frontend: the voice store asks the core first and obeys refusals (Private mode, stale results, one press
  = one toggle); the playback-to-event mapping; Settings → Presence.
* End-to-end (Linux, WebKitWebDriver): Private mode from Settings refuses the microphone for every
  source, the talk button says why, typing works; the lifecycle in order; a stale result refused; the
  talk shortcut validated, registered (or the conflict shown) and released.
* **Not verified on Windows hardware yet**: a real system-wide talk shortcut press while another app has
  focus, and the tray check item. The Windows CI build runs the same end-to-end suite, but it cannot press a
  global hot key in another app.
