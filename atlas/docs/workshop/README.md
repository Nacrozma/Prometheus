# Spatial AI Workshop

Status: **implemented on the development branch, not released** (no version bump). Hand tracking is
**experimental** and off by default.

The Workshop is an additional workspace (rail → Projects group → *Spatial Workshop*). It adds no
feature that replaces another: every existing page, the approval card, the orb-less desktop and all
settings behave as before. Turning the Workshop off (Settings → Workshop & orb) hides the page and
deletes nothing.

## What it does

| Part | Real behaviour | Code |
|---|---|---|
| Canvas | Cards for real records: a project's goals, requirements, milestones, decisions, notes, blockers, references, its tasks, specialist missions and ORBIT sessions; or the workspace folder's top-level entries. Files from the workspace can be **placed** on any canvas (Add from workspace); they are referenced, never copied or moved. | `src/features/workshop/cards.ts`, `SpatialCanvas.tsx`, `Workshop.tsx` |
| Interactions | Select, drag (mouse, touch, arrows; Shift = 64 px), zoom (wheel, −/+), Fit, Arrange, scale (+/−), group (named frames), open (Enter / double-click), **put aside** (Delete; undo in the notice, *Bring back* in the panel). Put aside hides the card only. | `SpatialCanvas.tsx` |
| Layouts | Per canvas (`workspace` or `project:<id>`), stored by the Rust core in `atlas_meta` (`workshop.layout:<scope>`), validated (≤600 cards, key prefixes, finite bounded coordinates, scale 0.25–4). No new table, no migration: layouts are presentation data. Deleting a project forgets its layout. *Remember card layouts* off ⇒ nothing is written. | `core/src/workshop.rs` |
| Previews | Read-only: text (existing preview command), PDF/DOCX text (vault extractor, ≤40 MB, first 24 000 characters), images PNG/JPEG/GIF/WebP/BMP (≤25 MB, **SVG excluded**: it can carry script), 3D STL/OBJ/GLB (≤60 MB) with rotate, zoom, reset (mouse, keyboard R/arrows, gestures). Paths are contained in the workspace by `workspace::resolve_existing`; symlinks refused. | `workshop.rs` (`read_asset`, `preview_document`), `Preview.tsx`, `ModelViewer.tsx` |
| Neural visualiser | A canvas circuit board around the ATLAS core. Live states: IDLE, LISTENING, THINKING, SEARCHING, READING FILES, ANALYSING, PLANNING, EXECUTING, WAITING FOR APPROVAL, VERIFYING, SPEAKING, INTERRUPTED, ERROR. Each comes from a real event (table below). Ambient glints are slate-grey and labelled *Ambient (decoration)*; live activity is coloured. | `circuit.ts`, `activity.ts`, `Visualizer.tsx` |
| Activity panel | The running task and its steps (`task_detail`), or the running specialist mission; the pending approval with a pointer to the existing approval card; tasks needing a check after a restart; a recent feed from tasks, missions and project activity. No task engine of its own. | `ActivityPanel.tsx` |
| Floating orb | A separate 148 px (S 112 / L 196) transparent, always-on-top, unfocused, taskbar-less window (`orb.html`). Blue/cyan particle sphere; label ATLAS, LISTENING, THINKING, SPEAKING, WAITING FOR APPROVAL, OFFLINE. Click or ↗ opens ATLAS, × hides it (turns the setting off), drag moves it and the position is remembered per monitor layout (restored only when on a connected monitor). Off by default. | `src-tauri/src/orb.rs`, `src/orb/`, `OrbRelay.tsx` |
| Hand tracking | Experimental, off by default; see below. | `src/features/workshop/hands/` |

### Where each state comes from

`deriveActivity` (in `activity.ts`) picks the first match, in priority order:

1. ERROR: voice reported an error, or a turn ended *failed* less than 8 s ago.
2. INTERRUPTED: speech interrupted, or a turn cancelled less than 4 s ago.
3. WAITING FOR APPROVAL: a pending approval record, or a tool in `awaiting_approval`.
4. LISTENING, THINKING (transcribing), SPEAKING: the voice engine's phase.
5. A running turn's live tool, by kind:
   - SEARCHING: `web.search`, `vault.search`, `memory.search`, `forge.search`;
   - READING FILES: `files.read`/`list`, `forge.read_file`/`tree`/`git_status`/`git_diff`/`git_log`, `tasks.status`, `todo.list`, `time.now`;
   - VERIFYING: `forge.run_tests`;
   - ANALYSING: `sibling.consult`;
   - EXECUTING: anything else.
6. THINKING: any other running turn.
7. A running specialist step:
   - planner and project coordinator: PLANNING;
   - researcher: SEARCHING;
   - document analyst: READING FILES;
   - security reviewer: VERIFYING;
   - others: ANALYSING.

   A step awaiting approval shows WAITING FOR APPROVAL.
8. Task status `planning`, `running` or `verifying`.
9. IDLE.

The state chip's tooltip names the source (for example "tool web.search: running").

The orb uses the same activity with fewer words. OFFLINE means one of two things:
- ATLAS's offline mode is on;
- or the main window has sent nothing for 15 s.

Voice not being set up is **not** OFFLINE.

## Architecture decisions

- **Rust stays the authority.** New commands (`workshop_layout[_save]`, `workshop_asset`, `workshop_document`,
  `workshop_hand_model_{status,install,remove,bytes}`, `orb_{set_state,open_main,hide,drag_end}`) only read
  contained workspace files, store presentation data, manage one verified download, or move or show a window.
  No command added here writes, moves or deletes a workspace file, runs a tool or touches approvals.
- **One approval UI.** The Workshop and the orb show that an approval is pending and point to the existing
  approval card (bottom right). Neither has an approve or decline control. Gestures cannot reach approvals at
  all (below).
- **No second database or task engine.** Cards are built from `project_overview`, `browse_workspace`,
  `specialists_overview` and `tasks_list`. Layouts live in the existing `atlas_meta` table. The only new
  settings are `settings.workshop` (validated in Rust and zod). Older settings files load with the private
  defaults (struct-level `serde(default)`).
- **The orb is a view.** The main window derives the orb's state and sends it through the `orb_set_state`
  Rust command. The command validates it (phase enum, level 0..1, no NaN) and emits only to the `orb`
  window. The orb webview's capability (`capabilities/orb.json`) allows event listen/unlisten and window
  dragging only; it cannot emit.
  Residual: as with every window in this app, app commands are callable from any webview. The orb page calls
  only `orb_open_main`, `orb_hide` and `orb_drag_end`.
- **Lazy loading.** The Workshop page (≈43 KB), the 3D viewer with three.js (≈664 KB), hand tracking (≈14 KB)
  and MediaPipe (≈165 KB JS + 13.8 MB wasm) are separate chunks, loaded on first use. When the Workshop
  is closed and the orb is off, the only new code that runs is the settings read in the Shell. The orb is
  its own 4 KB page.
- **Dependencies added:**
  - `three` 0.188 (MIT): STL/OBJ/GLB parsing and WebGL;
  - `@mediapipe/tasks-vision` 1.5.0 (Apache-2.0): hand landmarks, WebAssembly bundled with the app.

## Hand tracking (experimental)

- **Off by default.** Enabling it in Settings only adds a *Hand tracking* button. Pressing it shows a
  consent panel. The camera is requested only after **Start camera**, once per app session.
- **Local only.** Google MediaPipe Hand Landmarker (float16 v1, 7.8 MB, Apache-2.0) is downloaded on request
  from `storage.googleapis.com/mediapipe-models/…`. The download is pinned to SHA-256
  `fbc2a300…cde1` and the hash is re-checked every time the model is loaded. Offline mode refuses the
  download. Downloads and removals are recorded in the audit log.
  The WebAssembly runtime ships inside the app.
- **Nothing leaves the machine.**
  - Frames go from `getUserMedia` (video only, ≤640×480, ≤30 fps) straight into the detector.
  - Nothing is recorded, stored or sent.
  - The CSP keeps `connect-src` to the IPC and the app itself.
- **Camera indicator and stop.**
  - A red **CAMERA ON** indicator shows while the camera is on. **Stop** releases the camera.
  - The camera also stops when you leave the Workshop or when the window is hidden or minimised.
  - Pause keeps the camera open but stops processing.
- **Problems are reported.** Missing camera, denied permission, camera in use and an unsupported system
  each get a plain message; the mouse and keyboard keep working.
- **Gestures:**
  - pinch: select;
  - pinch and move: drag;
  - double pinch, then move up or down: scale;
  - claw, then fist: grab and pull;
  - fast sideways flick: put aside (undoable);
  - pinch and move in a 3D preview: rotate;
  - grab and move in a 3D preview: zoom.

  Sensitivity runs from 1 to 10. Calibration measures your open hand and your pinch and stores a pinch
  threshold. Hints can be shown. When the hand is lost, any drag is ended and "Hand lost" is shown.
- **What gestures cannot do.** The gesture engine emits a closed set of spatial events (`GESTURE_TYPES`),
  and `applyGesture` maps each one to a canvas or 3D-viewer method. No path leads from a gesture to sending
  a message, approving, deleting, running a command or changing a permission. Unit tests check both.

## Verification

| What | How | Result |
|---|---|---|
| Layout store, validation, containment, asset types, defaults, model hash | `cargo test -p atlas-core --lib workshop` (6 tests) | pass |
| Orb state validation | `cargo test -p atlas-desktop --lib orb` | pass |
| Activity derivation, card layout, slot search, gesture mapping | `tests/unit/workshop.test.ts` (15) | pass |
| Gesture classifier on synthetic hands (pinch, double pinch, drag, claw→fist, flick, tracking loss, closed event set) | `tests/unit/workshop-gestures.test.ts` (9) | pass |
| Real app, end to end | `tests/e2e/app.e2e.mjs`, test *Spatial Workshop*: real project and files as cards; keyboard move updates the saved layout while the file's mtime is unchanged; put aside and undo; the file still exists; STL rendered by WebGL in WebKitGTK; layout kept across navigation; real pending approval shows WAITING FOR APPROVAL in the Workshop and on the orb, with no approve control in either; orb window opens and closes with the setting; hand tracking makes **zero** `getUserMedia` calls before consent; deleting the project forgets its layout and leaves the files | pass (Linux, local: full suite 28 of 28; the Workshop test also at a 1008×728 window). CI run 52155883390: all five atlas jobs pass, including e2e on Windows (28 of 28 plus restart) with the orb window opened, showing real states and closed through msedgedriver. Earlier Windows runs found three real problems, all fixed:
  - *Fit* was out of reach on the runner's smaller window (52145682242), fixed by the narrow-window layout;
  - turning the orb on froze ATLAS (52150426966), because a window was created inside a synchronous command, which deadlocks on Windows;
  - WebView2 refused the orb with 0x8007139F (52153664401), because its environment options differed from the main window's.
  |
| Real MediaPipe inference | `tests/visual/workshop-hands-shots.mjs`: the real `HandTracking` component in Chromium, with a fake camera showing MediaPipe's own Apache-2.0 test photo `pointing_up.jpg` and the real pinned model. The hand was detected (landmarks drawn, gesture cursor on the index fingertip) about 4 s after the camera started, including model load. *Stop* closed the graph and released the track. | pass |

**Not verified:**
- live hand gestures with a real webcam;
- the orb on macOS, and its look on Windows (transparency, always-on-top across monitors, dragging). On Windows, CI verified that it opens, shows real states and closes;
- hand tracking inside the Tauri webview (WebKitGTK and WebView2 camera permission prompts);
- GLB files (STL and OBJ parsing go through the same viewer; only the STL path was rendered end to end).

## Performance (measured, Chromium, this container, no GPU)

| Measure | Result |
|---|---|
| Visualiser draw submission per frame (932×840) | 0.03–0.11 ms depending on state; frame budget 12 fps idle, 24 fps waiting for approval, 60 fps active, a single still frame under reduced motion, nothing while the window is hidden |
| Orb draw per frame (296 px backing store) | 0.24 ms; 12 fps idle/offline, 40 fps active, 2 fps under reduced motion, nothing while hidden |
| Placing 600 new cards (`arrange`) | 3.1 ms (was 92 ms before the slot search resumed per lane) |
| Gesture engine update | ≈1.2 µs per frame; detection runs at most ~30 Hz and only while the camera is on |
| Orb relay | Sends on change; 15 Hz only while listening or speaking (the real audio level); otherwise a 5 s heartbeat |

**Not measured:**
- app start-up time;
- whole-process idle CPU and memory with the Workshop open;
- MediaPipe per-frame inference time;
- workspace-switch latency.

These need a desktop with a real GPU.

## Mockup and production

The mockup (`mockup/index.html`, artboards in `mockup/shots/`) was made first at 1440×900 with the app's
tokens and the same circuit renderer. Production screenshots were taken from the real app at the
WebDriver window's 1320×860.

| Mockup | Production | Why |
|---|---|---|
| Thumbnails inside image and 3D cards | Icon and type only; the image or model opens in the preview | Deferred: a thumbnail needs every file read up front. |
| Per-project milestone bars in the project list | Project description | Deferred: needs one overview call per project. |
| State chip said THINKING beside a pending approval | WAITING FOR APPROVAL whenever an approval is pending | The mockup was inconsistent; production follows the priority order above. |
| "Review in Approvals" button | Pointer to the existing approval card, plus *Open in Mission Control* | Single approval UI. |
| Card meta: size and age | Folder (records: status or due date) | File age is not in the listing used. |
| Text labels on Arrange and Group | Icons with labels below 2xl width (labels on hover) | The header must fit at 1280 px without wrapping. |

Matching: three columns (288 px projects, flexible canvas, 336 px activity); the header controls in the same
order; group frames; the legend separating ambient from live activity; the core label with the live detail;
and colours and type from the shared tokens.

## Deferred

- Card thumbnails; per-project progress in the list.
- Moving a real file from the canvas. Not built: it would need to go through the existing approved file tools.
  Today no Workshop action can change a file.
- Multi-select and group drag.
- Hand tracking: two-hand gestures, and a live-camera validation report.
- Orb: hardware validation on Windows and macOS, and a size slider beyond three presets.
