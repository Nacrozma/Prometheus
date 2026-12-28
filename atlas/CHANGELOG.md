# Changelog

## 1.2.0 — 2026-12-28

The Spatial AI Workshop, honest routing and safe restart recovery. Release notes: `docs/releases/ATLAS_1.2.0.md`.

### Added
- **Spatial AI Workshop** (new page in the Projects group).
  - Real project records, tasks, missions, ORBIT sessions and workspace files appear as cards around a live
    neural visualiser.
  - Cards can be dragged, zoomed, grouped and put aside (undoable). Layouts are saved per canvas, and files
    never move.
  - Read-only previews: text, PDF and DOCX text, images (not SVG), and STL/OBJ/GLB in 3D with rotate, zoom
    and reset.
  - An activity panel built from existing tasks and missions. Approvals stay in the existing approval card.
  - Doc: `docs/workshop/README.md`.
- **Floating orb** (off by default): a small always-on-top window showing ATLAS's real state, including the
  live audio level. Click to open ATLAS, drag to move.
- **Experimental webcam hand tracking** (off by default; asks before the camera turns on). Local MediaPipe
  Hand Landmarker, a hash-pinned model downloaded on request, nothing recorded or sent. Gestures only move,
  scale, rotate and put aside cards.
- Settings → Workshop & orb.
- **Restart recovery without replay.** A step that was running when ATLAS closed is now marked *uncertain* (its
  task *recoverable*) instead of *cancelled*.
  - Mission Control offers a read-only check: for `files.create` and `docs.draft` it compares the workspace with
    the exact approved action; other tools report unknown.
  - You then record what happened. Writes, sends and publications are never re-run.
  - Schema 12 adds one column (additive).
- Settings → Model routing → *Never step up automatically* (`routing.block_step_up`, default off).

### Changed
- **Routing never steps up to a costlier tier silently.** If the selected tier is unusable and a higher one is used,
  the conversation shows a warning naming both tiers, the model, the provider and the reason, and the live reply is
  marked *stepped up*.
- CSP: `script-src` adds `'wasm-unsafe-eval'` (WebAssembly only), `connect-src` adds `'self'`, and `img-src`
  adds `blob:`. Reasons are in `docs/SECURITY.md`.

### Fixed
- Windows: the orb window is created off the command thread (creating a window in a synchronous command
  deadlocks WebView2), with the same WebView2 options as the main window.
- The 8 ORBIT hook-dependency lint warnings.
- Linux: when the navigation rail overflowed (short windows), WebKitGTK's scrollbar took every click on the rail's
  scrolling icons; the scroll area now spans the rail's full width.

## 1.1.0 — 2026-12-03

Neural Genesis: a new introduction and a 2.7 s everyday start-up. Release notes: `docs/releases/ATLAS_1.1.0.md`.

### Added
- Neural Genesis introduction (synapses → neural core → ATLAS → dedication → welcome), canvas-rendered, with a
  reduced-motion still version; the dedication and welcome never overlap.
- Everyday start-up (2.7 s, no words) and Settings → Desktop → Start-up animation (`desktop.startup_animation`,
  default on; never with reduced motion or a hidden start).

### Fixed
- Linux: stopping a Forge command used `kill -KILL -<pgid>`, which procps-ng 4.0.4 can turn into `kill(-1)`; it now
  uses `killpg` on the command's own group (regression test added). Cause of the Ubuntu CI failures since November.
- The navigation rail fits the default window without scrolling.

### Removed
- The 0.3.0 globe introduction and its star canvas (`Starfield.tsx`).

## 1.0.0 — 2026-12-01

Projects become persistent workspaces that Atlas resumes from, ORBIT works inside projects, approval cards say
what will happen, the app is organised into ten sections, and every release now passes automated install,
upgrade and uninstall checks. Full list: `docs/ATLAS_1_0_CHANGELOG.md`; release notes: `docs/releases/ATLAS_1.0.0.md`.

### Added
- Project workspaces: brief, goals, requirements, milestones, decisions, notes, blockers and references with
  history; a project page with progress, activity and a rule-based suggested next step (schema 11).
- Project records in every conversation of that project (bounded, labelled, audited; can be turned off).
- Tools `project.overview` and `project.record` (Atlas records as itself; ask-first switch).
- ORBIT sessions in projects; Milestones and Decisions panels from real records.
- Approval cards: reversibility and what approving or declining does, from the tool's permission class.
- Command Centre: ten navigation sections; active projects on Home.
- `--self-check <report.json>`; release gates (fresh install, upgrade from the previous release, uninstall).

### Changed
- Project and full exports include project records (project export format 2).
- The release workflow refuses to touch an existing release (it used to re-upload with `--clobber`) and checks
  that the tag matches the app version.

### Fixed
- A shared select control always filled the row, ignoring the width it was given (ORBIT's header took two rows).

## 0.7.0 — 2026-11-20

0.6.0 was prepared but **never published**: its Windows release build failed because two ORBIT source files
(`OrbitSpace.tsx` and `orbitSpace.ts`) differed only in letter case, which Windows treats as the same file. 0.7.0
contains everything listed under 0.6.0 below, the fix, and the following.

### Fixed
- The ORBIT logic module is now `orbitUniverse.ts`; a new test fails if any two source files differ only in case.
- A Forge engine test waited only 10 s for a turn that runs Python's unit tests twice; on a cold Windows runner that
  could time out. The wait is now 60 s (assertions unchanged).

### Added
- **ORBIT core, closer to the reference design**: a dense **particle torus** around the voice ring (turns with the real
  state, swells with the real microphone or playback level, hidden behind the core) and a slowly turning **geodesic
  wireframe shell**; orbital rings now sit outside the torus.
- **Curved connections** that bow away from the core, leave from the torus rim and carry their light pulses along the
  curve (still only for real relationships).
- **Chamfered holographic panels** with a line icon and an accent per panel (electric blue / cyan; Ideas violet; risks
  amber) and **real actions**: Ideas — *Compare ideas* (a real message to Atlas) and *+ Add* (a plan edit); Project
  brief — *Edit brief* (a plan edit); Files — *+ Share*.
- Core plan edits `add_idea`, `remove_idea` (never guesses between several matches) and `set_brief`; "add idea: …"
  and "remove idea …" work by voice or typing.
- **Immersive ORBIT heads-up layer**: status chip, *Projects / ‹project›* over a curved stage track (click or keys to
  go to a stage), environment menu, *Conversation* (slides the conversation in), visual settings, Exit, *Talk* with a
  message field, and a caption of the latest real line.

## 0.6.0 — 2026-11-20 (not published; included in 0.7.0)

### Fixed
- **ORBIT no longer freezes when a session is open.** In 0.5.0 the ORBIT page subscribed to conversation state in a
  way that made it re-render endlessly as soon as a session existed; it now reads the stored state directly. Found by
  the new ORBIT visual harness.

### Added
- **The ORBIT universe** — Atlas's ORBIT becomes a living electric-blue command environment around Atlas's own voice
  ring: a layered core (tilted orbital rings, energy mesh, particles, arcs, shield, an audio ring that follows the real
  microphone or playback level), a deep-navy atmosphere with a hexagonal grid and parallax, and holographic panels
  (Project brief, Ideas, Files, Project plan, Next steps, Live activity, Structure, Operations, Approvals, Research,
  Open questions, Assumptions and risks) that assemble from the core and can be dragged, resized, collapsed, expanded
  and hidden. Lines join only real relationships, with light travelling along them.
- **Project journey**: Overview → Ideas → Plan → Design → Build → Review → Complete from the real session; *Mark
  reviewed* and *Mark complete* are checked by the core.
- **Four environments**: Command, Design, Operations, Intelligence; the chosen one and the panel layout are saved in
  the session (`set_layout`, at most 16 KB, checked by the core).
- **Plans carry a brief and ideas**, streamed into their panels while Atlas's reply arrives.
- **Entry sequence** (long the first time, short afterwards, skippable), **visual settings** (intensity, particles,
  depth, camera, cinematic entry, energy effects, sounds, volume) and **optional synthesised sounds** (off by default,
  never over Atlas's speech). Reduced motion turns all motion off.
- `Files` shows the files you have shared with Atlas; *+* shares another.

## 0.5.0 — 2026-11-19

### Added
- **ORBIT** (new rail entry, Ctrl+Shift+O): talk with Atlas and watch the plan form as orbits around the voice
  ring. Plans are versioned (who changed what and why; compare, restore, undo), editable by voice, typing or
  dragging, and stay drafts until you approve them. An approved plan becomes a workflow of steps (Atlas works on
  it, Atlas researches it, add to Tasks, you do it) under per-mission autonomy (Approval-first, Balanced,
  Advanced); tool approvals still go through the Approvals dock every time. Continuous conversation or
  push-to-talk with Atlas's own on-device voice; an outline view as an alternative to the orbit view; immersive
  mode. Steps interrupted by closing Atlas are paused, never repeated. Rules live in the core (schema 10).
- **Tasks** (new Tasks page): deadlines with optional times, priorities, categories, steps, repeats
  (daily, weekdays, weekly, monthly, yearly), postpone, search, Today / This week / Later / No date /
  Done views, and a history on every task.
  - **Plain-language entry:** "Call the dentist friday 9am !high #health", "Gym every monday",
    "in 3 days", "next friday". The line is shown as it will be understood before it is saved. Dates are
    understood on this computer, without a model.
  - **From a conversation:** "Remind me to … tomorrow at 8" adds a real task. Adding, changing and
    completing follow a new "task list" permission (allowed by default; can be set to ask). Deleting a
    task always asks.
- **Reminders and a scheduler** (Settings → Reminders & schedule):
  - A reminder arrives at its time, in Atlas's notification list and as an in-app toast with **Done**
    and **Snooze 10 min**; as a system notification too if allowed.
  - Optional "due today" notices for dated tasks without a reminder.
  - Every job is delivered exactly once, also across restarts and crashes.
  - Reminders that fall due while Atlas is closed are reported once, together, not as a burst.
  - **Global pause** for everything Atlas does on its own.
  - A history of what was scheduled, delivered, missed or cancelled.
- **Command Center** (Home): today's date, a written briefing, today's priorities (overdue first) with a
  tick to complete each, what's coming up this week and today's reminders, active missions, recent
  conversations, what you finished in the last 7 days, approvals waiting, and system status. Built only
  from Atlas's own data; it says plainly that no calendar is connected. **Customize** chooses which
  parts Home shows.
- **Daily briefing** (Settings → Reminders & schedule): off by default; once on, a short summary arrives
  as a notification at the time you choose, with switches for overdue tasks, this week's deadlines,
  missions and recent progress. Respects the global pause; a briefing more than two hours late is
  skipped. "Read aloud" on Home when voice is set up.
- **Focus Mode:** start a session from Home or from a task (15, 25, 50, 90 minutes or your own length,
  5–240), optionally on one task or with a label. While it runs a slim bar shows what you are on and
  the time left. Reminders, replies, mission updates and the briefing wait (listed in the bell, marked
  "waiting for Focus to end", with no toast or system notification); **approvals and failures always
  come through**. When the session ends, on time or stopped, one summary says how long you focused and
  what waited. One session at a time.
- **Trust Center** (new page): what Atlas did, what it sent and where, and what it may do, built only from
  what Atlas recorded on this computer. A summary of the week (activity, what left the computer, problems,
  what is running now); running and waiting work (replies, approvals, scheduler, Vault processing,
  missions, Forge); where your messages go for each provider, local or cloud, with tokens as the provider
  reported them and cost as an estimate; every permission the core enforces with a working control
  (approval gates, offline mode, memory and Vault switches, the global pause, notifications, shortcut,
  voice, each provider, each granted folder, siblings, integrations); and a searchable activity timeline in
  plain sentences, filtered by area, by "left this computer" or by problems, loaded 40 at a time. Export the
  record to a file, or clear it (the clearing itself is recorded). Records never hold the text of messages,
  documents or memories, or any key.
- **Memory that stays accurate:** every memory says who worded it and when you last confirmed it, which
  conversation it came from, and keeps a history of corrections. Facts not confirmed for a year (notes:
  six months) are marked for review and Atlas says they may be out of date; mark a memory outdated, replace
  it with a newer version (the old one stays visible, marked replaced), confirm it, or restore it. Saving
  something Atlas already remembers is refused; a memory that may conflict with one you have is shown before
  you save it, and in Atlas's own suggestions, which can replace the older one. Outdated and replaced
  memories are never used. You can switch off Atlas's memory suggestions; Atlas never saves anything on its
  own.
- **Knowledge Vault** (new page): import text, Markdown, PDF and Word documents into a personal library
  or a project's library. Atlas keeps its own copy and reads it on this computer; originals are never
  changed. Documents are checked by their content (not just the name), processed in the background with
  progress, cancel and retry, and only shown as Indexed when extraction really succeeded. Scanned PDFs
  without a text layer and password-protected PDFs are refused with that reason (no OCR yet).
  - **Search** every word or an exact "phrase", by library and type; matches highlighted; each result
    opens the document at that passage, with its PDF page or section heading.
  - **Answers from your documents, with citations:** in a conversation Atlas looks up the few relevant
    passages (personal library plus that conversation's project only), answers from them and cites them
    as [S1], [S2]. Under the reply, each source opens the exact passage; a citation that matches no
    passage Atlas was given is flagged as unsupported. Citations survive restarts.
  - **Local-only:** optionally, passages are never sent to a model that does not run on this computer;
    Atlas says when it held them back.
  - Document text is treated as evidence, never as instructions; a document cannot grant permissions or
    trigger actions. Re-index when the original changes (Atlas notices), move between libraries, remove
    (original kept). A `vault.search` tool lets Atlas search when you ask it to find something.
- **While you were away:** after 30 minutes or more with Atlas closed, Home shows a recap built from
  what Atlas recorded (reminders delivered or missed, notices, tasks finished, mission updates,
  approvals waiting). Runs that were interrupted when Atlas closed are listed with **Open**; nothing is
  resumed by itself. Dismiss hides it until the next time away.

- **Specialists** (new page): a team of eight focused specialists Atlas can bring in: Researcher,
  Planner, Writer, Data Analyst, Document Analyst, Project Coordinator, Security Reviewer (read-only) and
  Engineer (Forge, every edit asks first).
  - **Missions:** start one specialist or a team (Research then a report; a plan checked against your
    projects; a code change with a security review; your documents then outside research). Steps run in
    order and each builds on the earlier results. Progress, results (summary, findings, evidence,
    recommendations, warnings, disagreements, proposed actions), model, local or cloud, tokens and
    estimated cost per step. Cancel stops the running specialist at once.
  - **In conversations** Atlas consults a specialist when focused work helps, and presents what it found in
    its own voice. Simple questions stay with Atlas.
  - **Safety:** specialists use the same permissions, approvals, offline mode and budgets as Atlas, see only
    the tools on their list and only the context they need (memories, documents, tasks only when declared),
    cannot approve anything themselves, and every step is in the Trust Center (without content). Each
    specialist, or all of them, can be switched off.
  - Missions running when Atlas closes are marked interrupted at the next start, never resumed.
- **Personality depth:** Atlas adapts within your chosen style: evidence first when debugging, structure
  when planning, shorter when casual, careful on sensitive topics, the one thing to do first when urgent.
  Your explicit instructions win. Identity and safety rules never change with the preset. Replies meant
  to be read aloud keep the same character with shorter sentences.
- Schema 9 (additive): specialist missions, steps and switches.

### Changed
- Permissions are decided from the settings as they are when an action runs, and again after an approval
  arrives: a permission turned off while an approval was waiting still stops the action.
- Memories sent with a message are bounded by count and length, never repeated, and labelled with who
  worded them and whether they may be out of date; the message itself always takes precedence.
- Database schema 8 (memory lifecycle and history; structured activity records). The database is copied to
  `atlas.pre-v8.bak` before upgrading; memories, documents and existing activity are kept (tested).
- Database schema 7 (Knowledge Vault: documents, passages, full-text index, sources per answer). The
  database is copied to `atlas.pre-v7.bak` before upgrading; every earlier schema upgrades with its data
  kept (tested).
- Database schema 6 (Focus sessions; notifications can be held). Upgrades from every earlier schema
  keep settings and notifications; an interrupted upgrade rolls back to schema 5 and is retried on the
  next start (tested).

### Fixed (found while verifying Focus Mode, before release)
- A notification raised during a Focus session could freeze Atlas: the notification centre asked for
  the database lock it was already holding. The check now runs on the same connection, under the same
  lock as the write, so a session cannot end between the check and the write either.
- A Focus session that ran out while Atlas was closed reported the whole time Atlas was closed as
  focus time. It now ends at its planned end.
- Releasing held notifications is one transaction, so the summary counts exactly what was released.
- The recap: a second time away before reading the first recap extends it instead of replacing it; an
  unreadable stored time means no recap (never "everything"); a clock set back no longer stops the
  "last active" mark from moving.
- The test-only "time away" stand-in is compiled only into the automated-test build. A unit test
  fails if any test command loses that gate, and CI checks each compiled production binary for the
  test-only commands.
- The Focus bar countdown showed too much time left for its first second (it kept the clock from when
  the bar was first mounted). It now starts at the session's real length.
- The Focus bar could squeeze the task title to nothing (it was laid out in half the window) and sat
  over the page header. It is now a strip at the top of the page column that never covers content.
- The Focus summary and the recap said "Reminder" without naming the task; they now say
  "Reminder: <task>".
- Database schema 5 (tasks, scheduled jobs; notifications accept new kinds). The database is copied to
  `atlas.pre-v5.bak` before upgrading. All existing data is kept (tested).
- Toast descriptions use a higher-contrast colour (accessibility audit).

## 0.4.2 — 2026-11-11 (released: atlas-v0.4.2)

Desktop presence and a guided voice setup. Voice accuracy, playback tuning and the default recognition
model are **unchanged**: they wait for results from a real microphone and speakers.

### Added
- **Tray icon** with Open, Talk and Quit. Optional "keep running when the window is closed".
- **Global shortcut** to bring Atlas forward from anywhere (off by default; Ctrl+Alt+Space once on;
  changeable). Unsafe or system combinations are refused, a conflict with another app is reported, and
  only one shortcut is ever registered.
- **Notifications:** a bell with Atlas's own list (approvals, replies finished while you were away,
  mission updates, failures), and optional system notifications with per-kind switches. System
  notifications are off until you turn them on, and use generic wording unless you allow details.
- **Guided voice setup** (Settings → Voice → Guided setup): downloads with sizes and progress, choosing
  speakers and microphone, and a test of each.
- **The voice ring in the introduction.** It surrounds the globe. When a voice is already set up, Atlas
  speaks its welcome and the ring moves with that sound; otherwise it rests silently.
- Settings → Desktop, with the limits of your system stated plainly.
- A second launch returns to the running Atlas (Windows, macOS).

### Security
- The core decides whether a notification may reach the system; the window cannot call the tray,
  shortcut or notification plugins directly.
- Secrets are redacted from notifications. Turning on anything that reaches outside the window is
  written to the audit log.

### Not tested by a person yet
- A real notification on a real desktop, pressing the shortcut from another app, and the tray icon.
- macOS desktop presence. Linux: no global shortcut on Wayland; tray depends on the desktop.

## 0.4.1 — 2026-11-10 (released: atlas-v0.4.1)

Voice groundwork for testing on real hardware. **A real microphone and real speakers have still not
been tested by anyone**; the Voice check below is how the owner does that
(docs/VOICE_HARDWARE_VALIDATION.md).

### Added
- **Voice check** (Settings → Voice): tests your real speakers and microphone and records what Atlas
  measured.
  - Speakers: time to first sound, and what you heard.
  - Microphone: read a set sentence under chosen conditions; shows what was recognised, the share of
    words right, speech length, recognition time and input level.
  - **Copy report** gives the results with the PC, devices and models. No audio is kept or sent.
- **Output device choice** (Settings → Voice → Play through), where the system lets apps choose
  (Windows). If the chosen device disappears, Atlas falls back to the system default.

### Changed
- **Microphone capture uses an audio worklet**, replacing the deprecated ScriptProcessor. The old path
  remains only as a fallback for web views without worklet support. End-to-end tests confirm the
  worklet is what runs on Windows (WebView2) and Linux (WebKitGTK).
- Microphone and speaker ids are validated in the core.

### Not changed
- The default recognition model stays "base" until real measurements exist.

## 0.4.0 — 2026-11-09 (released: atlas-v0.4.0)

### Added
- **Voice, entirely on this computer:** no speech service, no API key; works offline once the files
  are downloaded.
  - **Speech output:** sherpa-onnx 1.12.40 running Piper voices (pinned to 1.x: 2.0 removed the espeak-ng phonemizer Piper voices need).
    - Alba (UK English, CC BY 4.0) is the default. Lessac (also a light version), Ryan and Kareem
      (Arabic) are optional.
    - Replies are read aloud as they stream, a sentence at a time; code and tables are announced, not
      read.
    - Speed, volume, pause, stop, replay and mute.
  - **Speech recognition:** whisper.cpp 1.8.2 with Whisper tiny, base (the starting recommendation),
    small or large-v3 turbo.
    - Push-to-talk (microphone button or Ctrl/⌘+Shift+Space); Esc cancels.
    - The transcript lands in the message box to edit, or is sent automatically if you choose.
  - **The electric-blue voice ring:** an original circular waveform driven by the real playback or
    microphone signal, with idle, listening, processing, speaking, paused, interrupted, error and
    offline states. It is still under reduced motion and has a static fallback.
  - **Settings → Voice:**
    - downloads with sizes and licences shown first, real progress, cancel, checksum verification and
      Verify/Remove;
    - microphone choice and test;
    - a hardware report with a model recommendation;
    - an on-device benchmark;
    - privacy commitments.
  - **The Voice page** is now the voice hub. A "Speak" action is added to replies.
- **Security:** downloads only from a pinned list with publisher checksums. Unpacking is contained (no
  `..`, absolute paths or links). Engines run as separate processes without a shell. Temporary audio
  is deleted after each call. Nothing is logged, nothing goes to Prometheus, and offline mode blocks
  downloads.

## 0.3.0 — 2026-11-08

### Added
- **First-launch introduction:**
  - A deep-navy universe, ambient stars and the Atlas globe, then the creator's dedication and Atlas's
    first words.
  - Plays once, including once after upgrading from 0.2.x.
  - Skip or Esc at any moment; replay from Settings → About.
  - A still version under reduced motion.
  - Works offline and never blocks startup.
  - Details: `docs/ATLAS_FIRST_LAUNCH_EXPERIENCE.md`.
- **Personality presets:**
  - Professional, Friendly, Analytical, Concise, Detailed, Creative and Custom, in Settings → Companion
    and onboarding.
  - Presets set tone, length and initiative; adjusting those by hand makes the personality Custom.
- **Custom instructions:**
  - Up to 2000 characters, refused if they look like a key.
  - Only Atlas's own model receives them, below its safety rules. They are never sent to Prometheus.
- **Regenerate:**
  - Replaces the last text reply in place (Ctrl/⌘+Shift+Enter), or tries again after a failed request.
  - A reply that used tools is never regenerated, so no action can repeat; "Ask again" is offered instead.
- **Copy conversation** as Markdown from the conversation menu.
- **Esc stops** a running reply.

### Fixed (Phase 7 acceptance testing; see `docs/phase7/`)
- **Critical:** sibling missions could read or change Prometheus's private files and memory.
  * The fix is in `sibling_adapter.py`: an allowlist of tools plus a per-mission workspace.
  * Update the adapter on the Prometheus side.
- A mission whose sibling became unreachable stayed "running". It is now paused with a reason, and its
  status is checked read-only on reconnect.
- Forge test runs could report stale results right after an edit (Python bytecode cache).
- Routing could pick a model its vendor has shut down. Prices now show each model's availability.
- On Windows, the adapter crashed with `--pair` when its output was redirected (code-page encoding).

## 0.2.0 — 2026-11-07

### Added
- **Atlas Forge:** engineering on a project folder you choose.
  - Explorer, session, file, diff, terminal, tests, git and changes panels.
  - Architect, Builder, Debugger and Reconstructor disciplines, each with its own tools.
  - Edits, writes, commands and commits are approved one at a time and show the real diff or argv.
  - Commands run without a shell, with a policy for model requests, time limits, process-tree kill and
    scrubbed credentials.
  - Every change is snapshotted and can be reverted while the file is unchanged.
- **Providers:** OpenRouter, Mistral and Cerebras, each with its own key placeholder.
- **Model routing:** Fast / Standard / Heavy tiers with Auto, Budget, Balanced, Quality and Manual modes.
- **Pricing:** a schedule that keeps verified rates, unverified seed rates and your own prices apart.
- **Budgets:** per request, mission, day and month, with a warning threshold and stop or ask-first.
- **Prometheus sibling link (Sibling Protocol v1):**
  - The minimal Prometheus-side adapter (`sibling_adapter.py`) listens on loopback only.
  - Pairing uses a one-time code and authenticated, replay-protected messages.
  - The secret is stored in the OS credential store.
  - Capabilities are discovered, not assumed.
  - Revocation and diagnostics are included.
- **Mission Ledger:** consultation, collaborative (default) and delegated missions, with a state machine
  enforced in the core, idempotent sending, honest restart recovery, and a visible collaboration timeline.
  The `sibling.consult` tool lets Atlas consult Prometheus, with approval.
- **Prometheus's solar avatar:** a WebGL2 port of his SolarSunWidget shader with unchanged shading code,
  shown in Siblings, Companion, Home, Mission Control and the Map. Atlas's own emblem and theme are unchanged.
- **Atlas Map:** Forge project, paired-sibling and mission nodes. The link edge is drawn only while a verified
  connection exists.
- Onboarding step for Forge, costs and siblings. Diagnostics for Forge, the sibling link and missions.
  `.env.example`, and an opt-in live provider check.

### Changed
- Tools the model was not offered in a conversation are refused before execution.
- Approval cards for Forge edits show a diff against the file as it is now.
- The rail adds Atlas Forge (Ctrl+4) and Siblings. Mission Control is now Ctrl+5, Projects Ctrl+6, Memory
  Ctrl+7, Files Ctrl+8 and Integrations Ctrl+9. Voice has no shortcut.
- Database schema v3 (migrations from v1 are automatic, with a backup made first).

### Fixed
- Accessible name of the rail's approval badge, and contrast of approval badges on the tinted card header.
- Tool names with underscores, such as `forge.edit_file`, now display correctly.

### Known limitations
- Live provider APIs were not called during development (no keys). Run the live check with your own keys.
- The OpenAI seed prices and model ids are unverified and labelled so.
- The sibling link is local only; remote transport is not implemented.
- The Prometheus side was tested with the adapter's test backend, not with Prometheus's own models.
- The avatar's star-birth intro is a short scale-in, not the original full intro.
- Installers are unsigned.

See `docs/TEST_REPORT.md` for exactly what was run.

## 0.1.0 — 2026-11-03

First release of ATLAS Co-Pilot.

### Added
- Trusted Rust core (`atlas-core`): Anthropic (Messages API 2026-10-21) and OpenAI-compatible streaming adapters
  (OpenAI, OpenRouter/Groq-style services, Ollama), capability-aware routing with no silent provider switching,
  OS-keyring credentials, SQLite storage with migrations, backup/restore with validation.
- Tool engine: schema-validated registry of 15 built-in tools; a single execution gate; permission policy
  (read-only / local-write / consequential / destructive); approvals bound to tool + argument hash and
  consumed once; timeouts, cancellation, output validation, verification of file writes.
- Bounded task state machine with Mission Control history; restart recovery marks unfinished tasks interrupted.
- Memory (FTS5, project-scoped, explained retrieval), projects with instructions, conversation search, exports.
- Desktop app (Tauri 2 + React 19): first-run wizard, Home, Companion with streaming and inline approvals,
  live Atlas Map, Mission Control, Projects, Memory, Files, Integrations, Voice (honest availability), Settings
  (12 sections), command palette, keyboard shortcuts, emergency stop, dark and light themes, reduced motion.
- Documentation, ADRs, and a CI workflow for Linux, Windows and macOS (checks, desktop e2e, installers).

### Verified for this release (Linux x86_64, Ubuntu 24.04)
- `cargo test --workspace`: 65 passed (48 core unit, 16 core end-to-end, 1 shell); plus 1 OS-keyring round-trip
  test run against GNOME Keyring (Secret Service).
- `pnpm typecheck`, `pnpm lint`: clean. `pnpm test` (Vitest): 15 passed.
- `tests/e2e/run.sh` (real desktop app over WebDriver): 11 passed, in two consecutive runs, including an axe-core
  audit of six pages with no violations.
- `pnpm tauri build --bundles deb,appimage`: produced `ATLAS Co-Pilot_0.1.0_amd64.deb` (9.6 MiB) and
  `.AppImage` (83.9 MiB); the `.deb` was installed with `dpkg` and launched.

### Windows (verified in CI on windows-latest, run 6)
- Unit, core and frontend tests; Windows Credential Manager round-trip; launch smoke test (app running after 15 s);
  desktop e2e 11/11 including the axe-core audit; NSIS `.exe` and `.msi` installers built.
- Windows hardening: portable file names (no device names such as `CON`/`NUL`), keys capped below the Credential
  Manager limit, embedded WebView2 bootstrapper, per-user install, title bar follows the app theme.

### Known limitations
- Live provider APIs were not exercised in development (no keys available); adapters are tested against mock
  servers replaying each API's wire format.
- macOS builds and unit tests pass in CI but the app has not been run interactively there. Installers are unsigned.
- No PDF/Office parsing, no speech-to-text, no auto-update; external integrations other than web search are planned.
