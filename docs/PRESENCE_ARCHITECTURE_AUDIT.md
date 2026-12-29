# Presence — architecture audit (Phase A)

Date: 2026-12-29 · Branch `claude/prometheus-ai-evaluation-pxqzfr` · base commit `e685479`.
Scope: what exists today, traced through the actual code, before any Presence code was written. Each line names
the file it was read from. Where something was **measured** here (Linux container), that is said; nothing
below was run on a Windows desktop or with a real microphone or speaker.

## 1. Audio today

| Piece | Where | What it actually does |
|---|---|---|
| Speech output (TTS) | `app/services/speech.py` `SpeechService` | One shared service. A synth thread turns queued text chunks (≤ 360 chars, `chunks()`) into audio with the chosen engine; a play thread plays them. `stop()` bumps a generation counter, drains both queues and calls `player.abort()`. |
| Local engine (Piper) | `speech.py` `LocalEngine` | Runs the `sherpa-onnx-offline-tts` **program** (pinned sherpa-onnx 1.12.40 release, SHA-256 checked) once per chunk with a Piper VITS voice; writes a temp WAV, reads it back. No text leaves the PC. |
| Online engine | `speech.py` `MicrosoftEngine` | edge-tts (reply text sent to Microsoft). Opt-in, disclosed. **No automatic fallback** between engines (deliberate). |
| Player | `speech.py` `SoundDevicePlayer` | `sounddevice.OutputStream` callback; `abort()` takes effect at the next callback block; reports an RMS level for the avatar. Block size is left to PortAudio (not fixed). |
| Qt bridge | `app/ui/speech_bridge.py` | Signals `level`, `speaking`, `error`; owned by `MainWindow`, used by Companion and ORBIT. |
| Speech input (STT) | `app/services/local_stt.py`, `app/ui/voice_setup.py` `LocalVoiceThread` | Push-to-talk: a `QThread` opens its own `sounddevice.InputStream` (16 kHz mono) while the Talk button is held/checked, then runs the **whisper.cpp CLI** (`whisper-cli`, pinned 1.8.2, models tiny/base/small, SHA-256 checked) on a temp WAV. Not streaming: one transcript after recording stops. `clean_text()` removes `[BLANK_AUDIO]`-style tags. |
| What happens to a transcript | `companion.py` `_transcribed` | Put **into the input box** for the user to check; never sent automatically. |
| ORBIT voice | `app/services/orbit_voice.py` `TurnTaker`, `gui_orb.WhisperVoiceThread` | Level-based turn-taking (speech / end / idle) for ORBIT's continuous mode; uses levels only, adaptive noise floor. Not wired to the Companion. |
| Echo cancellation, barge-in | — | **None.** While Prometheus speaks, nothing listens. The only interrupt is the hard `interrupt()` (button, Esc, palm gesture). |
| Wake word | — | **None.** |

Environment facts checked here: `sounddevice` cannot load in this container (`PortAudio library not found`), so
every audio path below is designed behind an interface that tests can drive without a device. On Windows the
sounddevice wheel ships PortAudio (that is how voice works in the installed app today).

## 2. Conversation pipeline

`CompanionPage.send()` → `_start()` builds `gui_orb.PrometheusWorker(router, messages, auto_approve)` (a
`QThread`). The worker streams `router.completion(stream=True)`, emits `text_delta` (throttled raw markdown),
`partial_text` (each finished sentence through `SpeechFilter`, which the Companion sends straight to TTS),
`tool_executed`, `confirmation_requested` (blocks the worker on a `threading.Event` until
`provide_confirmation()`), `response_received` (final text). `request_stop()` sets a flag checked between
stream chunks and releases a waiting confirmation as "denied". History is one list (`self.messages`) saved by
`ConversationStore` + `gui_orb._save_session`. The Cockpit is a front over the same page (one conversation, one
worker, one approval gate) — Presence must use this same engine, not a second one.

Speech today reads **every sentence of the written answer** as it streams. There is no separate spoken reply.

## 3. Model router

`prometheus.py` §8: `PROVIDER_ENDPOINTS` (openrouter, groq, cerebras, ollama — all OpenAI-compatible through the
`openai` SDK), `MultiProviderClient.completion()`, `RotatingLLMRouter` (priority `PROVIDER_PRIORITY`, 60 s
cool-down on 401/403/429/auth/quota, rotate on other errors, caller-chosen model honoured only on the first
candidate), `RouterHandle.reload()` (the single `llm_router` everyone imports), `_UnconfiguredRouter`.
Usage: token counts per provider for non-streamed calls only (streamed GUI turns are a documented gap). **No
price table and no budget system** — removed on purpose (CLAUDE.md §7: prices must be sourced and dated).
OpenAI was removed by the owner on 2026-10-03 and must stay removed. Anthropic is absent.

Consequence for Phase H: Anthropic must be added as **one more provider inside this router** (an adapter with
the same `completion()` surface returning OpenAI-shaped stream chunks so `PrometheusWorker` is unchanged), not
a second router. Routing profiles become an ordering/filter over the same candidates. Any budget is new
(there is nothing to respect or compete with) and must stay token-based unless a sourced, dated price is shown.

## 4. Settings and credentials

`app/settings.py`: one JSON settings file (atomic writes via `state_io`), defaults dict, `get/set`. Keys are
**never** stored there: `app/credentials.py` keeps provider keys in the OS credential store (`keyring`,
Windows Credential Manager first) and copies them into the process environment at start-up, where the core
reads them; an existing environment variable / `.env` wins. `KNOWN_KEYS` lists what the UI can store
(OpenRouter, Groq, Cerebras, Tavily). New cloud keys (Anthropic, a neural-voice provider) belong here.

## 5. Shortcuts and the global hotkey

`MainWindow` registers `QShortcut`s (`Ctrl+K`, `Ctrl+N`, `Ctrl+,`, `Ctrl+Q`, `Ctrl+Shift+O`,
**`Ctrl+Shift+Space` → ORBIT talk**, `Ctrl+B`, `Ctrl+1..9`). All are application shortcuts: they fire only
while a Prometheus window has focus. **There is no global hotkey.** Qt has no cross-platform global-shortcut
API, so a global hotkey needs native code per platform: Windows `RegisterHotKey` (user32, a thread with its own
message loop; fails with `ERROR_HOTKEY_ALREADY_REGISTERED` when another app owns the chord — that is the
conflict signal), X11 `XGrabKey` (libX11; `BadAccess` on conflict), macOS Carbon `RegisterEventHotKey`, and
**no** supported route on Wayland. When the global chord is registered, the in-app `Ctrl+Shift+Space` must
route to the same Presence activation (the OS consumes the keystroke, so it will not double-fire).

## 6. Orb and Cockpit lifecycle

`app/ui/orb_window.py` `FloatingOrb`: frameless, `WindowStaysOnTopHint`, `WA_ShowWithoutActivating`,
translucent, never takes focus; painted sun with state colours; drag to move; position persisted
(`cockpit_orb_pos`, multi-monitor clamp in `restore_orb_position`); right-click menu; signals `open_cockpit`,
`talk`, `interrupt`, `hide_requested`. `MainWindow._sync_orb()` shows it **only while no Prometheus window is
active** (`orb_should_show`). State comes from `cockpit.state_changed` + `companion.approval`; level from
`companion.audio_level`. Presence evolves this window (persistent option, more states, expandable overlay,
opacity/size/intensity) instead of adding a second orb.

## 7. Approvals

One gate: `prometheus.DANGEROUS_TOOLS` (`_DangerousToolRegistry`, extended by `safety.Policy`
`requires_confirmation` and skills) → worker `confirmation_requested` → `CompanionPage._confirm` → Forge
discipline check (`forge_missions.decide`) → `ApprovalCard` (shows the real action and diff via
`approval.describe`) → `provide_confirmation(bool)`. Auto-approve is a setting, forced off inside missions.
Every outcome is written to the audit log (`safety` `record`, `core.audit_tail`). Arm motion keeps the P5
interlocks (deliberate arm/re-arm on the Robot arm page; `ArmLink` refuses motion without them) — no
conversational path may bypass them. A voice approval must therefore be **another way of answering this same
card**, bound to the exact pending call, not a new approval system.

## 8. Notifications and reminders

`schedule_task` / `list_scheduled` / `cancel_scheduled` tools + the core scheduler mark jobs due; the desktop
polls `core.drain_due()` (`REMINDER_POLL_MS`) and delivers each as a Companion line, a toast + activity-centre
entry (`notify()` → `notifications.add`, kept for the session) and an optional tray balloon
(`show_notifications`). No priorities, quiet hours, aggregation, de-duplication or persistent history exist.
Phase K extends this path.

## 9. Engineering platform

`eng/projects.py` `ProjectStore` (projects, requirements, constraints, assumptions, decisions, revisions,
experiment links, comparisons, reports, proposals, `assess`, `verify_comparisons`), `eng/experiments.py`,
`eng/compare.py`, exposed to the model through the `engineering_lab` tool (catalog/describe/run/experiments/
projects/status/compare …) and to the UI through `app/ui/eng_projects.py`. Validation status is recorded per
model (`docs/VALIDATION.md`); hardware evidence only via HIL records. Presence must call these, never copy them.

## 10. Threading and event-loop constraints

* Qt widgets only on the UI thread; worker threads talk through signals (pattern already used by
  `SpeechBridge`, `PrometheusWorker`, `LocalVoiceThread`).
* PortAudio callbacks run on a real-time audio thread: they must only copy frames into a bounded queue and
  return — no model inference, no Python allocation storms, no locks held by the UI.
* Safest microphone design: **one capture stream** owned by a Presence audio thread; the callback pushes 10–20 ms
  frames into a bounded `queue.Queue`; a single analysis thread pulls frames and runs, depending on state, the
  wake-word spotter, the VAD/endpointer, or the barge-in detector (with the echo canceller fed the exact samples
  the player is sending). Transcription (whisper.cpp, seconds) runs on a separate worker so analysis never
  stalls. State changes cross to Qt through one bridge object with queued signals.
* Shutdown order: stop capture → join analysis thread → stop STT worker → speech service → windows. A failure
  to open the device or load a model must leave Prometheus fully usable (Presence reports ERROR/off).

## 11. Platform support (current)

Windows 10/11 is the primary, CI-tested target (PyInstaller + Inno Setup, install/upgrade/uninstall gates).
Linux runs from source (tests and the self-test run on CI). macOS is untested. Voice output local engine:
Windows and Linux x64 (`RUNTIMES`). Voice input engine: Windows release zip; elsewhere a `whisper-cli` on PATH.

## 12. Wake-word technology evaluation

Measured here on 2026-12-29 with real model files and synthetic speech (three Piper voices × three speeds;
54 utterances containing "Prometheus", 90 decoy sentences including "promise", "Prometheans", "meteor",
"methane", "Prometheum"). Not a real microphone; real rooms add noise and reverberation.

| Option | Licence / cost | "Prometheus" without training? | Windows | Verdict |
|---|---|---|---|---|
| **sherpa-onnx keyword spotter** (zipformer GigaSpeech 3.3 M, int8) | Apache-2.0, free, offline | **Yes** — open-vocabulary: the keyword is given as BPE tokens `▁PRO ME TH E US` | Python wheel for Windows/Linux/macOS (`sherpa-onnx` 1.12.40, the same project as the TTS runtime already used) | **Chosen.** Threshold 0.20 + boost 1.5: **51/54 detected, 0/90 false**; 100 ms of audio processed in 0.17 ms median (5.9 ms p95) on this CPU. Model download 17.6 MB (pinned URL + SHA-256), ~5.5 MB kept. |
| openWakeWord | Apache-2.0 code; pre-trained models CC BY-NC-SA | No — needs a custom model trained per word | Yes | Rejected: custom training pipeline, non-commercial model licence. |
| Picovoice Porcupine | Commercial; account + access key | Custom words through their console | Yes | Rejected: needs an account/key and a licence decision. |
| Vosk grammar-restricted recognition | Apache-2.0 | Yes (grammar) | Yes | Rejected: 40–50 MB model, full ASR cost on every frame, weaker rejection of near-words. |

Voice activity detection: **Silero VAD** (`silero_vad.onnx`, MIT, 0.64 MB, pinned + SHA-256) through the same
`sherpa_onnx.VoiceActivityDetector`, with an energy-based detector as a fallback when the model is not set up.

## 13. Security and privacy risks (and the design answer)

| Risk | Answer |
|---|---|
| Always-on microphone becomes surveillance | Wake detection runs locally; frames live only in a bounded in-memory ring (≈ 2 s) and are dropped; nothing written to disk by default; visible mic indicator on the orb and title bar; one-click mic off; **Private mode** closes the stream. |
| Hiding the orb mistaken for muting | The mic indicator is independent of orb visibility; Settings states it plainly. |
| Random speech approves an action | Voice approval accepts only an explicit phrase *after* the exact action was read out, within an expiry, once (nonce), and never for CRITICAL actions or arm motion. Card fallback always shown. |
| Prompt injection from screen/webpages | Screen text and window titles are passed as untrusted data inside a delimited block; they cannot call tools or approve; the action engine enforces tiers in code. |
| Screen capture leakage | Only on an explicit request, with a visible indicator and a cancel window; image kept in memory for that one request; sent only to a provider the user enabled for images. |
| Cloud data flow surprises | Every cloud provider (Anthropic, neural voice) is off until a key is stored **and** a consent switch is on; status shows "text leaves this PC → <provider>". LOCAL profile never leaves the PC. |
| Key leakage | Keys only in the OS credential store; error messages scrubbed (`providers._clean` pattern). |
| Self-echo triggers barge-in | Reference-based echo canceller + residual-energy gate + debounce; headphones path unaffected. |

## 14. Reuse, refactor, new

**Reuse as is:** `SpeechService` queue/abort (adds a reference tap for echo cancellation), `local_stt.transcribe`,
`download()`/pinned-asset rules, `CredentialStore`, `FloatingOrb` painting + position code, `ApprovalCard` +
worker confirmation, `core.drain_due`, `notify()`, `ProjectStore` and `engineering_lab`, `state_io`.

**Refactor (small, compatible):** `SoundDevicePlayer` gains a fixed block size and a playback tap (what was sent,
when) and an abort timestamp; `orb_should_show` gains an "always" mode; `CompanionPage` gains
`submit_voice(text)` (auto-send path) and `answer_pending(approved)`; the router gains a provider adapter hook
and a profile filter; the in-app `Ctrl+Shift+Space` routes to Presence when the global chord is registered.

**New modules (plain Python, unit-tested):** `app/services/presence/` — `state.py` (authoritative state machine
and transitions), `audio.py` (single capture stream), `wake.py` (sherpa keyword spotter + assets), `vad.py`
(Silero/energy VAD + endpointer), `aec.py` (frequency-domain echo canceller + barge-in detector),
`transcript.py` (completeness checks), `spoken.py` (spoken-reply engine), `hotkey.py` (Windows/X11 global
hotkey), `approvals.py` (conversational approval binding), `actions.py` (risk-tiered desktop actions),
`awareness.py` (active window, explicit capture), `notify.py` (proactive notifications), `service.py`
(orchestrator). Qt side: `app/ui/presence_bridge.py`, Presence settings, orb overlay. Core: Anthropic adapter
module and new keys in `credentials.KNOWN_KEYS`.

## 15. Visual prototype (Phase A deliverable)

The Presence design canvas covers the ten states and every surface the directive lists. Sources and
check screenshots are in `docs/redesign/prototypes/presence/` (see its README). The production work in
Phases B–L follows that prototype; where it has to differ, the difference is recorded in
`PRESENCE_VALIDATION_REPORT.md`.
