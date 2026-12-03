# Prometheus — "Solar Engineering" UI transformation: proposal for review

**Status:** DIRECTION APPROVED (2026-12-02) with refinements; revised prototypes below await final sign-off before implementation. Originally: PROPOSAL (phases 1–3 of the transformation brief). Nothing here is implemented yet; implementation
starts only after the owner approves. **Baseline:** Prometheus Desktop 2.6.0. **Prototypes:**
`prototypes/prometheus-*.png` (rendered from `prototypes/prometheus.html`, sample data, labelled as such).

Prometheus and ATLAS share a design *philosophy* (cinematic, real-state-driven, glass over atmosphere) but no code,
tokens or assets. Gold, amber and the sun belong to Prometheus; blue belongs to ATLAS.

---

## 1. Audit (phase 1)

### 1.1 Technical constraints that shape the design
* **Stack:** PyQt6 desktop app (`app/`), one stylesheet built from semantic tokens in `app/ui/theme.py` (pages
  never use raw colours: this makes a token-level redesign possible). Shared pieces in `app/ui/widgets.py`
  (`Card`, `EmptyState`, `Page`), `feedback.py` (toasts, activity drawer), `solar.py` (GLSL sun avatar with 11
  real states and a CPU fallback).
* **No CSS blur in Qt.** "Smoked glass" is painted: semi-transparent fills, a 1 px gradient edge, an inner
  highlight and, at most, one pre-rendered blurred backdrop per page (cached `QPixmap`, re-rendered only on
  resize). `QGraphicsBlurEffect` on live widgets is ruled out (it repaints every frame).
* **Animation:** `QPropertyAnimation`/`QVariantAnimation` on opacity and geometry; the sun shader already pauses when
  hidden and respects the reduced-motion preference (present in `main_window.py`, `sun.py`, `feedback.py`,
  `solar.py`, Home, Settings and ORBIT).
* **Fonts:** system fonts today (Segoe UI Variable / Inter fallback, Cascadia Code). The proposal **bundles Inter
  and JetBrains Mono** (OFL, ~600 kB) so Linux/macOS look like Windows; this is a packaging change (PyInstaller
  spec) to approve.
* **Tests that must keep passing:** 638 pytest tests including the window smoke test
  (`tests/test_desktop_app.py`), which reaches pages by their stable names (`home`, `chat`, `orbit`, `memory`,
  `obsidian`, `engineering`, `forge`, `workspace`, `tasks`, `robot`, `reflection`, `shield`, `settings`).
  `python -m app --self-test` opens every section offscreen.
* **Real data available for the new dashboard:** `psutil` is already a dependency (CPU, memory, disk of the data
  folder: real); the engineering `ExperimentStore` (records, status, timestamps); the model registry (24 models with
  example inputs); provider status; memory counts; reminders; Forge missions. **GPU load is not available**
  (no dependency gives it portably), so it is not shown.

### 1.2 Screen inventory (what exists today)
| # | Screen / surface | Name | Real content and actions |
|---|---|---|---|
| 1 | Home | `home` | sun hero, greeting, ask box with intents (Plan, Calculate, Review a project, Remember), continue list, today & next, needs-you, at-a-glance counts, customise |
| 2 | Companion | `chat` | conversations, streaming, markdown/code/tables, copy/retry/regenerate, tool activity, approval cards with diffs, voice |
| 3 | ORBIT | `orbit` | spatial universe: core, environments, panels, stage bar, entry cinematic, visual settings |
| 4 | Memory | `memory` | library, inspector, review queue, memory map (graph) |
| 5 | Obsidian | `obsidian` | vault reader/search |
| 6 | Engineering | `engineering` | three modes: **Calculation studio** (calculator library, history, ask), **Engineering lab** (24 models: structures, machine design, optimisation, atmosphere, compressible flow, nozzle, trajectory, control, arm dynamics, ISO 9283 benchmark, calibration, uncertainty; plots; experiment records; re-run; reports MD/HTML/JSON/CSV/PDF), **Project intelligence** |
| 7 | Forge | `forge` | disciplines (Architect, Builder, Debugger, Reconstructor), missions, diffs, approvals, learned skills, self-patches |
| 8 | Workspace | `workspace` | explorer, previews |
| 9 | Reminders & tasks | `tasks` | planner, reminders, recurrence |
| 10 | Robot arm (simulation) | `robot` | arm sim, gesture lab, HIL status (hardware never claimed) |
| 11 | Reflection | `reflection` | reliability chart, usage bars, insights |
| 12 | Trust & safety | `shield` | oversight timeline, permissions |
| 13 | Settings | `settings` | providers, routing, memory, voice, appearance, data |
| — | Overlays | shell | launch sequence (`gui_birth.py`), onboarding, universal search (Ctrl+K), activity drawer, toasts, approval cards, avatar state signs, voice setup |

### 1.3 Gaps between the mockup and reality
| Mockup element | Reality | Proposal |
|---|---|---|
| Sidebar: Home, Engineering Lab, Simulations, Design Tools, Experiments, Models, Data & Analysis, Projects, Settings | 13 sections in 7 groups; engineering is one page with three modes | **Engineering becomes an expandable group** in the sidebar: *Lab* (models), *Simulations* (lab filtered to time-domain models: trajectory, control, arm dynamics: real), *Experiments* (the experiment store: real), *Calculation studio*, *Project intelligence*. Every other section stays (Companion, ORBIT, Memory, Obsidian, Forge, Workspace, Tasks, Robot arm, Reflection, Trust, Settings). "Design Tools" = Calculation studio + optimisation (no CAD exists, so no CAD is shown). "Data & Analysis" = experiment reports and plots (real) |
| "Search tools, models, or simulations… Ctrl+K" | universal search exists | Top-bar field opens it; model names become a search group (registry: real) |
| Mic, second icon, custom window controls | voice exists; native title bar | Mic real; second icon = ORBIT; **keep native title bar** |
| "Active Simulations 2 · Running" + sparkline | simulations run synchronously; nothing is "running" in the background | **"Experiments"**: count recorded, last run time, and a sparkline of experiments per day (real). If a lab run is in progress (worker thread), the card says *Running: ‹model›* for its real duration |
| "Projects 5 · On Track" + ring | Forge/workspace projects exist; no on-track measure | **"Projects"** with real count and the ring = Forge missions finished / total; no "on track" wording |
| Recent Activity (fatigue analysis completed, truss model updated, experiment saved) | audit log + experiment store | last 5 real events |
| System Overview CPU / Memory / GPU / Storage | `psutil` available | CPU, Memory, Storage (data folder disk) real, refreshed every 2 s only while Home is visible; **no GPU row** |
| Bottom cards with renders (truss, jet, arm, heat map) | models produce real plots | Cards: Engineering lab, Optimise a design, Run an experiment, View results. **Their images are rendered from real example runs** (truss deflection, Pareto front, arm torque, trajectory), not stock art; no jet (no aircraft model exists) |
| Right "PROMETHEUS UI FEATURES" column | marketing | **Not built** |
| "Online · Ready to build" footer | provider status exists | real provider status; "Ready" only when the provider check passes |

---

## 2. Design system (phase 2)

### 2.1 Colour tokens (dark default; evolves the existing `theme.py` names)
| Token (existing name → value) | Value | Use |
|---|---|---|
| `DEEP_SPACE` (BG) | `#07070A` | window |
| `COSMIC_GRAPHITE` (SURFACE) | `#0E0F14` | sidebar |
| `SMOKED_GLASS` (new) | `rgba(24, 22, 20, 0.78)` | panels (solid fallback `#18161A`) |
| `ELEVATED` | `#1A1A20` | inputs, rows |
| `RAISED` | `#23222A` | hover, selected |
| `SOLAR_GOLD` (ACCENT) | `#F4B52C` | primary actions, active nav, key numbers |
| `AMBER` | `#FF8A24` | secondary energy, warnings in charts |
| `BRONZE` | `#A86B2D` | metallic edges, dividers |
| `CHAMPAGNE` | `#F7D98B` | highlights, focus ring |
| `PLASMA` (new) | `#FFD27A → #FF7A1A` gradient | sun glow, progress fills only |
| `PRIMARY_TEXT / MUTED / FAINT` | `#F4F1EA / #A39E93 / #6F6A61` | warmer greys; AA on smoked glass |
| status | `#4ADE80 / #FBBF24 / #F87171` | status only |
| `DATA_COOL` (new) | `#5EB3F2` | the second series in charts (so data is not all orange) |

Light theme: not offered today; the proposal keeps Prometheus **dark-first** and adds a *high-contrast* variant
(same layout, solid surfaces, text `#FFFFFF`, no glow) rather than a light theme. Owner decision below.

### 2.2 Typography
Inter (bundled) for UI 10/11/13 pt; display weight 600 with 0.02em tracking for page titles; the wordmark keeps
its letter-spaced caps; **JetBrains Mono (bundled) for every number with units** (results, tables, instruments),
with tabular figures. Engineering values always show unit and significant figures from the model.

### 2.3 Space, radius, edges
4-px grid; radius 6 (controls), 12 (panels), 18 (hero). Panels get a **machined edge**: 1 px bronze-to-transparent
gradient top-left, a 1 px inner highlight, corner ticks on instrument panels (as in the mockup's cards).

### 2.4 Surfaces
| Surface | Recipe |
|---|---|
| Atmosphere | page background: near-black with a low solar glow from the hero side (radial gradient), faint engineering grid (24 px), slow drifting embers in Spectacular only |
| Smoked glass panel | `SMOKED_GLASS` fill + machined edge; optional cached blurred backdrop (Home hero only) |
| Instrument panel | darker fill, mono numbers, corner ticks, mini-chart area (real series) |
| Hero | the GLSL sun (existing) at 240 px with orbit rings, plasma glow behind the greeting |
| Tool card (bottom row) | image from a real model run + title + subtitle + arrow, whole card one button |

### 2.5 Iconography
Current icon set (`icons.py`, line icons) kept; engineering sections get matching line icons (truss, gauge,
flask, cube, chart). Active nav icon gold; others muted.

### 2.6 Motion tokens
| Token | Value | Use |
|---|---|---|
| `DUR_HOVER` | 90 ms | hover |
| `DUR_FAST` | 150 ms | press, toggle |
| `DUR_BASE` | 220 ms | panel expand/collapse, drawer |
| `DUR_PAGE` | 320 ms | page change (opacity + 6 px rise) |
| `DUR_CINEMATIC` | 900–1800 ms | launch sequence, ORBIT entry |
| easing | `OutCubic` entrances, `InOutCubic` layout |

Intensity setting *Subtle / Balanced / Spectacular* (new, in Appearance) controls: embers, sun corona
animation rate, chart draw-in. **Reduced motion** keeps the sun static (state shown by colour and the state sign),
no page slide, chart values appear instantly. The sun's state continues to come only from real events.

### 2.7 Interaction states
Hover (+1 surface level, gold text for links), focus (2 px champagne ring, always on keyboard focus), pressed
(darker gold), disabled (45 % + tooltip with the reason), busy (inline spinner; the sun shows WORKING only while
a real job runs).

---

## 3. Component inventory

| Component | Exists as | Change |
|---|---|---|
| Main window / shell | `main_window.py` | top bar (search field → universal search, mic, ORBIT, notifications), atmosphere painter, page transition, intensity |
| Sidebar | nav groups in `main_window.py` | wider labelled sidebar with gold active pill and glow, **expandable Engineering group**, status footer; collapse (exists) kept |
| Card | `widgets.Card` | smoked-glass + machined edge variants (`panel`, `instrument`, `hero`, `tool`) |
| StatTile (new) | — | label, big mono value, real detail, mini sparkline/ring from real data |
| SystemMeter (new) | — | CPU / Memory / Storage bars from `psutil` (visible-only polling) |
| ActivityList (new) | Home lists | icon by kind, text, relative time |
| ToolCard (new) | — | real-plot thumbnail, title, subtitle, arrow |
| EmptyState | `widgets.EmptyState` | engineering line illustration + one real action |
| Page header | `widgets.Page` | breadcrumb + display title + actions |
| Toast / Activity drawer | `feedback.py` | smoked glass, category edge |
| Approval card | `app/services/approval.py` UI | smoked glass, warm edge, diff preview kept |
| Solar avatar | `solar.py` | unchanged behaviour; new hero framing (orbit rings, plasma) |
| Charts | Reflection charts, eng plots (SVG) | one chart style: dark grid, gold primary, `DATA_COOL` secondary, mono axes |
| Inputs, buttons, tabs, segmented | stylesheet | token update; segmented control for Engineering modes |

---

## 4. Screen-by-screen plan (phase 3)

1. **Home** (prototype `prometheus-home.png`) — hero (sun, "Welcome to Prometheus", "Turn ideas into reality",
   primary *Open Engineering Lab*); stat tiles Experiments and Projects; Recent activity; System overview (CPU,
   Memory, Storage); row of four tool cards with real-plot thumbnails; below: the existing ask box with intents,
   Continue, Today & next, Needs you (restyled, still customisable).
2. **Engineering lab** (prototype `prometheus-lab.png`) — left: model library grouped by domain with search; centre:
   inputs form (units visible) above a large result instrument panel (key outputs in mono, pass/fail checks) and the
   plot; right: experiment record (status, provenance hash, re-run, report export). Simulations and Experiments are
   the same page filtered (sidebar sub-items).
3. **Calculation studio / Project intelligence** — same three-pane grammar; history as an instrument log.
4. **Companion** — reading-width thread on smoked glass, tool activity rows with mono details, composer as a
   floating bar with intent chips; sun mini-avatar in the header shows the real state.
5. **ORBIT** — keeps its universe; adopts tokens and top bar.
6. **Memory / memory map / Obsidian** — library + inspector; graph on atmosphere with gold nodes for confirmed,
   amber for review.
7. **Forge** — mission studio three panes on darker graphite; discipline segmented control with permission summary.
8. **Workspace** — explorer + preview, path breadcrumb.
9. **Reminders & tasks** — planner with day columns and a quick-entry bar.
10. **Robot arm** — instrument dashboard: joint angles/torques (simulation, clearly labelled), safety state, HIL
    status; never implies hardware is connected.
11. **Reflection** — instrument charts (reliability, usage) in the shared chart style.
12. **Trust & safety / Settings** — timeline and two-pane settings; Appearance gains intensity, glass effects,
    high-contrast.
13. **Overlays** — universal search, activity drawer, toasts, approval cards, launch sequence (unchanged timing),
    onboarding, voice setup: tokens and surfaces only.

Empty / loading / error / offline / success follow one pattern each (as in ATLAS's proposal, with Prometheus's
look): line illustration + one real action; skeleton rows; error panel with the real message and Retry; offline
banner naming the feature; toast + highlight.

## 5. Implementation plan (after approval)
1. Tokens in `theme.py` + painted surfaces (`widgets.py`) + bundled fonts (spec change) + intensity setting.
2. Shell: top bar, sidebar with Engineering group, atmosphere, page transitions.
3. Home (with real `psutil`, experiment and activity data) → Engineering → Companion → the remaining pages.
4. Keep the window smoke test and `--self-test` green after every page; screenshots via
   `tools/renaissance_screens.py` at 1280×800, 1440×900, 1920×1080.
5. Performance: idle CPU of the window measured before/after (target: no increase above 1 % on the reference
   runner); sun shader frame budget unchanged.
6. Release as Prometheus 2.7 through the Windows build-and-install workflow.

## 6. Decisions requested from the owner
1. Engineering as an expandable sidebar group with Lab / Simulations / Experiments / Calculation studio / Project
   intelligence (recommended)?
2. Bundle Inter + JetBrains Mono (recommended; +~600 kB) or keep system fonts?
3. Dark-first with a high-contrast option (recommended) or also build a light theme?
4. Keep the native title bar (recommended) or custom window controls?

## 7. Owner decisions (2026-12-02)

* Engineering is an expandable navigation group (Lab, Simulations, Experiments, Calculation studio, Project intelligence).
* Inter (interface) and JetBrains Mono (code, engineering values, technical information) bundled, with their OFL
  licences included in the installer.
* Premium graphite and solar-gold theme by default, a high-contrast option, and a token system ready for a future light theme.
* Native Windows title bar; labelled sidebar with an optional, remembered compact mode.
* Complete layout reimagination.
* Refinements: solar identity without excessive glow, permanent embers or decorative gradients; **no Forge-mission
  statistic is labelled as project progress** (the Home panel now shows continuing work, needs-you and system state
  instead of a "projects on track" ring); the Engineering Lab is the flagship (real drawing, units, significant figures,
  provenance, reports); chart series always differ by colour and line; nothing implies hardware connectivity, active
  simulations or background execution without the real state (the Lab shows *Running* only while the worker thread runs,
  with an indeterminate bar, never an invented percentage).

## 8. Revised prototypes (v2)

The first prototypes were judged too flat; v2 follows the owner's references (Vision-style depth and charts for ATLAS;
the planet-horizon Home and a CAD-grade Engineering Lab for Prometheus). It is one interactive page
(`prototypes/prometheus.html`, also published privately for the owner: https://claude.ai/artifact/HMgTJ7731HcxMt9gHzrPYW) with a native Windows title bar, every major
screen, six states (normal, active, empty, loading, error, offline), three window sizes (1024×700, 1320×860,
1600×1000), both themes, both sidebar modes and three motion levels. Motion: staggered page entrance, chart draw-in,
progress fill, a canvas sun whose speed and colour follow the state shown, skeleton shimmer for loading; all off under
reduced motion. The prototype contains no app code; sample data follows the shape of the app's real records, and the Lab truss, its forces, reactions and deflected shape, and the trajectory chart and values, are the engineering lab’s real example runs.

| Screen / state | Name |
|---|---|
| ![home](prototypes/shots/prometheus-home.jpg) | `home` |
| ![chat](prototypes/shots/prometheus-chat.jpg) | `chat` |
| ![orbit](prototypes/shots/prometheus-orbit.jpg) | `orbit` |
| ![orbit-active](prototypes/shots/prometheus-orbit-active.jpg) | `orbit-active` (an approval is waiting; BUILD running) |
| ![orbit-error](prototypes/shots/prometheus-orbit-error.jpg) | `orbit-error` (model offline) |
| ![orbit-1024x700](prototypes/shots/prometheus-orbit-1024x700.jpg) | `orbit-1024x700` |
| ![orbit-spectacular](prototypes/shots/prometheus-orbit-spectacular.jpg) | `orbit-spectacular` (Spectacular motion) |
| ![orbit-1600x1000](prototypes/shots/prometheus-orbit-1600x1000.jpg) | `orbit-1600x1000` (Spectacular) |
| ![lab](prototypes/shots/prometheus-lab.jpg) | `lab` |
| ![sim](prototypes/shots/prometheus-sim.jpg) | `sim` |
| ![exp](prototypes/shots/prometheus-exp.jpg) | `exp` |
| ![calc](prototypes/shots/prometheus-calc.jpg) | `calc` |
| ![forge](prototypes/shots/prometheus-forge.jpg) | `forge` |
| ![ws](prototypes/shots/prometheus-ws.jpg) | `ws` |
| ![memory](prototypes/shots/prometheus-memory.jpg) | `memory` |
| ![obsidian](prototypes/shots/prometheus-obsidian.jpg) | `obsidian` |
| ![tasks](prototypes/shots/prometheus-tasks.jpg) | `tasks` |
| ![robot](prototypes/shots/prometheus-robot.jpg) | `robot` |
| ![reflection](prototypes/shots/prometheus-reflection.jpg) | `reflection` |
| ![shield](prototypes/shots/prometheus-shield.jpg) | `shield` |
| ![settings](prototypes/shots/prometheus-settings.jpg) | `settings` |
| ![home-active](prototypes/shots/prometheus-home-active.jpg) | `home-active` |
| ![home-empty](prototypes/shots/prometheus-home-empty.jpg) | `home-empty` |
| ![home-loading](prototypes/shots/prometheus-home-loading.jpg) | `home-loading` |
| ![home-error](prototypes/shots/prometheus-home-error.jpg) | `home-error` |
| ![home-offline](prototypes/shots/prometheus-home-offline.jpg) | `home-offline` |
| ![lab-active](prototypes/shots/prometheus-lab-active.jpg) | `lab-active` |
| ![lab-empty](prototypes/shots/prometheus-lab-empty.jpg) | `lab-empty` |
| ![lab-error](prototypes/shots/prometheus-lab-error.jpg) | `lab-error` |
| ![lab-offline](prototypes/shots/prometheus-lab-offline.jpg) | `lab-offline` |
| ![home-1024x700](prototypes/shots/prometheus-home-1024x700.jpg) | `home-1024x700` |
| ![home-1600x1000](prototypes/shots/prometheus-home-1600x1000.jpg) | `home-1600x1000` |
| ![lab-1024x700](prototypes/shots/prometheus-lab-1024x700.jpg) | `lab-1024x700` |
| ![lab-1600x1000](prototypes/shots/prometheus-lab-1600x1000.jpg) | `lab-1600x1000` |
| ![home-highcontrast](prototypes/shots/prometheus-home-highcontrast.jpg) | `home-highcontrast` |
| ![lab-highcontrast](prototypes/shots/prometheus-lab-highcontrast.jpg) | `lab-highcontrast` |
| ![home-compact](prototypes/shots/prometheus-home-compact.jpg) | `home-compact` |

### 8.1 Revision 2026-12-03: a living sun and a futuristic ORBIT

Owner feedback on v2: the sun should feel more complex and alive, and ORBIT more futuristic.

* **Sun** (Home hero, ORBIT core, Companion header, sidebar). Layered and animated:
  * three corona flame layers built from noise;
  * curved streamers;
  * prominence arches;
  * a granulated surface that drifts as the sun rotates, with limb darkening;
  * sunspots with umbra, penumbra and faculae, crossing the disc;
  * a chromosphere rim;
  * particles streaming outward.

  The sun runs faster, brighter and with small flares only while real work runs (active state). It dims to red when the model is offline. It draws one still frame under reduced motion. In the app this guides the existing GLSL shader in `gui_orb.py`; it is not a second renderer.
* **ORBIT** is now a solar command space:
  * deep space with parallax stars and a perspective grid floor up to a lit horizon;
  * the project plan's real phases (Understand, Build, Verify, Release) on tilted orbits around the sun, with done, current and open styles;
  * a radar sweep and rotating HUD rings around the core;
  * chamfered holographic panels (plan, approvals, live activity, next steps) with scanlines and a materialise entrance;
  * the stage track and plan telemetry;
  * curved data links from the Build node to Live activity and from the core to Approvals. Packets travel along these links only while work actually runs.

  On narrow windows the stage track keeps only the current stage's label. ORBIT is still the one screen where Spectacular motion applies.

### 8.2 Revision 2026-12-03 (second pass): a 3D ORBIT

Owner request: more complex, futuristic, sci-fi and spectacular.

* **ORBIT is now a 3D scene with a slowly drifting perspective camera.** Around the sun:
  * a rotating geodesic containment lattice swept by a scanning beam;
  * flowing magnetic field lines;
  * a 3D solar wind;
  * the plan phases as shaded planets lit from the sun. Each phase's **moons are its plan steps, lit when done**, so the scene shows real progress (Understand 2/2, Build 1/2, Verify 0/1, Release 0/1).
* **The current phase has a targeting reticle and a callout** stating its real status (for example "drag.py · waiting for your approval").
* **Also added:**
  * sonar rings across the floor, the sun's reflection on the floor, a galaxy band;
  * a third HUD ring around the core;
  * true scene readouts: camera azimuth and elevation, and time since the screen opened.
* **Opening ORBIT plays a start-up sequence:** the grid draws in, the orbits expand, the lattice builds, a shockwave passes, and the core state types out.
* **Panels:**
  * light traces run along their edges, and each has a corner bracket;
  * status lights follow real state: amber and blinking only while an approval waits;
  * Live activity now shows the last five test runs.
* **Spectacular only:** polar jets, an anamorphic lens streak with flare ghosts, colour fringing and film grain. The camera keeps orbiting.
* **Home sun:** gains magnetic loops and a thin orbit.
* **Sun everywhere:**
  * it breathes;
  * it has a hot core and a dark filament;
  * plasma bursts (coronal mass ejections) appear only while the active state is shown.
* **Honesty fixes to the sample data:** plan telemetry now says 3 of 6 steps done, matching the plan panel. In the active state the mission is described as waiting for approval rather than running, and only the approval link carries moving packets.
* **Reduced motion:** a single still frame, no start-up sequence. High contrast drops nebulae, lens effects and grain.
* **Performance** (headless Chromium in this container, software rendering, no GPU; a real GPU will be faster). Balanced ORBIT at 1320×860 holds a 16.7 ms median frame (60 fps). Spectacular at 1600×1000 has a 33 ms median frame.
  * Measured costs: a backdrop blur behind the panels over the moving canvas, and a blended full-screen grain, dominated the frame time.
  * The blur was removed, the grain is a static, unblended layer, the static space background is cached, wind strokes are batched, and the scene's pixel ratio is capped at 1.5.
  * The implementation will need the same budget checks on a real Windows PC.

## 9. Start-up sequence concepts (2026-12-03, awaiting the owner's choice)

The owner asked for a much bigger "birth of a sun" start-up. The interactive mockup is
`prototypes/prometheus-boot.html`. It plays each concept in the real window size, with the title bar, the boot checks
and the hand-off to Home. It has three versions: Cinematic, Everyday and Reduced motion. A "Model offline at start"
switch shows the failure path.

| Concept | Story | Cinematic | Everyday |
|---|---|---|---|
| **Stellar Genesis** (recommended) | A spark. A spiral nebula collapses into a protostar with polar jets. It ignites with a flash and a coloured shockwave. The sun is born and its orbits draw in. PROMETHEUS forms from embers. | 13.4 s | 2.6 s |
| **The Stolen Fire** | An ember falls behind a mountain ridge into a forge of rings inscribed ΠΡΟΜΗΘΕΥΣ · ΠΥΡ · ΤΕΧΝΗ. Three hammer strikes. The sun rises with god rays. The letters cool from white-hot to gold. | 13.6 s | 2.6 s |
| **Dyson Ignition** | A blueprint. A lattice builds node by node around the core while the pre-ignition checks run. A countdown, then ignition through the lattice. | 13.6 s | 2.4 s |

![Genesis ignition](prototypes/shots/boot/boot-genesis-ignition.jpg)
![Fire sunrise](prototypes/shots/boot/boot-fire-sunrise.jpg)
![Dyson ignition](prototypes/shots/boot/boot-dyson-ignition.jpg)

More stills are in `prototypes/shots/boot/`.

**Rules for every concept:**
* **When it plays:**
  * Cinematic plays on the first launch, once after an update, and from Settings.
  * Everyday plays on normal starts and can be switched off (the existing `launch_animation` setting).
  * Reduced motion shows a still frame, then a fade.
* **It never delays start-up:**
  * The window loads underneath.
  * Skip (click or Esc) jumps to the hand-off.
  * The sun lands exactly where the Home hero sun sits.
* **The boot lines are the real start-up checks:** state folder, memory, engineering lab, safety gate and model reachability. A failure is shown as such and Home opens in its error state.
* **"Created with love." appears only in the cinematic version.**
* **Implementation:**
  * extend the existing `gui_birth.py` GLSL shader and `app/ui/launch.py` overlay, with the QPainter fallback;
  * 60 fps at 1600×1000, measured on a real Windows PC;
  * optional sound, off by default.
* **Measured in the mockup:** 16.7 ms median frame (60 fps) at 1320×860 in this container's software renderer.
