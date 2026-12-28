# Prometheus Command cockpit: visual parity and verification report

**Date:** 2026-12-28 · **Branch:** `claude/prometheus-ai-evaluation-pxqzfr` · **Version:** none (no version bump, release or tag).

The Cockpit (Overview → Cockpit) is a command view **added next to Home**; it replaces nothing. It is a front over the
Companion's engine: one conversation, one worker, one approval gate. No ATLAS code or state is imported.

* Mockup: the design canvas "Prometheus Command cockpit". It has 13 boards: idle (interactive), listening, thinking,
  speaking, working with approval, fault, interrupted, disconnected, spatial, gestures on (CAMERA ON), minimum window,
  floating orb in every state, and Settings → Cockpit with camera consent. Its source is in
  `redesign/prototypes/command-cockpit/source/`; renders of the boards are in
  `redesign/prototypes/command-cockpit/boards/`. The `.dc.html` files need the design-canvas viewer; the PNGs show
  them without it.
* Stage C: the owner's instruction was to build and push to the mockup ("push evth according to the exact
  artifact/mockup u create"). So there was **no separate approval stop**. The owner has not reviewed the mockup
  board by board.
* Production screenshots (real window, `xvfb-run`, GL on): `screenshots/prometheus-command/`. They are generated
  with `xvfb-run -a -s "-screen 0 1920x1200x24" python tools/cockpit_screens.py docs/screenshots/prometheus-command`.

## What is staged in the screenshots, and what is real

The screenshots run the **real application**: real window, pages, stores, telemetry, event feed, orb and settings.
Temporary data folders are used. Only these parts are staged, so each state can be shown without a model or a
microphone:

| Staged | How | Why |
|---|---|---|
| The model provider | `StagedRouter` swapped in for the router's inner client (named "staged" in the tool), plus a `Worker` stand-in | No provider key on the build machine; the states need replies |
| Companion signals for each state | The tool emits the Companion's real signals (`state_changed`, `busy_changed`, `tool_started`, `approval`, `reply_text`, `audio_level`, ...) | The Cockpit is driven only by these signals, so staging them drives the real code |
| Seed data | Memory facts, 2 reminders, 3 conversations, 2 engineering projects, 2 experiments, a real 2.1 MB `bracket_v3.step` | Gives the spatial workspace, the feed and the drop zone real records to show |
| Disconnected | The router's real "unconfigured" class | The build machine's own router may find Ollama |

Telemetry values (CPU, memory, process, disk, network) are **live readings of the build machine**. That is why
they differ from the mockup's example numbers, for example 0.7 GB in use instead of 9.8 GB.

## Parity: mockup board → production

| Board | Production shot | Match | Differences (deliberate unless marked) |
|---|---|---|---|
| Idle | `01-cockpit-idle.png` | Layout, columns (280 / reactor / 320), dock, Reactor/Spatial switch, latest reply, feed | The existing Prometheus navigation (icons, search field, breadcrumb, status bar) is kept and the mockup's simplified sidebar is not copied, because the Cockpit is a page in the app, not a new shell. The shader sun replaces the mockup's CSS gradient sun. |
| Listening | `02-cockpit-listening.png` | Gold level ring, words in the box, Talk shows Stop, LISTENING caption and hint | The ring follows the real microphone level (staged at 0.7 in the shot) instead of the mockup's tick marks |
| Thinking | `03-cockpit-thinking.png` | Rotating arc, "Writing a reply · N s" timer from the real elapsed time, interrupt live | — |
| Speaking | `04-cockpit-speaking.png` | Level ring from the playback level, SPEAKING caption | — |
| Working + approval | `05-cockpit-working-approval.png` | WORKING caption naming the tool, "1 approval waiting · write_file", "Review in Companion" link, red INTERRUPT | The approval card itself stays in the Companion, the one place approvals are answered. The Cockpit shows it and can deny it (Interrupt), never approve it. |
| Fault | `07-cockpit-fault.png` | Red sun, ERROR caption, recovery hint, error in the feed | — |
| Interrupted | `06-cockpit-interrupted.png` | INTERRUPTED, "You stopped it", "(stopped)" on the reply, interrupt in the feed | — |
| Disconnected | `08-cockpit-disconnected.png` | OFFLINE, grey sun, "No provider" pill, telemetry provider "none" in warning colour, input "Configure a provider to send", Send disabled | — |
| Spatial | `09-cockpit-spatial.png` | Five clusters (conversations, projects, reminders, experiments, memory) around the sun, drag note | The counts are the real seeded stores. Long memory facts are elided on the card; the tooltip has the full text. |
| Gestures on (CAMERA ON) | — | The red CAMERA ON pill exists in the top bar (`camera_pill`) | **Not shot**: the build machine has no camera and no opencv/mediapipe, so the camera is never turned on and the pill never shows. It is shown only while the camera really runs. |
| Minimum window | `11-cockpit-minimum-1040x680.png` | Compact columns (210 / 250), chips wrap, telemetry rows without source lines, drop zone narrows | The navigation scrolls instead of clipping. The mockup's compact board clips "Trust & safety" / "Settings"; the check of the mockup flags that, and production fixes it. |
| — (1280×800) | `10-cockpit-1280x800.png` | Full layout | The compact layout starts below 1000 × 640, so 1280 × 800 keeps the full columns |
| Floating orb | `13-orb-states.png` | Nine states with captions, approval badge, error badge, offline disc | **The orb is off by default** (Settings → Cockpit → Floating orb, or the top-bar button). The mockup drew it on. An always-on-top window should be the owner's choice. |
| Settings → Cockpit + consent | `12-settings-cockpit.png`, `12b-camera-consent.png` | Rows, switches, Reset position, Normal/Slow, e-stop row, gestures row with the unavailability reason; consent dialog with checkbox-gated "Turn the camera on" and "Keep it off" as the default | — |
| DPI | `14-cockpit-dpr2.png` | Rendered at device pixel ratio 2 (2880 × 1800): text and rings sharp | — |

The approval state uses the WORKING solar state, as drawn in the mockup. A separate paused state exists in the
Companion's avatar overlay; the Cockpit names the approval in the caption and hint instead.

## Visual faults found and fixed during the parity check

* A GL square showed behind the sun. Fixed with a radial vignette overlay and a plain centre background.
* The sun was too small. Fixed with disc scale 0.78 (its corona fills the 400-unit ring geometry).
* The level ring was hidden by the corona. It was moved out to r175.
* The latest-reply panel was too narrow.
* Compact chips and feed rows clipped. Fixed with a scroll area and chips that wrap.
* The navigation was squeezed at 680 px (a pre-existing fault, made worse by the new item). It now scrolls.
* A dropped file put a long path into the input. The reference is now kept in the drop zone and appended at send.
* The drop-zone text was cut off in compact windows. It now fits the width, and the tooltip keeps the full text.
* On Windows (CI run 52320494333), the compact drop-zone note was elided because the Windows font is wider. The compact
  width now follows the platform font. In the same run, a timestamp Windows cannot format raised an error in the event feed;
  such timestamps now show as "--:--".
* Settings rows clipped their wrapped descriptions. They now grow to fit the text.
* Notifications had their arguments in the wrong order, so toasts read "Reminder · accent".
* Markdown in the latest reply. Bold, lists and headings are now stripped, and `2 * 3` is kept.

## Behaviour verified (tests)

`tests/test_cockpit.py`: 43 tests. One of them drives the **real window in a subprocess** and makes 27 checks:
* the nav item sits after Home, and the Ctrl+N shortcuts are unchanged;
* telemetry runs only while the Cockpit is shown;
* a real approval card shows as the approval state, and Interrupt denies it and stops the worker;
* E-STOP is sent only with an open controller link and the setting on;
* Send goes through the Companion, with a dropped file sent as a path only;
* spatial positions persist;
* Ctrl+Shift+Space stays in the Cockpit;
* the reactor and sampling stop when the page is hidden;
* the orb is off by default, and the setting and hide behaviour work;
* gestures stay off.

Service tests cover:
* telemetry: sources, units and intervals; unavailable GPU and battery; two-sample network; failing sources;
  missing psutil; bounded history;
* the state mapping;
* the event feed: order, deduplication, bound and filters;
* drop references: the file is never opened;
* orb placement on missing or off-screen monitors;
* spatial layout clamping and malformed files;
* the store error cluster;
* the gesture hold detector and camera thread cleanup with fakes;
* consent gating.

Full suite: **955 passed, 2 skipped** (Linux). Desktop self-test: ok. Upgrade gate (same code): ok.

## Performance (Linux build machine, offscreen)

| Measure | Result |
|---|---|
| `Telemetry.sample(force=True)` (all sources) | 0.10 ms median, 0.13 ms p95 |
| `Telemetry.sample()` on a 250 ms tick with nothing due | 0.001 ms |
| Painted reactor frame, 400 px / 240 px (fallback without GL) | 1.5 ms / 0.5 ms |
| Floating orb frame (96 px) | 0.24 ms |
| `EventFeed.add` × 10 000 | 16 ms in total, 200 kept |
| Timers when the Cockpit is hidden | the 250 ms page timer and the reactor timer are stopped (tested) |
| Reactor frame rate | 30 fps while busy, listening or speaking; 12 fps idle (painted fallback only); 0 with reduced motion or when hidden |
| Orb when idle | not animating (tested) |

The GL frame time was not measured separately: the shader sun is the existing `SolarAvatar`, unchanged.

## Not verified

* The Windows build of these changes: the workflow is dispatched after the push, and its result is recorded in
  `CURRENT_STATE.md`.
* A physical Windows desktop, including real multi-monitor orb placement. The placement logic is unit-tested with
  synthetic screen geometry, not on real monitors.
* Hand gestures with a real camera. opencv-python and mediapipe are not installed here and no camera is present.
  The detector and the camera thread are tested only with fakes.
* The Cockpit's text on a real Windows desktop font. The Windows CI tests run on Qt's headless platform, whose fallback
  font is about twice as wide as Segoe UI, so they check that text always fits rather than exact wording.
* Voice levels from a real microphone or real playback. The level ring is driven by the same `audio_level` signal the
  Companion uses, which was staged here.
