# ATLAS Presence — architecture

Status: **Phases B–D implemented** (state engine, talk shortcut, Private mode; the local wake word
“ATLAS”; voice modes and automatic sending). Phases E–L are not implemented;
their plan is in [`PRESENCE_ARCHITECTURE_AUDIT.md`](PRESENCE_ARCHITECTURE_AUDIT.md) §16. Visual direction:
[`presence/README.md`](presence/README.md).

ATLAS Presence is how ATLAS listens, speaks and shows what it is doing. ATLAS is a general co-pilot. Presence
adds no engineering features, no second conversation history, memory store, router, task database or
approval system. It reuses the existing ones.

## Who owns what

| Layer | Owns | Files |
|---|---|---|
| Core (`atlas_core`) | The Presence state, its transitions and their history; Private mode (saved in settings, enforced); validating both shortcuts; the wake word: the keyword spotter, refusals, cooldown, counts | `core/src/presence.rs`, `core/src/wake.rs`, `core/src/voice/kws.rs`, `core/src/app.rs` (`presence_*`), `core/src/settings.rs`, `core/src/desktop.rs` |
| Shell (Tauri) | Registering the talk shortcut next to the summon shortcut; the tray's Talk, wake-word and Private mode items; the `presence_*` and `wake_*` commands | `src-tauri/src/presence.rs`, `src-tauri/src/lib.rs`, `src-tauri/src/commands.rs` |
| Window (React) | Capturing audio only after the core said yes; sending wake-word audio while the core allows it; reporting playback and errors; showing the state and the wake-word indicator | `src/state/voice.ts`, `src/features/presence/*` (`wakeMonitor.ts`, `WakeBridge.tsx`, `WakeSettings.tsx`) |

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

## Wake word “ATLAS” (phase C)

**What the owner sees.** Settings → Presence → Wake word: a switch (off by default), the model download
(16.8 MB, Apache-2.0), sensitivity (low / balanced / high), the pause after a wake (1–5 s; the core accepts
0.5–10 s), a one-line state that says honestly whether it is listening and why not, and diagnostics. While the
wake word is on, an ear in the side rail (floating top-right when the rail is hidden) shows whether the
microphone is open for it; one click turns the wake word off and closes the microphone. The tray has a
“Listen for “ATLAS”” check item. Saying “ATLAS” and a request starts a recording without a click; it ends
after a second of quiet; what happens to the request then depends on the voice mode (next section).

**Detection.** The sherpa-onnx keyword spotter (`sherpa-onnx-kws-zipformer-gigaspeech-3.3M-2024-01-01`,
int8, Apache-2.0), with “ATLAS” written as the model's own BPE tokens (`▁AT LA S`, checked against
`tokens.txt` before loading) — no training, no account. The model is a catalog artifact
(`wake-kws-zipformer-gigaspeech-3.3m`): pinned GitHub release URL, SHA-256 and size, unpacked through the same
verified path as every voice file. It runs on the sherpa-onnx 1.12.40 engine ATLAS already installs for speech
output: the core loads that engine's C API (`sherpa-onnx-c-api` and ONNX Runtime from its `lib/` folder) in
process with `libloading`. On Windows the libraries are loaded with the DLL's own folder and the system
folders as the only search paths (never the current directory). No new native dependency is bundled.

**Where the audio comes from.** The window captures (the same `getUserMedia` stream type, device choice and
echo cancellation as talking; the existing capture worklet) and sends 100 ms blocks of 16 kHz audio to
`wake_feed` as raw bytes. This revises the audit's leaning (§7, question 2: monitor in Rust with `cpal`): the
web-view path needs no new native audio dependency, uses the owner's chosen device and the browser's echo
cancellation, can be tested end to end with the stand-in microphone, and avoids two capture stacks fighting
for one device. The cost is risk 4 of the audit: it depends on the window's web view running. The window stays
alive in the tray, and audio capture runs on the audio thread, but **monitoring while the window is hidden
has not been verified on Windows** (see below). The decision is reversible: `wake_feed` takes audio from
anywhere.

**Who decides.** The core: `wake_feed` refuses audio while the wake word is off or Private mode is on
(`permission_denied`), and refuses anything that is not 16 kHz, whole 16-bit samples, at most one second per
call. It runs the spotter on a blocking thread, then: a detection inside the cooldown is ignored and counted;
one while ATLAS is speaking (or just interrupted) is ignored and counted — talking over ATLAS is phase E; one
while the microphone is already capturing is ignored and counted; otherwise Presence moves to
`wake_detected` (a wake the window never follows up goes stale after 5 s). The spotter is released when the
wake word is turned off, Private mode turns on, the sensitivity changes, or voice files are removed (a loaded
library cannot be deleted on Windows); the next block loads it again if allowed. Turning the wake word on or
off is audited (`desktop.permission_changed`, `wake_word`), and so is resetting the counts.

**The four kinds of microphone use stay distinct:** wake monitoring (the ear; audio analysed in memory, kept
for at most one second as pre-roll, never stored), active capture (“Microphone on”; the request), speech
processing (transcribing) and playback (speaking). After a wake, the window hands what it heard since the
detection to the recording (pre-roll), so the first words of the request are not lost while the recording
starts; the keyword itself is not handed over, and a leading “Atlas” in the transcript is removed.

**End of speech after a wake** (window, `WAKE_ENDPOINT` in `src/state/voice.ts`): speech is the recording's
RMS level above 0.02; the recording stops after 1.0 s below it once speech was heard, and is cancelled after
4 s without speech (reported to the core as `wake_outcome(false)`, a likely false wake). These values are a
first setting for wake-started recordings only; push-to-talk is unchanged. They have not been tuned with a
Voice check report on the owner's hardware.

**Sensitivity presets** (`core/src/voice/kws.rs`; threshold / score): low 0.10 / 1.0, balanced 0.10 / 1.25
(default), high 0.05 / 1.5. Chosen from a synthetic evaluation (`scripts/wake_eval.py`;
`docs/presence/wake_eval_2026-12-29.json`): three Piper voices × three speeds, 54 requests starting with
“ATLAS”, 135 near-miss decoys (6.2 min) and 3.7 min of ordinary speech, with light noise.

| Preset | Detected | Decoy false wakes | Ordinary-speech false wakes |
|---|---|---|---|
| low (0.10 / 1.0) | 41 / 54 | 0 / 135 | 0 |
| balanced (0.10 / 1.25) | 45 / 54 | 2 / 135 (“At last…”, “Battle us…”) | 0 |
| high (0.05 / 1.5) | 47 / 54 | 4 / 135 | 0 |

Processing per 100 ms of audio on the Linux container: median about 0.2 ms, 95th percentile 6–10 ms.
Synthetic voices are not people in rooms: real detection and false-wake rates must come from the owner's
diagnostics.

**Diagnostics** (Settings → Presence, refreshed every 3 s): wakes; wakes followed by a request or by silence;
ignored (cooldown, speaking, already listening); audio checked; processing time per 100 ms (median and 95th
percentile over the last 600 blocks); the spotter's share of one CPU core; last wake; which detector is
loaded. Counts live in memory and reset when ATLAS restarts.

**Latency.** The target is a wake indication within 300 ms. The parts measured so far: audio is sent in
100 ms blocks, and the spotter needs a median 0.15 ms and a 95th percentile under 10 ms per block (Linux,
real engine). The spotter fires once the keyword has ended. The end-to-end time from the end of “ATLAS” to the
ear and ring changing (IPC, the window's event, the screen) has **not** been measured on the owner's hardware;
it is the next measurement for the Voice check.

**Test builds.** The core's stand-in spotter (`FixtureKws`, test builds only) treats an 880 Hz tone that
dominates for 300 ms as the keyword; the stand-in microphone is silent until the e2e suite sounds that tone
(`window.__atlasWakeTone`, defined only when the core reports stand-in engines). The model must still be
installed through the verified download path (from a local test server).

## Voice modes and automatic sending (phase D)

**What the owner sees.** Settings → Presence starts with “How you talk to ATLAS”, four choices that apply at
once; the same choice is in a small menu beside the microphone in every conversation, and under “Voice mode”
in the tray (Private mode stays its own tray item).

| Mode | Starts | Ends | Then |
|---|---|---|---|
| Hands-free | “ATLAS” (or the microphone / talk shortcut) | by itself after a second of quiet | sent; the reply is read aloud when a voice is installed, even if “Read replies aloud” is off |
| Push-to-talk | the microphone or the talk shortcut; the wake word does not listen | pressing again | sent |
| Review before sending (default) | the microphone, the talk shortcut, or “ATLAS” if the wake word is on | pressing again (by itself after “ATLAS”) | waits in the message box, as before modes existed |
| Private | — | — | the microphone is off everywhere (Private mode) |

**Who decides.** The mode is a setting the core owns (`presence.mode`, saved, validated, audited as
`presence.mode_changed`). Private is kept separately (`presence.private`), so leaving Private returns to the
mode chosen before it. Choosing Hands-free turns the wake word on (that is what the mode means; the change is
audited like any wake-word change). In Push-to-talk the core refuses wake-word audio and releases the spotter,
whatever the window sends. Settings written before modes existed are migrated once when loaded: one that
sent automatically (`voice.auto_send`) becomes Push-to-talk, which is what it did; every other one keeps
reviewing. `voice.auto_send` is kept equal to “the mode sends automatically” so an older ATLAS reading the
same settings behaves alike; Settings → Voice now points to the modes instead of having its own switch.

**Never sending an incomplete or corrupted transcript.** The core checks every recording before and after
recognition (`core/src/voice/speech.rs`):

* *Before:* a voice-activity check on 20 ms frames. The speech threshold is three times the background
  level (its 10th percentile), kept between 0.008 and 0.03 RMS so a recording that is speech from start to end
  still counts. Runs shorter than 100 ms (clicks) are not speech. A recording with no speech is **not given to
  the recogniser** (Whisper invents “Thank you.” from silence) and the window says it heard nothing.
* *After:* after a wake, a leading “Atlas” is removed by the core (it was in the window in phase C). Then a
  request is **in doubt**, with the reason, when: the text has control or replacement characters; the
  recording ended while speech was still going on (the last 60 ms); there was less than 0.3 s of speech; the
  whole text is one of the phrases recognisers produce from noise (“Thank you.”, “Thanks for watching!”, “you”…)
  and there was under 2 s of speech; the same word repeats four times or a 2–4-word phrase three times in a
  row; or there are more words than about six a second of speech could hold.
* A request in doubt is **never sent unread** in any mode: it waits in the message box and ATLAS says why
  (“Not sent: the recording ended while you were still speaking”). In Review the doubt changes nothing, as
  everything waits anyway. A request recognised while a reply is still running also waits in the box.

**End of speech** (window, `Endpointer` in `src/state/voice.ts`), for recordings without a button to release
(after a wake, and every Hands-free recording): the threshold is learned from the first 300 ms (three times
the background level, between 0.02 and 0.06 RMS; the acknowledgement tone plays in that moment); the
recording ends 1 s after speech falls below it, and is cancelled if there is no speech within 4 s. Push-to-talk
and Review recordings end only when the owner presses again. These values are first settings, not tuned with
a Voice check report on the owner's hardware.

**Acknowledgement.** A wake is answered with a quiet two-note tone (660 then 880 Hz, 80 ms each, at the set
volume, generated in the window; no sound file), on by default, switchable in Settings → Presence while in
Hands-free. The ring and the ear show listening either way.

**Partial transcription** is not offered: the recogniser (whisper.cpp, run per recording) returns the text
when the recording ends. The window shows “Understanding what you said” meanwhile. Streaming recognition
would need a different engine; it is recorded as a possible later change, not claimed.

**Recognition stays separate from model routing**: speech recognition runs on this computer through the
voice engines; the transcript then goes through the same conversation pipeline as typed text.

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

Wake word (phase C):

* Rust: `core/src/voice/kws.rs` unit tests (presets ordered; the stand-in hears only its tone, once per tone;
  the vocabulary check names a missing token); `core/tests/wake.rs` (off by default; refused when off and in
  Private mode; the model and engine required, through the verified download path; malformed audio
  refused; removal releases the spotter; one wake moves Presence and listening may follow; cooldown, speaking
  and busy detections ignored and counted; outcomes counted; settings validated; old settings files load).
* **Real engine, Linux (this container)**: `real_wake_word_hears_atlas_in_synthesised_speech` with the catalog's
  sherpa-onnx 1.12.40 Linux engine and the real model, through `wake_feed`: 9/10 synthesised requests woke
  it (alba, lessac), 0/8 ordinary sentences and 0/6 near-miss decoys did; median 0.15 ms and 95th percentile
  9.6 ms per 100 ms block; about 2.4 % of one core (`docs/presence/wake_real_engine_linux_2026-12-29.json`).
  The same test runs on Windows and Ubuntu runners in `atlas-voice-engines.yml`. **Windows runner** (real
  engine and model, loaded through `LoadLibraryExW` from the engine's folder): 8/10 woke it, 0/8 ordinary and
  0/6 decoys did; median 0.10 ms and 95th percentile 8.2 ms per 100 ms block; about 2.3 % of one core
  (`docs/presence/wake_real_engine_windows_2026-12-29.json`, run 52583279076).
* Frontend: the monitor sends whole 100 ms blocks one request at a time, hands over the audio after a wake
  and stops, stops when the core refuses; when the window should monitor; the honest state line; the
  indicator turns the wake word off; settings (off by default, cannot be turned on while Private, verified
  download); a wake-started recording ends after the pause, keeps only the request, and silence is
  cancelled and counted.
* End-to-end (Linux, WebKitWebDriver, stand-in engines): off by default and no audio accepted; turned on, it
  says the model is missing; the model through the verified download; the ear shows listening and audio
  reaches the core; the test keyword wakes ATLAS, Presence records `wake_detected` then listening, the
  recording ends by itself and the request waits in the message box, unsent; counts and timings shown;
  Private mode refuses wake audio and releases the spotter; one click on the ear turns it off.
* **Not verified**: a real microphone and a real voice saying “ATLAS” on the owner's PC; the Windows
  runtime with the real engine inside the app (the Windows CI runner proves the engine loads and detects in
  the core, not WebView2 capture); monitoring while the window is hidden in the tray (WebView2 may throttle a
  hidden page); the end-to-end wake latency; false-wake rates in a real room, with music or a TV.

Voice modes (phase D):

* Rust: `core/src/voice/speech.rs` (silence and room noise have no speech; speech is measured over noise,
  clicks are not speech, a cut-off ending is seen, all-speech recordings still count; complete requests are
  not doubted; noise phrases, too little speech, repetition loops, too many words, garbled text and cut-off
  recordings are, with a reason); `stt::strip_wake_word`; `core/tests/voice.rs` (silence is not given to the
  recogniser; speech measured, not doubted); `core/tests/wake.rs` (Push-to-talk keeps the wake word from
  listening and the core refuses its audio; Hands-free and Review let it listen; `auto_send` follows the mode;
  mode changes audited in order; old settings migrate, a saved mode is never overwritten).
* Frontend: the mode decides whether a request is sent; a doubtful one never is; “only the wake word” is
  reported; Hands-free recordings end by themselves and are not counted as false wakes; the end-of-speech
  threshold follows the room and is capped; choosing a mode is one save (Hands-free turns the wake word on,
  Private keeps the mode, Push-to-talk keeps the wake word setting); the picker and the menu.
* End-to-end (Linux, stand-in engines): Push-to-talk chosen beside the microphone sends when stopped; stopped
  while the stand-in is still speaking, the request waits in the box with the reason and is not sent; Push-to-
  talk keeps the wake word from listening; Hands-free chosen in Settings turns the wake word on; “ATLAS” is
  answered with the tone, the recording ends by itself, the request is sent and the reply is read aloud with
  “Read replies aloud” off; Private and back to Review from the menu.
* **Not verified**: real speech through a real microphone in Hands-free or Push-to-talk; the doubt rules and
  the end-of-speech values on real voices and rooms (the rules were tested on synthetic signals); the tray's
  Voice mode items on Windows hardware; whether the acknowledgement tone leaks into the recording through the
  speakers on the owner's PC.

