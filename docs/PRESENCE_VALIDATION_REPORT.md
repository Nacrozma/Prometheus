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
| Real models end to end (real spotter + Silero VAD + engine, synthetic speech) | `test_real_models_end_to_end` (opt-in locally) and `diagnostics --ci-check` | Linux container: pass; Windows CI: pass (below) |
| **Windows CI** (run 52502388442, commit f23d52f): real model download and checks, real Silero VAD, real whisper.cpp, Alba voice | `diagnostics --ci-check` on the Windows runner | 2/6 renditions woke and were recorded; **both transcribed exactly** ("What is the weather like in Paris tomorrow?"). Wake → listening 0.08–0.10 ms; end of speech → text 3.0 s (whisper.cpp on the runner's CPU); analysis per 100 ms block median 0.21–0.48 ms, p95 7–8 ms; 0 blocks dropped |
| Windows suite and packaged build (same run) | tests-windows, build-and-verify | 1039 passed, 6 skipped (none of them the `RegisterHotKey` test, which therefore ran and passed); packaged self-test: Presence ok, sherpa-onnx runtime loads in the frozen app, shortcut backend "windows" |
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

## Phase E — barge-in (talking over a reply)

All synthetic: Piper speech played through simulated rooms (random impulse responses, direct path 5–60 ms,
reverberation time 0.2–0.5 s, a compressing loudspeaker model, -60 dBFS noise) into the real `AudioEngine` analysis
step on an audio clock. Latency is measured from the interrupting voice's onset to the moment the engine stops the
speech; it includes the 60 ms block. "Person +0 dB" means as loud at the microphone as Prometheus's echo.

| Check | Where | Result |
|---|---|---|
| Unit tests: reference timeline and gaps, streaming resampler (22.05 kHz in 512-sample chunks, -57 dB error), canceller convergence, no barge-in on the reply alone (6 rooms × learned/first reply), interruptions stop it and start capturing (6 rooms), barge-in off never interrupts, wake word not checked while speaking, the player's tap / 20 ms blocks / stop timing | `tests/test_presence_voice.py` | pass |
| Real window: player tap and stop wired; an interruption shows "Stopped speaking. Listening" and the status-bar reason | `tests/test_presence.py` window tests | pass |
| **Windows-style path**: Alba replies handed over at 22.05 kHz in 512-sample chunks (as the player's tap does), one earlier reply first, interruption "Wait, stop. What about Friday?" — 50 fresh renditions | `diagnostics.run_barge_in`, Linux container | false stops on the reply alone **1/50**; interruptions detected 147/150; latency, person +0 dB: median **115 ms**, p95 **158 ms**; +6 dB: median 97 ms, p95 142 ms; -6 dB: median 132 ms, p95 1.2 s |
| **16 random rooms**, Alba replies, Ryan interruptions, two loudspeaker compression levels, room already learned | scratch evaluation, Linux container | false stops 0/32; detected 96/96; latency +0 dB median 127 ms, p95 285 ms; +6 dB median 123 ms, p95 277 ms; -6 dB median 280 ms, p95 636 ms |
| First reply of a session (room not learned yet) | same | 0/32 false stops; interruptions in the first 4 s of playback are **not** detected (by design: the canceller is still learning; the shortcut works) |
| Echo reduced by the canceller (learned room) | same | 23–28 dB overall |
| Analysis cost with the canceller | same | median 0.5–0.6 ms, p95 0.6–1.0 ms per 60 ms block |
| Desktop self-test: the canceller learns a simulated echo path | `python -m app --self-test` | Linux: 24.6 dB, ok; packaged Windows build (run 52508847362): 24.6 dB, ok |
| **Windows CI** (run 52508847362, commit a2a6f66): `diagnostics --ci-check` barge-in step on the Windows runner, Alba replies through the simulated room into the real engine | Windows runner CPU | reply alone: no stop, echo reduced 25.4 dB; talked over: stopped **162 ms** after the voice's onset, capturing; analysis per 60 ms block median 0.43 ms, p95 0.47–0.84 ms. Same run: suite 1047 passed, 6 skipped; wake-word end to end 4/6 woke, 4 transcribed exactly |

Found and fixed while measuring: the reference was first read 50 ms early (non-causal: nothing was cancelled);
each player chunk was resampled on its own (the reference drifted); the end of one reply was cancelled as a ghost
echo from the next one's first words; leftover echo from fricatives and from the fading end of a reply looked like
a person (now decided in the voice band, with a capped echo-reduction estimate and a residual floor).

Not measured: how long a real output device keeps playing after the stop (`SoundDevicePlayer.last_stop_ms` records
it on real hardware; CI has no speakers), real rooms and loudspeakers, a person's voice, laptop microphones with
automatic gain or the system's own echo cancellation, headphones.

## Measurements summary (median / p95)

| What | Target (directive) | Measured | Where |
|---|---|---|---|
| Wake word → listening indication | < 300 ms | 0.06–0.10 ms after detection (stream already open) | Linux container and Windows CI, synthetic speech |
| Wake-word analysis per 100 ms block | — | median 0.17–0.8 ms, p95 6–10 ms | Linux container; Windows CI median 0.21–0.48 ms, p95 7–8 ms |
| Talk shortcut → callback | — | median 0.27 ms (0.25–0.33) | Xvfb |
| Barge-in: voice onset → speech stopped | < 250 ms | median 115 ms, p95 158 ms (+0 dB, 150 interruptions); one Windows CI run: 162 ms | simulated rooms, Linux container / Windows runner |
| Orb state update: state signal → orb repainted | < 100 ms | median 0.43 ms, p95 0.51 ms, max 3.5 ms (300 changes) | offscreen Qt, Linux container (`tools/presence_measure.py orb`) |
| End of speech → text (whisper.cpp) | — | 3.0 s | Windows CI runner CPU, synthetic speech |
| Reply's first sentence → its audio ready (Piper, Alba) | — | median 136 ms, p95 185 ms (20 replies, 3 threads) | Linux container (`tools/presence_measure.py speech`) |
| End of utterance → first spoken audio | 1.5 s (fast responses) | **not measured end to end**: recognition (3.0 s on the CI CPU) + the model's first sentence (provider-dependent, no provider reachable here) + 0.14 s voice. With whisper.cpp on a CPU like the CI runner's, the 1.5 s target is **not** met; a faster recogniser or GPU would be needed | — |
| Idle desktop app | — | 210 MB resident, 4.8 % of one core over 30 s, window open, wake word off | Linux container (`tools/presence_measure.py idle`) |
| False wakes | — | not measured on real audio (hours of real room audio needed) | — |

## Phase L — engineering integration

`tests/test_presence_engineering.py` (8 tests, pass): test runs passing (low, with "12 passed") and failing
(normal, with the runner's summary for pytest, npm/jest and cargo), builds finished/failed, nothing for other
commands, for a runner name inside another command (`echo pytest-like`, `grep -r make`), for errors, refusals or
odd input; the Forge mission named in the notice; experiments recorded only when really recorded; milestones only
when every active requirement is met, saying when that rests on model results; a quieted kind goes to history only
while reminders still come through; `project_status` from a real project store (no projects → says so; a project
with a revision, a measurable requirement and an open risk → "Bracket, revision V1: 0 of 1 requirements met", "1
open risk"; the most recently changed project when no id is given); `status_summary` names unmet requirements, the
latest linked experiment and its validation class, pending proposals, and "not physical tests".
Real-window test (offscreen and Xvfb, pass): a failing pytest result from the Companion's signal becomes "Tests
failed" with its summary; `ls` gives nothing; unticking Engineering stores the setting and a failed build still lands
in Activity.

Not verified: a real model choosing `project_status` / `compare` from a spoken question, and the reply spoken through
real speakers; Forge missions running real test suites on a real project.

## Phase K — proactive notices

`tests/test_presence_proactive.py` (11 tests, pass): quiet ranges across midnight; channels in front (toast) and
away (tray + caption); low = history only; the tray setting; quiet hours hold everything but urgent and never speak;
urgent speaks only with the setting; repeats merge within 10 minutes and not after; bursts fold into one tray line
while urgent still shows; brief once a day at or after its time and not in quiet hours; brief content only from the
data given (today's reminders only, held notices, changed files, waiting approval; "No reminders today." when
empty); the persistent history (counts, held flag, unread, clear, 14-day cut-off, malformed rows dropped).
Real-window test (offscreen and Xvfb, pass): a due reminder announced once and its repeat counted ×2 as urgent, the
history file on disk, the brief shown once and not twice, the Settings rows. Screenshot:
`docs/screenshots/presence/activity_notices.png`.

Not verified: Windows tray balloons and focus detection on a real desktop, a full night of quiet hours, speech of
urgent notices through real speakers.

## Phase J — risk tiers, conversational approvals, desktop actions

`tests/test_presence_actions.py` (66 tests, pass): 16 destructive shell commands are critical, 6 ordinary ones high;
file tiers (new → moderate, overwrite → high, append → moderate, `.github`/`.env`/requirements → high), other tools,
hardware prefixes critical; the confirmation matrix (high and critical ask under every setting); 25 reply phrasings;
decisions: plain yes/no, binding to exact arguments, single use, expiry, stale speech, blanket, ambiguous,
unrelated, high needs "approve", critical never approved by words; the worker's gate per tier with and without
auto-approve and the low-risk setting; `open_website` refuses 8 non-http forms; `open_file` refuses programs,
scripts, shortcuts, `.env`, paths outside the workspace; the model sees both tools; `risk.py` is protected from
the file tools. Real-window test (offscreen and Xvfb, pass): tier badge on the card, typed "yes" approves a
moderate card, replay ignored, "yes" re-asked on a high card, stale spoken "approve" rejected, fresh spoken
"approve" accepted, critical card locked until the code is typed and not approved by voice, "yes to all"
approves nothing, expiry denies, audit lines for card, typed and voice answers and the expiry. Screenshots:
`docs/screenshots/presence/approval_high_reask.png`, `approval_critical.png`.

Not verified: a real model choosing these tools, a spoken approval with real speech recognition (the window test
feeds the transcript), opening a site or file on a real Windows desktop.

## Phase I — desktop awareness, screen inspection on request

`tests/test_presence_awareness.py` (25 tests, pass): what counts as asking to look (7 phrasings) and what does not
(6, including "how do I take a screenshot?"); cleaning of control and direction characters; the default context
holds only Prometheus data and does not even ask the OS for the window; app and title levels; the 15-minute
freshness; Prometheus's own window is never sampled; Private mode returns nothing and stops sampling; a hostile
window title stays inside the framed data block, cleaned and cut; the core's context builder includes the block
and survives its failure; a picture skips text-only models, is refused with an explanation when none can read it,
and goes to Claude's tier model with paid on; `encode()` scales to 1568 px and writes nothing to disk; the platform
adapter answers or says none. `tests/test_gui_worker.py`: the picture rides on every request of that turn (tool
loop included) and never enters the saved history. Real-window test (`tests/test_presence.py`, offscreen and
under Xvfb, pass): the context block in the running app; refusal with no seeing model (words back in the box,
nothing sent); countdown, then the look with Prometheus's window hidden and restored (2400×1200 stand-in grab →
1568×784 JPEG sent with the message); cancel with Stop (nothing taken after the countdown); Private mode refusal;
an ordinary message about screenshots is sent normally without a look; the Settings rows. Screenshots:
`docs/screenshots/presence/settings_awareness.png`, `companion_look_sent.png`.

Not verified: the Windows foreground-window adapter on a real desktop (its ctypes calls run only on Windows CI's
headless session, where the foreground window may be none), a real screen grab on Windows or multi-monitor
setups, and any real vision model answering about a picture (no provider reachable from this environment).

## Phase H — optional Anthropic provider, routing profiles

`tests/test_anthropic_provider.py` (18 tests, pass) with a stand-in SDK client: message/tool translation (tool
calls ↔ tool_use/tool_result, images, mid-conversation system notes, merged turns), request parameters (effort,
adaptive thinking with `drop_block`, fallbacks off on Haiku, `max_tokens` floor), Claude's blocks replayed
unchanged, retry without beta extras, streamed chunks read by the core's own `_consume_stream`, refusal sentence,
usage counted; routing: paid never planned while off, profile order and Claude tier, no free→paid fallback,
paid→free fallback reported, Manual only where listed, explanations when nothing is eligible, config validation.
Settings → Models & providers screenshot (`docs/screenshots/presence/settings_routing.png`). **No real Anthropic
request was made** (no key; host not reachable here); the beta extras and model IDs follow the SDK docs and are
unverified live.

Windows run 52515494587 (commit 84eab4a, Phase H): build, install, packaged self-test and the Windows test job
all green.

Windows run 52513045471 (commit ad6f8d9, Phase G): build, install, packaged self-test green; the test job failed
once — `test_presence` wrote its window script in the system code page (cp1252), and an em dash added in Phase F
broke the UTF-8 read. Fixed by writing the script as UTF-8 (Phase H commit). The Phase F run (52511713560) was
cancelled when the G run started, so that run is the first Windows check of F's code.

## Phase G — optional premium voice

Unit and Qt tests with a stand-in HTTPS opener (`tests/test_speech_premium.py`, 17 tests, pass): the documented
request, PCM decoding, speed clamping, nothing sent without agreement/key/valid voice, error sentences without the
key, fallback to the local voice, credential-store handling, the Settings → Voice panel. **No real ElevenLabs call
was made** (host not reachable from the build environment, no key); latency and audio quality are unmeasured.
Details: `PRESENCE_VOICE_PROVIDERS.md`.

## Phase F — floating orb, captions, spoken replies

| Check | Where | Result |
|---|---|---|
| Spoken track: brief opening within 40 words / 3 sentences, stops at a list, table or colon line, long first sentence cut to a clause, "The rest is on screen." only when something was left out, code said once, typed requests read in full by default, "never" reads everything, acknowledgement once per reply and rotating, name once per session, failure line, silence after barge-in, whole (non-streamed) replies, name cleaning | `tests/test_presence_spoken.py` | pass (15 tests) |
| Orb: Presence states (heard you, transcribing, speaking), microphone dot drawn only while open (pixel check for each state), sizes 72/96/128 kept on screen, "always" vs "away" | same (offscreen Qt) | pass |
| Caption: beside the orb on the roomier side (both sides), 160-character cut, hidden with the orb, not shown while the orb is hidden | same | pass |
| Real window: Settings → Presence "Floating orb: Always" shows the orb over the main window and keeps the top-bar button in step; size → large; a hands-free request shows Listening + red dot + "LISTENING" caption, then Transcribing, then "YOU: “…”"; the dot goes off when the device closes; a spoken line shows as a caption; Private → crossed dot; "Call me" cleaned; Off hides it | `tests/test_presence.py` window tests (offscreen and Xvfb) | pass |
| Real window: voice request spoken briefly with the on-device voice when Speak replies is off; **not** spoken with the online voice; nothing more said after a barge-in | same | pass |
| Screenshots at 1440×900 | Xvfb, `docs/screenshots/presence/` | orb listening / speaking (with caption) / approval, Settings → Presence. Under Xvfb (no compositor) the orb's transparent corners render black; on Windows they are composited. |

Found and fixed while building it: `SpeechBridge.speak` had no `force` argument (the new forced path would have
failed at the first voice request); sentences streamed after a barge-in were spoken again (Phase E gap); the
orb read the live phase instead of the event's (it showed "listening" during transcribing when transcription was
fast); the microphone dot lagged one step (it was emitted after the transition); the Settings row for "Interrupt
by talking" clipped its description (row height was computed from the label's stale width).

Not checked: the orb and caption on a real Windows desktop (DWM composition, multiple monitors, scaling), how
the spoken track sounds with real answers from a model.

## Phase A — wake-word engine evaluation (synthetic)

sherpa-onnx keyword spotter (zipformer gigaspeech 3.3M, int8), 3 Piper voices × 3 speeds, 6 positive phrases and
10 decoys (54 positives, 90 negatives): 51/54 detected, 0/90 false triggers at threshold 0.20, score 1.5.
Processing per 100 ms of audio: median 0.17 ms, p95 about 5.8 ms (Linux container CPU). Synthetic speech only; real
voices, accents, rooms and background noise are not covered by this.

## Not yet validated

Physical Windows desktop, real microphone and speakers (the engine has only been fed recorded audio; on the CI
machines there is no microphone), a person's voice, false wakes over hours of real audio, end-of-speech to text
with whisper.cpp on real hardware (CI measures it on synthetic speech), barge-in with real echo and real
loudspeakers (only simulated rooms so far), CPU and memory over a long session (only a 30 s idle sample), any
cloud voice or model provider (not reachable from this environment), the end-to-end time from the end of a
spoken question to the first spoken word, Windows tray balloons and focus detection, opening a site or file from a
conversational approval on a real Windows desktop, a real model choosing engineering tools from a spoken question.
