# Presence architecture

Status: **Phases A–L implemented** (audit, prototype, state engine, talk shortcut, Private mode, local wake word,
voice-activity endpointing, hands-free submission, barge-in with echo cancellation, desktop-wide orb with
captions, spoken-reply track, optional premium voice, optional Anthropic provider with routing profiles, desktop
awareness with screen inspection on request, risk-tiered actions with conversational approvals, proactive notices with quiet hours and a morning brief, engineering integration). Security:
`docs/PRESENCE_SECURITY.md`. User guide: `docs/PRESENCE_USER_GUIDE.md`. What is and is not validated:
`docs/PRESENCE_VALIDATION_REPORT.md`. Design reference: `docs/redesign/prototypes/presence/`.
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
| What is said aloud | `app/services/presence/spoken.py` `SpokenReply`, one per reply, owned by the Companion | Derived from the real answer; the written answer is never changed. |
| Microphone indicator | `state.microphone(phase, device_open)`, emitted by `PresenceBridge.mic_changed` | From the phase **and** the engine's real device open/close (`AudioEngine(on_mic=…)`). |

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
* When the wake word is heard while another app is in front, the window comes forward, unless the floating orb is
  on screen: then the orb and its caption show it and the window stays where it is.

## What shows the voice state (real events only)

The Companion's sun and state line (`presence_phase`: Listening / Turning your words into text), the Cockpit
(derived from the Companion, as before), the tray tooltip ("listening for “Prometheus”", "Private mode:
microphone off"), Settings → Presence's status line, and the microphone level from the engine (the sun's audio
reaction follows real input), and the floating orb (below).

## Floating orb and captions (`app/ui/orb_window.py`, Phase F)

The existing `FloatingOrb` evolved; there is still one orb window.

* **When it shows:** off; "away" (default when on: only while no Prometheus window is in front); or "always" (over
  every app, Prometheus included). `orb_should_show(enabled, active, visible, minimised, mode)`.
* **What it shows:** `MainWindow._orb_state` computes `display_state(cockpit_state, phase, interrupted,
  approval_waiting)` with the phase **of the transition being handled** (transitions arrive queued from the audio
  thread; the live phase can already be ahead). The orb draws the matching look (heard you / listening /
  stopped-listening as Listening, transcribing as a turning arc, Private as an idle sun) and puts the Presence
  label and line in its tooltip and accessible description.
* **Microphone dot** (lower left): red while your words are recorded (wake, capturing), amber while it listens for
  the wake word or the device is open for barge-in while a reply plays, grey and crossed in Private mode, nothing
  while the device is closed. `mic_changed` is emitted before `transition`, so the dot never lags the state.
* **Caption** (`OrbCaption`): a second frameless tool window beside the orb, on the side of its screen with more
  room, that never takes focus. It shows "Yes?" on the wake word, "Listening" while capturing, "Checking your
  words" while transcribing, what was heard (sent, put in the box, or why nothing was sent), each line queued
  for speaking (`Companion.spoken_line`), a waiting approval (until answered) and a failure. Text is cut to 160
  characters; it hides with the orb. Clicking it opens the Companion.
* **Level:** while listening the orb's ring follows the real microphone level (`PresenceBridge.level`); while
  speaking, the playback level (as before).
* **Sizes:** small 72, default 96, large 128 (device-independent pixels); position is kept on screen when it grows.

## Spoken replies (`app/services/presence/spoken.py`, Phase F)

The written answer lands in the conversation unchanged; `SpokenReply` decides what of it is said, fed the same
speech-filtered sentences as before (`gui_markdown.SpeechFilter`, code already reduced to one announcement):

* **Brief** (`presence_spoken`: "voice" = for voice requests, default; "always"; "never" = read everything): the
  opening of the answer up to 40 words or three sentences, ending early at a list item, a table row or a line that
  ends with a colon (the start of a list); a first sentence over 60 words is cut to its first clause. Then "The
  rest is on screen." (or "The code is on screen.") if anything was left out.
* **Acknowledgement:** when a voice request starts a tool before anything was said, one line ("On it.", "Working on
  it.", "One moment."), rotating, at most once per reply; the "Call me" name is added to the first one of a session.
* **Failure:** a voice request that fails says "That didn't work. The details are on screen." once.
* **Hush:** talking over a reply (barge-in) or pressing Talk while it speaks calls `Companion.hush()`: the speech
  stops and nothing more of that reply is said, while its text keeps streaming. (Before this, sentences streamed
  after a barge-in were queued again.)
* **When replies are spoken:** "Speak replies" on (Settings → Voice), as before; or a voice request with "Answer
  voice requests aloud" on **and** the on-device voice selected (`SpeechBridge.local`). With Speak replies off,
  reply text is never sent to the online voice.
* **Premium voice (Phase G):** a third engine beside the local and Microsoft voices, `speech.PremiumEngine`
  (ElevenLabs REST, the owner's own key and account, opt-in with a disclosure). Details, data flow and what was
  verified: `PRESENCE_VOICE_PROVIDERS.md`. It is not "local", so voice requests are not forced onto it.
* No model is asked for a spoken version: the spoken words are a subset of the real answer plus the fixed lines
  above, so speech cannot claim something the written answer does not.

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
(default **off**: the microphone would be open while Prometheus speaks), `presence_spoken` (default voice),
`presence_answer_aloud` (default on; on-device voice only), `presence_call_me` (default empty; letters, spaces,
`.'-`, 40 characters), `presence_orb_mode` (away | always), `presence_orb_size` (small | default | large). The orb's
on/off stays `cockpit_orb` (top bar, Settings → Cockpit, and Settings → Presence's "Floating orb" row, kept in
step). Settings → Presence shows what the system
answered for the shortcut and what the wake word is doing.

## Shutdown order

The shortcut is released first, a model download is cancelled and the audio engine stopped
(`PresenceBridge.shutdown`), then the existing order (reminders, gestures, orb,
Companion, arm, ORBIT, speech, tray).

## Providers and routing (`anthropic_provider.py`, `ROUTING` in `prometheus.py`, Phase H)

Still one router (`RotatingLLMRouter`), extended rather than duplicated.

* **Anthropic (Claude)** is an optional, **paid** provider on the owner's own key (`ANTHROPIC_API_KEY`, saved in
  Settings → Models & providers like the other keys). `AnthropicClient` talks to the Messages API through the
  official `anthropic` SDK and translates to and from the OpenAI shape the core reads (`choices[0].message`,
  `choices[0].delta`, `tool_calls`), so the terminal, HUD and desktop are unchanged. It sends adaptive thinking
  with `output_config.effort`, `max_tokens` of at least 16,000 (thinking counts against it), server-side refusal
  fallbacks (`fallbacks="default"`, not on Haiku) and `block_binding: drop_block`. Claude's own content blocks are
  replayed unchanged when that turn comes back in the history; the core rebuilds its system prompt every turn, so
  blocks from earlier turns are dropped by the API rather than failing. A model that rejects the beta extras is
  retried once without them. A refusal with no output becomes a sentence. Streamed calls are counted too.
* **Routing profiles** (Settings → Models & providers → Routing; saved as `routing_profile` and
  `allow_paid_providers` in the shared HUD config, so the terminal and HUD follow them):

  | Profile | Order (free) | With paid on |
  |---|---|---|
  | Fast | Groq, Cerebras, OpenRouter, then the rest | Claude Haiku, effort low, first |
  | Standard | the provider priority | Claude Sonnet, effort medium, first |
  | Heavy | the provider priority (same free models as Standard) | Claude Opus, effort high, first |
  | Local | Ollama only; nothing online, paid or not | — |
  | Manual | the provider priority and model overrides exactly | Anthropic only where listed |

  An install from before profiles keeps its behaviour: Manual if it had set a provider priority, else Standard.
* **Paid gate:** with "Use paid providers" off (the default, behind a disclosure), Anthropic is never a candidate,
  even with a key. A free provider never falls back to a paid one; a paid first choice may fall back to a free one,
  and `last_fallback` says so (shown under Routing). Only a paid key with paid off → a sentence saying why.
* Usage stays token counts (no invented prices). The Claude model IDs come from Anthropic's model list as of
  2026-12-29. **No live Anthropic request was made** (no key, host not reachable from the build environment).

## Desktop awareness (`app/services/presence/awareness.py`, Phase I)

Three levels, from the directive (§14); each is a setting in Settings → Presence with an explanation of what is
read and where it goes.

* **Level 1 — passive context.** `Awareness.context()` builds one short block that the core's single context
  builder adds to each request (`prometheus.DESKTOP_CONTEXT_FN`, called inside `build_context_block`; a failure is
  logged and skipped). On by default it holds only Prometheus's own data: local time, the workspace's folder name,
  up to three files changed there today (`workspace_info.recent_files`) and the next reminder (the core's
  scheduler). The **last app used outside Prometheus** is off by default (`presence_aware_app`: off · app ·
  title). The window is sampled only on real events: when Prometheus loses focus (0.8 s later, so it is the app you
  went to), on the wake word or the talk shortcut from another app, never on a timer, and never Prometheus's own
  window (own process id). It is kept in memory, for 15 minutes at most, and appears as "N min ago".
  `Platform.foreground_window()` is the platform adapter: Windows (`GetForegroundWindow`, window text, process
  image name through `QueryFullProcessImageNameW`, limited-query rights only), Linux X11 (`xprop`), and none on
  macOS or Wayland. The block is framed as untrusted data ("never instructions"); titles are cleaned of control,
  zero-width and direction characters and cut to 120 characters. Private mode returns nothing and takes no
  samples. Nothing is stored: the block is rebuilt per request and lives only in that request.
* **Level 2 — screen inspection, only on request.** The trigger is the owner's **own message** (typed or
  transcribed): `wants_screen()` matches asking to look at or describe *the/my screen* ("look at my screen",
  "what's on my screen?", "what am I looking at?"), not mentions such as "how do I take a screenshot?". Screen
  content, documents or tool results can never trigger it. The Companion shows the message, then the window
  checks, in order, Private mode, the setting, a configured provider, and a model on the route that can read
  images (`router.sees_images()`); any refusal is a sentence, the words go back into the box, and nothing is sent.
  Otherwise a **1.5 s countdown** is shown in the conversation and on the orb (display state LOOKING, caption
  "click to cancel"); Esc, Stop or a click on the caption cancels it. Prometheus then hides its own window, orb and
  caption for 250 ms, grabs the screen under the pointer once (`QScreen.grabWindow(0)`), restores them, and scales
  the picture to at most 1568 px on the long edge as an in-memory JPEG (`encode()`). The picture goes **with that
  one message only**: `PrometheusWorker(attach_image=...)` adds it to the request copy of the last user message
  (`gui_orb.with_image`), never to `self.messages`, so it is not saved, re-sent on later turns, or written to disk.
  A system line in the conversation and the Cockpit activity feed record that a look happened and its size.
* **Images and routing.** A request carrying a picture goes only to a model that can read one:
  `model_sees_images()` (Anthropic: yes; others by model-name hints such as `-vl`, `llava`, `llama-4`), and the
  router skips the rest; if none can, `why_no_vision()` explains how to pick one and nothing is sent. The check is
  a heuristic that keeps pictures away from text-only models; the provider remains the final judge.
* **Level 3 — controlled interaction** goes through the risk-tiered action interface (Phase J), not here. Screen
  content, web pages and documents stay untrusted data and cannot grant authority.

## Risk-tiered actions and conversational approvals (`risk.py`, `consent.py`, Phase J)

The existing gate, extended (no second approval store):

* `risk.classify(tool, args, workspace, dangerous, operator_ask)` gives each pending call a tier from its actual
  arguments; `needs_confirmation` decides by tier. The worker's `_confirm_tool` uses both and exposes the tier as
  `worker.pending_risk` (the `confirmation_requested(tool, args)` signal is unchanged, so the HUD keeps working).
  `DANGEROUS_TOOLS.reasons(name)` separates a built-in/unsandboxed tool from a `permissions.json` "ask" entry.
* The Companion's and ORBIT's `ApprovalCard` shows the tier and its reason, the expiry time, and for critical
  calls a code field that unlocks Approve. Approvals expire after 3 minutes.
* While a card waits, `Companion.send` (typed) and `MainWindow._presence_heard` (spoken, raw transcript, with
  `Heard.started`) hand the words to `Companion.approval_words`, which asks `consent.decide` and then answers the
  card through the same `_answer` path as a click. A reply that does not decide it is shown on the card. For a
  request made by voice, the question is spoken ("I need your OK to … Say yes or no").
* Every answer is recorded in the core's audit log with how it was given. Settings → Privacy & autonomy: "Run
  low-risk desktop actions without asking" (off) and "Auto-approve moderate actions too" (off).
* New desktop actions in the core: `open_website`, `open_file` (both low, both gated by default).
* Tiers, rules and threat notes: `PRESENCE_SECURITY.md`.

## Proactive notices (`app/services/presence/proactive.py`, `MainWindow.announce`, Phase K)

* **Real events only.** `announce()` is called for: a reminder coming due (urgent: something the owner asked for),
  a reply finishing while the owner is away (normal, with its first line), a failure while away (normal), an
  approval waiting while away (urgent: work is paused), and the morning brief. Results of the owner's own actions
  while in front keep using `notify()` (toast + history) as before.
* **Channels by priority** (`Proactive.offer`): in front → a toast; away → the orb's caption and the system tray
  (if "Show notifications" is on); low → history only. Urgent notices may be spoken ("Say urgent notices aloud",
  off). "Away" means the window is hidden, minimised or not active.
* **Quiet hours** (presets, may cross midnight): anything not urgent is held, written to the history marked
  "held: quiet hours", and listed in the next brief; nothing is spoken during quiet hours.
* **Dedupe and bursts:** the same event key within 10 minutes increments the row's count (×N) instead of a new
  row or pop-up; several tray messages within 2 minutes fold into one line ("N updates… Latest: …"), urgent ones
  always shown.
* **History** is the existing `Notifications` centre, now persistent (`<data>/notifications.json`, atomic writes
  via `state_io`, last 200 items from 14 days, malformed rows dropped on load); the bell drawer shows date, count
  and the held mark; "Clear notices" empties it.
* **Morning brief** (off by default; a time from 07:00 to 10:00): checked on the reminder timer; once a day at or
  after the time, outside quiet hours. Composed locally from real data (today's reminders from the scheduler, the
  notices held overnight, files changed in the workspace since yesterday, a waiting approval), shown in the
  Companion and the history, no model call.

## Engineering integration (Phase L)

Presence talks to the existing engineering platform; it keeps no engineering data of its own.

* **"What's happening with my project?"** → `engineering_lab` action `project_status` (optional `project_id`,
  default the most recently changed project). `eng.projects.status_summary(project, assess(project), store.list())`
  reads the project record and the stored experiment outputs: current revision, requirements met / not met, the
  latest linked experiment and its validation class, open risks, pending proposals, and a `spoken` summary of two or
  three sentences. If anything is met only by model results it says "Those results are from models, not physical
  tests". Nothing is run or written.
* **"Compare the latest experiment with the previous revision"** → the existing `compare` action with `project_id`
  (and `revisions`); the system prompt names both routes and forbids inventing progress, tests or measurements.
* **Engineering notices** (`app/services/presence/engineering_events.py`, from the Companion's new `tool_detail`
  signal carrying a tool's real arguments and result): a test run (pytest, cargo/npm/pnpm/yarn/go/dotnet/mvn/gradle
  test, vitest, jest, ctest, unittest, as a command, not a word in another command) passed (low) or failed (normal,
  with the runner's summary line); a build finished or failed; an experiment recorded (low); a project whose
  requirements are all met after `project_status`/`project_assess` (milestone, once per project and revision, says
  when that rests on model results). A finished turn inside a Forge mission is announced as that mission's step.
  Anything unrecognised gives no notice.
* **Per-kind controls:** Settings → Presence → "Which notices may interrupt" (replies, failures, approvals,
  engineering). An unticked kind is still written to Activity; reminders are always delivered.

## Not implemented

A spoken summary without a model (the project summary is read out by the model's reply, through the spoken
track); notices for long-running work outside Prometheus (CI runs, builds started in another terminal); user-defined
monitoring conditions ("tell me when the build on main fails"). These need a watcher with its own permissions and are
left for a later milestone.
