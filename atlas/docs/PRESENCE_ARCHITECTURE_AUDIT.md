# ATLAS Presence — architecture audit (Phase A)

**Date:** 2026-12-29 · **Branch:** `claude/prometheus-ai-evaluation-pxqzfr` · **Release audited:** atlas-v1.2.0
(`05c5ea5`, plus documentation commits up to `cd3df77`; no ATLAS code has changed since) · **Working tree:** clean
under `atlas/` · **Directive:** the owner's "ATLAS Co-Pilot — Presence Evolution" (approved in full, 2026-12-29).

This audit records what ATLAS already has, what each Presence requirement can extend, and what is genuinely new. It
was written from the code, not from earlier documents; file references are to `atlas/`. ATLAS shares no code with
Prometheus and none will be imported. Prometheus's own Presence work is used only as experience of what was hard
(echo, wake-word false positives, approval binding), never as a dependency.

ATLAS is a general-purpose co-pilot. Nothing in this programme adds engineering stores, calculations, robotics or
engineering workflows. Where the existing router mentions "engineering" (a routing signal for code-heavy text) it is
left as it is.

## 1. Summary: extend, don't duplicate

| Concern | Exists today | Presence plan |
|---|---|---|
| State authority | Rust core (`atlas-core`) owns data and decisions; the Tauri shell (`src-tauri`) carries out OS work; React renders | Same split. A new `core/src/presence.rs` state machine is the one authority for the voice lifecycle; the window and orb render it |
| Conversation | `engine.rs` turn loop, `conversations.rs`, streamed through a per-turn sink; `cancel_conversation` | Unchanged. A spoken request is an ordinary message (as today) |
| Model router | `providers.rs` (`route_tiered`, modes Auto/Budget/Balanced/Quality/Manual, tiers Fast/Standard/Heavy, step-up warnings) | Extend: add profile names FAST/STANDARD/HEAVY/LOCAL/MANUAL as a view over the existing modes, plus a LOCAL mode (Ollama only). No second router |
| Budgets | `usage.rs` + `UsageSettings`: per request, mission, day, month, daily request count, warn %, ask/block | Reuse as is |
| Credentials | `credentials.rs`: OS store only, no plaintext fallback, never returned to the UI | Reuse for the optional cloud voice key |
| Voice | `core/src/voice/` (whisper.cpp 1.8.2 STT, sherpa-onnx 1.12.40 + Piper TTS, pinned verified downloads); `src/features/voice/` (Web Audio playback, AudioWorklet capture, VoiceRing, Voice check) | Extend: add wake word, voice activity, hands-free submission, barge-in. Keep push-to-talk, review-before-send and the Voice check |
| Global shortcut | `core/src/desktop.rs` validates; `src-tauri/src/presence.rs` registers one "summon" shortcut (off by default, Ctrl+Alt+Space) | Extend that same registrar for the talk shortcut (see §6 conflict) |
| Floating orb | `src-tauri/src/orb.rs` (transparent, always-on-top, draggable window, position saved), `src/orb/`, relay `OrbRelay.tsx` | Evolve: more phases, microphone dot, caption, compact overlay. Still a view with no intelligence |
| Approvals | `approvals.rs`: bound to task step + tool id + action hash, decided once, consumed once, args re-checked | Extend with conversational answers that resolve to the same broker decision |
| Permissions | `policy.rs`: ReadOnly / LocalWrite / Consequential / Destructive, per-category gates | Map to LOW / MODERATE / HIGH / CRITICAL by operation; no second policy |
| Notifications | `desktop.rs`: Atlas's own list (200, de-duplicated, redacted), opt-in system notices, "only when not in front" | Extend with priority, quiet hours, categories, spoken delivery |
| Scheduler | `scheduler.rs`: persistent jobs, exactly-once claim, reminders, "due today", daily briefing | Reuse; the morning brief already exists (`briefing.rs`) |
| Tasks | `todos.rs` (owner's to-dos), `tasks.rs` (tool-run records) | Voice uses the existing planner tools under the existing `permissions.planner` gate |
| Missions | `specialists.rs` (missions as specialist workflows), Mission Control UI | Spoken progress and blockers from the existing mission events |
| Workshop / ORBIT | `workshop.rs`, `src/features/workshop/`, `orbit.rs`, `src/features/orbit/` | Voice can reach them; layouts and data stay where they are |
| Hand tracking | `src/features/workshop/hands/` (consent first, local MediaPipe, off by default) | Untouched |

New modules expected: `core/src/presence.rs` (lifecycle state machine and settings), `core/src/voice/wake.rs`
(wake-word spotter), a voice-activity/endpointing module, a risk-tier mapping in `policy.rs`, a conversational-consent
interpreter next to `approvals.rs`, a TTS provider for the optional cloud voice in `voice/tts.rs`, frontend
`src/features/presence/` (settings area, overlay, approval-by-voice wiring). No new database tables are needed for
the state machine; settings live in the existing settings store (schema change only if a later phase needs one, with
a migration and backup as usual).

## 2. Tauri / Rust architecture

* **Workspace:** `core/` (`atlas-core`, all logic and storage, SQLite via `storage/`, schema 12) and `src-tauri/`
  (`atlas-desktop`: commands, tray/shortcut/notifications in `presence.rs`, the orb window in `orb.rs`, a self-check,
  and `e2e.rs` test hooks compiled only with the `e2e` feature, checked out of release builds by
  `tests/release/no-test-hooks.sh`).
* **Commands:** `src-tauri/src/commands.rs` (1,581 lines) is the only bridge; the window's capabilities
  (`capabilities/default.json`) grant no tray, shortcut or notification plugin access, and an e2e test proves direct
  calls are refused. Presence commands will follow the same pattern: the window asks, the core validates, the shell
  acts.
* **Events:** `events.rs` emits coarse "topic changed" events for refetching; turns stream through a dedicated sink.
  Presence state changes will be a new topic carrying the full state (small payload), so the window and orb never
  infer it.
* **Lifecycle:** single instance (`tauri_plugin_single_instance`, second launch summons the first on Windows and
  macOS); "keep running when the window is closed" hides instead of quitting only while the tray icon is on;
  `CloseRequested` handled in `lib.rs`. Presence must shut its audio down on quit and keep working (or say it is
  paused) while the window is hidden.

## 3. React frontend

React 19 + TypeScript + Vite + Tailwind/shadcn, state in small stores (`src/state/turns.ts`, `ui.ts`, `voice.ts`) and
feature providers (`VoiceProvider`, `PresenceProvider`). Feature folders under `src/features/` (companion, workshop,
orbit, mission-control, tasks, settings, voice, desktop, …). Design tokens in `src/styles/tokens.css` (deep navy
surfaces, cyan accent `#3ccfe6`, teal, semantic ok/warn/err/info; light theme too). The blue neural emblem is
`brand/emblem.svg` / `src/components/Emblem.tsx`; the Workshop visualizer (`circuit.ts`, 13 real-event states) and the
orb (`src/orb/draw.ts`, a Fibonacci sphere of blue/cyan particles) are framework-free so mockups and production draw
with the same code.

## 4. Conversation lifecycle

`engine.rs`: one user message → bounded model/tool loop → verified task record. Each active turn has a
`CancellationToken` (`cancel_conversation`), so a barge-in can cancel generation that is no longer wanted. Context is
prepared by `context.rs` (stable system prompt, bounded history, only approved context). Tool calls go through
`tools/dispatch.rs`, which applies `policy.rs` and the approval broker. Replies stream to the window, where
`SentenceStream` already cuts complete sentences for speech.

## 5. Model router and providers

* **Kinds** (`ai/mod.rs`): Anthropic (own client, `ai/anthropic.rs`), OpenAI, OpenAI-compatible, Ollama, OpenRouter,
  Mistral, Cerebras, Mock (tests only). Configurations in SQLite without secrets; keys in the OS store.
* **Routing** (`providers.rs`): modes Auto (picks a tier from the request), Budget (Fast), Balanced (Standard),
  Quality (Heavy), Manual (the default provider/model). Each tier has an owner-chosen provider and model; if one is
  unusable the router tries the others (Heavy → Standard → Fast, etc.) and marks a **step up** with a warning, or
  refuses with "Never step up automatically". An explicit per-conversation choice always wins.
* **Directive profiles:** FAST = Budget, STANDARD = Balanced, HEAVY = Quality, MANUAL = Manual already exist under
  other names. **LOCAL is new** (Ollama/compatible local endpoints only; never a cloud provider). Auto stays. Plan:
  rename in the UI, keep the stored values (no migration), add `Local`.
* **Model identifiers** must be re-verified against current official documentation in Phase H before any default
  changes (the existing tests use `claude-opus-5-5` and `gpt-4.1` as configured examples; nothing is silently
  changed).
* **Paid providers have never run live from CI** (recorded in `KNOWN_ISSUES.md`); that remains true until the owner
  tests with their keys.

## 6. Voice today

| Part | Where | Notes for Presence |
|---|---|---|
| STT | `voice/stt.rs`: whisper.cpp CLI through the Forge runner, single-flight, 0.3–120 s | Push-to-talk only. Hands-free needs endpointing (VAD) in front of it. Latency **not yet measured on real hardware** (open item) |
| TTS | `voice/tts.rs`: sherpa-onnx 1.12.40 CLI per sentence, temporary WAV | A process per sentence; first-sentence latency must be measured before tuning (owner rule: no latency tuning without a Voice check report) |
| Capture | `audioEngine.ts` + `voice-capture.worklet.js`: `getUserMedia` with `echoCancellation`, `noiseSuppression` and `autoGainControl` already requested, AudioWorklet, 16 kHz, in memory, released on stop | In WebView2 (Chromium) that echo cancellation is WebRTC's, which can cancel audio played by the same page — ATLAS's Web Audio playback is — a strong candidate for barge-in on Windows, **unmeasured** so far because capture never runs while ATLAS speaks. WebKitGTK's support must be checked |
| Playback | Web Audio sentence queue, one ahead; stop discards the queue and kills synthesis | Barge-in hooks here |
| Ring | `VoiceRing.tsx` (WebGL2, 8 states, real analyser) | Keep |
| Voice check | `VoiceCheck.tsx`, `checkReport.ts`, `VOICE_HARDWARE_VALIDATION.md` | The owner's rule makes this the gate for any voice default or latency change |
| Shortcut | Ctrl/⌘+Shift+Space = push-to-talk **inside the window** | See conflict below |

**Shortcut conflict.** The directive's default global talk shortcut is Ctrl+Shift+Space. Today that combination is
ATLAS's in-window push-to-talk, and `desktop.rs` *refuses* it as a global summon shortcut (to avoid capturing it
twice). Resolution proposed: one talk action, registered globally when the owner enables it (then it works from any
app and in the window alike), and the separate summon shortcut stays as it is (Ctrl+Alt+Space). The reservation rule
in `desktop.rs` changes from "refused" to "this is the talk shortcut". No shortcut is ever registered without being
turned on.

## 7. Wake-word technology evaluation

| Option | Windows | Rust / Tauri | Model | Licence | Maintenance | Verdict |
|---|---|---|---|---|---|---|
| **sherpa-onnx keyword spotter** (zipformer, open vocabulary; "ATLAS" written as tokens, no training) | Prebuilt, CPU | Official crate `sherpa-onnx` (k2-fsa, Apache-2.0; 2.0.4 on crates.io 2026-12-09, also 1.13.x) or the C API | gigaspeech 3.3M int8, about 18 MB with VAD | Apache-2.0 | Active | **Candidate 1.** Same family ATLAS already ships for TTS. Prometheus measured this spotter on synthetic speech (analysis per 100 ms block: median well under 1 ms) — a different product, but evidence the model is light |
| openWakeWord | Via ONNX Runtime (`ort` crate) | Possible | Needs a trained "atlas" model (none published) | Apache-2.0 code; model licences vary | Moderately active | Rejected for now: would need training data and a custom model |
| Porcupine (Picovoice) | Yes | Yes | Custom keyword made in their console | Proprietary, needs an AccessKey and account | Commercial | Rejected: account and licence terms, cloud console |
| Whisper in a loop | Yes | Already present | 75 MB+ | MIT | — | Rejected: continuous transcription is heavy and is the "continuous recording" the directive forbids |
| Web Speech API | Varies | In the web view | Cloud on most platforms | — | — | Rejected: sends audio to a cloud service |

Open questions for Phase C (to be answered by a spike, not assumed):
1. Whether the sherpa-onnx 2.x crate's keyword spotter works with the pinned 1.12.40 model files and on Windows
   runners; ATLAS pinned TTS to 1.x because 2.0 dropped espeak-ng, which does not affect keyword spotting.
2. **Where wake-word audio is captured.** Rust (`cpal`, WASAPI shared mode; survives a hidden or closed window) versus
   the web view (existing AudioWorklet; simpler, browser AEC). Leaning: monitoring in Rust so it does not depend on
   the window, active capture kept in the existing web-view path so the Voice check, device choice and AEC remain;
   the microphone indicator reflects both. Two capture streams in WASAPI shared mode are allowed, but must be tested.
3. Model download: pinned and SHA-256 checked through `voice/download.rs`, like every other voice file; nothing
   bundled.

## 8. Floating orb

`src-tauri/src/orb.rs`: label `orb`, transparent, always-on-top, draggable, position saved in workshop settings
(`OrbPosition`), off by default. Phases today: idle, listening, thinking, speaking, approval, offline. The window
derives the phase from real events (`activity.ts`) and relays it through `orb_set_state` (with real audio level ~15×/s
while audible, heartbeat every 5 s so the orb can show the main window has stopped). The orb's own commands can only
open the main window, hide the orb and save its position. Presence adds phases (wake, interrupted, working, error,
private), a microphone indicator, a caption and an expandable compact overlay — still with no intelligence of its
own. Not yet verified on Windows or macOS by a person (Workshop README).

Approval currently uses amber (`#fbbf24`, the existing warning colour). That is a semantic status colour shared with
the rest of the UI, not a brand colour; ATLAS's identity remains blue and gold is not introduced.

## 9. Workshop, ORBIT, tasks, scheduler, missions

* **Workshop** (`workshop.rs`, `src/features/workshop/`): cards from real records around the visualizer; layouts in
  `atlas_meta`; read-only previews; approvals only in the existing card.
* **ORBIT** (`orbit.rs`, 1,192 lines; `src/features/orbit/`): spatial sessions linked to projects.
* **To-dos** (`todos.rs`): deadlines, priorities, subtasks, recurrence, reminders, history; planner tools gated by
  `permissions.planner` (allowed by default for add/edit/complete, deleting always asks).
* **Scheduler** (`scheduler.rs`): persistent, exactly-once jobs raising notifications (reminders, due today) and
  preparing the daily briefing; no job runs a tool or spends money.
* **Briefing** (`briefing.rs`): built only from real data; says so when there is no calendar.
* **Missions** (`specialists.rs`, Mission Control): specialist workflows with bounded steps, budgets and approvals;
  restart reconciliation marks interrupted steps `uncertain`.

## 10. Approvals and execution safeguards

`approvals.rs` binds each approval to one task step, one tool id and one action hash; decided once, consumed once,
and consumption fails if tool or arguments differ. `policy.rs` decides Allow/Ask/Deny from the permission class (and
offline mode); Destructive is always denied; Consequential always asks. `trust.rs` and the audit log record decisions.
Conversational approval will be an **input method for the existing broker**, not a new authority: a spoken or typed
answer is interpreted, bound to the pending approval's id and action hash, and turned into the same decide call the
card makes. Proposed tier mapping (by operation, Phase J):

| Tier | Existing class | Examples | Policy |
|---|---|---|---|
| LOW | ReadOnly (local) | open an app, file or website, search, read accessible content | may run without asking when the owner allows it |
| MODERATE | LocalWrite | organise files, new documents, task edits, reversible settings | existing gates (`local_write`, `planner`) |
| HIGH | Consequential | overwrite, install, important data, external changes | always a fresh, action-specific approval |
| CRITICAL | Destructive | delete, security changes, irreversible, financial | denied today; stays denied unless the owner decides otherwise, then with a typed confirmation, never by voice |

## 11. Persistence, settings and credentials

SQLite (`storage/`, schema 12, migrations with a pre-upgrade backup when the schema changes); settings validated in
`settings.rs` and saved through `settings_update`; workshop layouts in `atlas_meta`; secrets only in the OS credential
store, never in SQLite, logs or prompts. Presence settings will be a new section of the existing settings struct with
`#[serde(default)]` so older settings files load unchanged.

## 12. Windows runtime constraints

* WebView2 (Chromium): `getUserMedia` needs the system microphone permission; Windows shows its own microphone
  indicator; `setSinkId` works (output device choice).
* Global shortcuts work on Windows; the real-key press from another app has **not** been tested by a person.
* Tray and system notifications are verified only on CI machines without a visible desktop.
* WebKitGTK (Linux): global shortcut only on X11; tray needs AppIndicator. macOS: built, never tested by a person.
* Releases: NSIS + MSI, unsigned (known issue).

## 13. Hand tracking permissions

Experimental, off by default, consent screen first, local MediaPipe with a hash-pinned model downloaded on request,
the camera closes on Stop, leaving the Workshop or hiding the window; gestures limited to spatial manipulation.
Presence does not touch it; the Privacy page will list it beside the microphone and screen controls.

## 14. Tests and release pipeline

* Rust: 282 tests (`cargo test --workspace`), plus an ignored OS-keyring test run on CI.
* Vitest: 26 files, about 156 cases; typecheck and lint (0 warnings).
* E2E (`tests/e2e/`, tauri-driver, Linux under Xvfb and Windows): 28 + 1 restart test, with stand-in microphone and
  test-only hooks.
* CI: `atlas.yml` on every push under `atlas/` (Linux, Windows, macOS build + checks; e2e), `atlas-voice-engines.yml`
  (real engine downloads and benchmarks, manual), `atlas-release.yml` + `atlas-install-gates.yml` +
  `atlas-install-test.yml` (installer, fresh install, upgrade from the previous release with data checks, uninstall).
  Releases need the owner's go-ahead for this programme; no version change or tag will be made.

## 15. Risks recorded now

1. Wake word and active capture competing for the microphone on Windows (two streams) — test early in Phase C.
2. Echo: the browser echo cancellation ATLAS already requests is promising but unmeasured during playback; Linux may need a Rust AEC
   (e.g. the `aec3` crate) — decide with measurements in Phase E.
3. Per-sentence TTS process start-up may dominate time-to-first-word — measure with the Voice check before changing
   anything (owner rule).
4. A hidden main window may throttle the web view; Presence must not rely on it for wake-word monitoring.
5. None of this can be validated with a real microphone and speakers from CI; every report will say so.

## 16. Phase plan (directive §22), as applied to ATLAS

A audit + prototype (this) · B `presence.rs` state machine + talk shortcut + Private mode · C wake word (spike, then
implementation) · D endpointing + hands-free submission (keeps review mode) · E barge-in with echo handling · F orb
phases, caption, overlay, spoken-reply style · G optional cloud voice (consent, key in the OS store, local fallback) ·
H profiles incl. LOCAL, budgets surfaced · I desktop awareness levels 1–2 · J risk tiers + conversational approval ·
K proactive notices on the existing list and scheduler · L voice into Workshop, ORBIT, to-dos, missions and files.
