# What's new, in pictures (0.3.0 → 1.1.0)

## 1.2.0 — the Spatial AI Workshop

Captured by the end-to-end suite from the real desktop app (Linux, automated-test build with the scripted model, the
WebDriver window's 1320×860). The project and files were created by the test. The approval is a real pending
`files.create`.

| | |
|---|---|
| ![Workshop, idle](screenshots/workshop/40-workshop-idle.png) | ![Project cards](screenshots/workshop/41-workshop-project-cards.png) |
| The workspace folder's real entries around the ATLAS core, fitted to the canvas on first visit | A project's goal, requirement, milestone and decision, with three workspace files placed beside them |
| ![3D preview](screenshots/workshop/42-workshop-3d-preview.png) | ![Waiting for approval](screenshots/workshop/43-workshop-waiting-for-approval.png) |
| An STL file from the workspace rendered with WebGL (rotate, zoom, reset); read-only | A real approval pending: the visualiser and panel say so and point to the existing approval card |
| ![Orb at rest](screenshots/workshop/44-orb-at-rest.png) | ![Orb waiting for approval](screenshots/workshop/45-orb-waiting-for-approval.png) |
| The floating orb at rest (its own transparent window; WebDriver captures it on black) | The orb during the same approval |
| ![Hand tracking consent](screenshots/workshop/46-workshop-hand-tracking-consent.png) | ![Hand tracking active](screenshots/workshop/workshop-hand-tracking-active.png) |
| Hand tracking enabled: the camera is still off until *Start camera*; model, source and licence are disclosed | Hand tracking running (Chromium harness, not the desktop app): a fake camera showing MediaPipe's test photo, landmarks from the real model, the gesture cursor on the fingertip |
| ![Narrow window](screenshots/workshop/47-workshop-narrow-window.png) | |
| A 1008×728 window (about the Windows test runner's size): side panels fold away, header controls become icons with labels for assistive technology, and the state chip truncates | |

The mockup this was built from: `docs/workshop/mockup/` (comparison in `docs/workshop/README.md`).


## 1.2.0 — restart recovery

Rendered by the visual QA harness (`tests/visual/recovery-shots.mjs`): the real Mission Control page in Chromium, with
sample records answering the app's own calls. They show layout, not live backend behaviour (that is covered by
`core/tests/restart_recovery.rs`).

| | |
|---|---|
| ![Uncertain](screenshots/recovery/recovery-01-uncertain.png) | ![Checked](screenshots/recovery/recovery-02-checked.png) |
| A write that was running when Atlas closed: "outcome unknown", never re-run; only a read-only check is offered | After the check: the evidence, how it was checked, and the owner's three choices (a write is never offered a re-run) |
| ![Decided](screenshots/recovery/recovery-03-decided.png) | ![1280×800](screenshots/recovery/recovery-04-checked-1280x800.png) |
| The decision recorded with its evidence; the task can now be dismissed | The checked step at 1280×800 |

The routing step-up warning (A1) is a conversation notice using the existing notice style; no screenshot was taken.

## 1.1.0 — Neural Genesis

Frames of the real component (`src/features/first-launch/FirstLaunch.tsx`) captured in headless Chromium at
1320×829. Details: `ATLAS_FIRST_LAUNCH_EXPERIENCE.md`.

| | |
|---|---|
| ![Synapses](screenshots/neural-genesis/a-synapses.jpg) | ![Core online](screenshots/neural-genesis/b-online.jpg) |
| Synapses race to the edges | The core comes online and ATLAS decodes |
| ![Dedication](screenshots/neural-genesis/c-dedication.jpg) | ![Welcome](screenshots/neural-genesis/d-welcome.jpg) |
| "Created with love." | The welcome, after the dedication has gone |
| ![Everyday start-up](screenshots/neural-genesis/e-everyday.jpg) | ![Reduced motion](screenshots/neural-genesis/f-reduced.jpg) |
| Everyday start-up at 1.15 s (no words) | Reduced motion: a still frame |

## 1.0.0 — project workspaces

Rendered by the visual QA harnesses (`tests/visual/project-shots.mjs`, `tests/visual/orbit-shots.mjs`): the real
pages in Chromium, with sample records answering the app's own calls. They show layout, not live backend behaviour.

**Project workspace** — brief, suggested next step with progress, blockers, milestones, tasks, decisions, ORBIT
sessions, notes and activity:

![Project workspace](screenshots/projects-02-workspace.png)

**Projects list** and the **empty state**:

| | |
|---|---|
| ![Projects list](screenshots/projects-01-list.png) | ![No projects yet](screenshots/projects-05-empty.png) |

**ORBIT in a project** — Design mode with the project's Milestones and Decisions panels (and the "constrains"
link), and the immersive Operations view where the project's blocker drives the next step:

| | |
|---|---|
| ![ORBIT Design mode in a project](screenshots/orbit-09-project-design.png) | ![ORBIT immersive in a project](screenshots/orbit-10-project-immersive.png) |

The whole workspace page and the 1280×800 layout:

| | |
|---|---|
| ![Whole workspace page](screenshots/projects-03-workspace-full.png) | ![Workspace at 1280×800](screenshots/projects-04-workspace-1280x800.png) |

## Earlier versions

Every screenshot below was taken by the automated end-to-end run of the real desktop app (scripted AI model, on Linux),
retaken on 2026-12-02 with version 1.0, so they show the 1.0 navigation in ten sections.

**Read these with two things in mind:**
* **It is the test build.** Voice uses clearly labelled stand-in engines and tiny stand-in downloads,
  so a file size like "1 MB" or a recognised sentence like "What is 6 times 7?" is test data. The real
  sizes are in [VOICE_MODELS_AND_BENCHMARKS.md](VOICE_MODELS_AND_BENCHMARKS.md).
* **No real microphone, speaker, tray or system notification appears here.** Those have not been tried
  by a person yet.

## 0.3.0: first launch and personality

| The introduction, with the dedication | Personality presets |
|---|---|
| ![Introduction](screenshots/00-introduction-dedication.png) | ![Personality presets](screenshots/13b-personality-presets.png) |

The voice ring around the globe (added in 0.4.2) rests while nothing is playing. With reduced motion the
introduction is a still scene:

![Introduction, reduced motion](screenshots/14-introduction-replay-reduced.png)

## 0.4.0: voice on this computer

| Settings → Voice: downloads with sizes and licences | A spoken reply, with the ring reading the real audio |
|---|---|
| ![Voice settings](screenshots/15-voice-settings.png) | ![Voice speaking](screenshots/16-voice-speaking.png) |

The Voice page with reduced motion (the ring is still):

![Voice page, reduced motion](screenshots/17-voice-page-reduced.png)

## 0.4.1: Voice check

Tests the speakers and microphone and records what Atlas measured. (Here the "microphone" is a test tone
and the recogniser is a stand-in, which is why it reports 0% and says so in amber.)

![Voice check](screenshots/15b-voice-check.png)

## 0.4.2: guided voice setup

| Speakers | Microphone | Done |
|---|---|---|
| ![Wizard: speakers](screenshots/17b-audio-wizard-speakers.png) | ![Wizard: microphone](screenshots/17b2-audio-wizard-microphone.png) | ![Wizard: done](screenshots/17b3-audio-wizard-done.png) |

## 0.4.2: the ring in the introduction

When a voice is already set up, Atlas speaks its welcome and the ring moves with that sound:

![Introduction, speaking](screenshots/17c-introduction-speaking.png)

## 0.4.2: desktop presence

| Settings → Desktop (the global shortcut registered and active) | The bell: Atlas's own notification list |
|---|---|
| ![Desktop settings](screenshots/17d0-desktop-settings.png) | ![Notifications](screenshots/17d-desktop-notifications.png) |

The tray icon and system notifications live outside the window, so they cannot be captured by this run.

## 0.5.0 (in progress, not released): tasks

Plain-language entry shows how a line will be understood before it is saved:

![Quick entry](screenshots/18-tasks-quick-entry.png)

| Today: overdue first, then each day | A task: date, time, priority, repeat, reminder, steps, history |
|---|---|
| ![Tasks today](screenshots/18b-tasks-today.png) | ![Task details](screenshots/18c-task-details.png) |

Asked in a conversation ("Remind me to book the flights tomorrow at 8am"), Atlas adds a real task, marked
"added by Atlas":

![Task from a conversation](screenshots/18d-task-from-conversation.png)

## 0.5.0 (in progress, not released): reminders and the scheduler

| A reminder arriving, with Done and Snooze | Reminders & schedule: what is scheduled and what happened |
|---|---|
| ![Reminder](screenshots/19-reminder-toast.png) | ![Schedule history](screenshots/19c-schedule-history.png) |

The global pause holds everything Atlas does on its own:

![Paused](screenshots/19b-schedule-settings-paused.png)

## 0.5.0 (in progress, not released): Command Center and the daily briefing

Home is now a Command Center: today's briefing, priorities (overdue first, tick to complete), what's
coming up, recently finished work and system status, all from Atlas's own data:

![Command Center](screenshots/20-command-center.png)

| Customize what Home shows | Daily briefing settings (off until turned on) |
|---|---|
| ![Customize Home](screenshots/20b-customize-home.png) | ![Briefing settings](screenshots/20c-briefing-settings.png) |

## 0.5.0 (in progress, not released): Focus Mode and "While you were away"

| Starting a focus session | While it runs: a slim bar with what you are on and the time left |
|---|---|
| ![Start focus](screenshots/21-focus-start.png) | ![Focus running](screenshots/21b-focus-running.png) |

When it ends, one summary says how long you focused and what waited, naming the task a reminder was
for (held notifications are in the bell; approvals and failures were never held):

![Focus summary](screenshots/21c-focus-summary.png)

After time away, Home shows what Atlas recorded while it was closed. This screenshot was taken after
a real restart of the app: a file write was waiting for approval when Atlas closed, so it is listed
as interrupted with **Open**. It was not resumed and the file was not written:

![While you were away](screenshots/22-recap.png)

All four were captured by the end-to-end suite from the real app (automated-test build, scripted
model). The only stand-in is the two hours away, which the test build simulates by moving Atlas's
recorded "last active" time back before start-up.

## 0.5.0 (in progress, not released): the Knowledge Vault

Your own text, Markdown, PDF and Word documents, read and indexed on this computer. Each one shows
whether it was really indexed; a scanned PDF without a text layer says so instead of pretending:

![Knowledge Vault](screenshots/23-vault-library.png)

Search every word or an exact "phrase"; each result shows its page or section and opens the document there:

![Vault search](screenshots/23b-vault-search.png)

Ask Atlas about your documents: the answer cites the passages it was given, and each source opens the
exact passage (here, page 2 of the PDF):

| The answer with its sources | The cited passage |
|---|---|
| ![Answer with citations](screenshots/23c-vault-answer-citations.png) | ![Cited passage](screenshots/23d-vault-cited-passage.png) |

Captured by the end-to-end suite from the real app (automated-test build, scripted model) with documents
generated by `tests/e2e/make_vault_fixtures.py`. The file picker is the one stand-in: WebDriver cannot
operate a native dialog, so the test build allows the fixture paths directly.

## 0.5.0 (in progress, not released): memory you can trust, and the Trust Center

Every memory says who worded it, when you last confirmed it and where it came from. Atlas proposed this
one in a conversation and you approved it:

![Memory](screenshots/24-memory.png)

Corrections are kept as history, and the corrected version is what Atlas uses from then on:

![Memory history](screenshots/24b-memory-history.png)

The Trust Center: what Atlas did this week, what is running, where your messages go (here, a model on
this computer, so nothing was sent off it), and every permission the core enforces, each with a control:

![Trust Center](screenshots/25-trust-center.png)

The activity record in plain sentences, here filtered to the Knowledge Vault: imports, indexing, and which
documents' passages went with a message, to which model, and whether they stayed on this computer:

![Trust Center activity](screenshots/25b-trust-timeline.png)

Captured by the end-to-end suite from the real app (automated-test build, scripted model).

## 0.5.0 (in progress, not released): specialists

Atlas's team: eight specialists, each with its tools, what context it may receive and its limits, and a
switch. Start a mission with one specialist or a team, here a plan checked against your projects:

![Specialists](screenshots/26-specialists.png)

The result of each specialist, in order, with the model it ran on and what it was given; the second
built on the first. The same results reach a conversation when Atlas consults a specialist itself:

![Mission result](screenshots/26b-mission-result.png)

Captured by the end-to-end suite from the real app (automated-test build, scripted model).


## 0.7.0 — the ORBIT universe (0.6.0 was not published)

Rendered from the real ORBIT page (React, canvas core, Atlas's voice ring) in Chromium by
`tests/visual/orbit-shots.mjs`, with the desktop backend replaced by fixed sample answers (a sample project, not a
real conversation). The desktop app itself was not built for these.

| ![Entry](screenshots/orbit-01-entry.png) | ![Empty](screenshots/orbit-02-empty.png) |
|---|---|
| ![Command](screenshots/orbit-03-command.png) | ![Intelligence](screenshots/orbit-04-intelligence.png) |
| ![Design](screenshots/orbit-05-design.png) | ![Operations, waiting for approval](screenshots/orbit-06-operations-approval.png) |
| ![Reduced motion](screenshots/orbit-07-reduced-motion.png) | ![1280×800](screenshots/orbit-03-command-1280x800.png) |

Immersive ORBIT with the heads-up layer (status, project title over the stage track, environment, conversation,
visual settings, Talk and message, caption of the latest line):

![Immersive ORBIT](screenshots/orbit-08-immersive.png)

## Presence phase B (in progress, not released): Private mode and the talk shortcut

Settings → Presence with Private mode on: the core reports the state, and the microphone indicator says it is
off because of Private mode. Taken by the end-to-end run in the real app (Linux, WebKitWebDriver):

![Settings → Presence, Private mode on](screenshots/17e-presence-settings.png)

The tray's Private mode item and a talk-shortcut press from another app live outside the window, so this run
cannot capture them.

## Presence phase C (in progress, not released): the wake word “ATLAS”

Settings → Presence with the wake word on and listening: the honest state line, the verified model, sensitivity,
the pause after a wake, and the diagnostics after one wake in this run (followed by a request, timings from the
test build's stand-in detector). The ear in the side rail shows the microphone is open for the wake word; one
click turns it off. Taken by the end-to-end run in the real app (Linux, WebKitWebDriver):

![Settings → Presence, wake word on](screenshots/17f-wake-word.png)

The real detector and a real voice are not in this picture: the end-to-end run uses the test build's stand-in
microphone and detector. The real detector was checked separately (see `PRESENCE_ARCHITECTURE.md` → Wake word).

## Presence phase D (in progress, not released): voice modes

Settings → Presence, “How you talk to ATLAS”: Hands-free (chosen here, with the acknowledgement tone),
Push-to-talk, Review before sending, and Private. The same choice is in a menu beside the microphone and in the
tray. Taken by the end-to-end run in the real app (Linux, WebKitWebDriver), right after Hands-free was chosen:

![Settings → Presence, voice modes](screenshots/17g-voice-modes.png)

`17e-presence-settings.png` was retaken in the same run: the page now starts with the voice modes.

