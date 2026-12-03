# ATLAS — "Neural Command" UI transformation: proposal for review

**Status:** DIRECTION APPROVED (2026-12-02) with refinements; revised prototypes below await final sign-off before implementation. Originally: PROPOSAL (phases 1–3 of the transformation brief). Nothing here is implemented yet; implementation
starts only after the owner approves. **Baseline:** ATLAS 1.0.0 (+ the rail fit fix `2f01f62`).
**Prototypes:** `prototypes/atlas-*.png` (rendered from `prototypes/atlas.html`, sample data, labelled as such).

ATLAS and Prometheus get sibling design philosophies but separate design systems, code and assets. Nothing in this
document is shared with Prometheus.

---

## 1. Audit (phase 1)

### 1.1 Technical constraints that shape the design
* **Stack:** Tauri 2 + React 19 + Tailwind; design tokens already live in `src/styles/tokens.css`; every screen uses
  the primitives in `src/components/ui/primitives.tsx`. So the redesign is mostly a **token and primitive
  change plus per-screen layout work**, not a rewrite.
* **Renderers:** WebView2 on Windows (fast `backdrop-filter`), WebKitGTK on Linux (slow `backdrop-filter`, no DRI3 in
  CI). Glass must therefore have a **solid-fill fallback** chosen by a capability check and by the motion setting.
* **Existing settings to build on:** `appearance.theme` (dark/light), `appearance.motion` (system/full/reduced),
  `appearance.font_scale` (85–130 %); ORBIT's own visual settings (intensity, particles, depth, camera, cinematic,
  energy, sound).
* **Automated tests depend on labels, not looks:** the end-to-end suite clicks rail buttons by `aria-label`
  (Tasks, Siblings, Knowledge Vault, Trust Center, Specialists, Voice) and pages by content. Every label and
  `data-*` hook must survive. Window default 1320×860, minimum 760×560.
* **Real-state rule:** the avatar and ORBIT core already map only real states (voice phase, turn running,
  approvals, workflow). The redesign keeps that contract.

### 1.2 Screen inventory (what exists today)
| # | Screen / surface | Route / component | Real content and actions |
|---|---|---|---|
| 1 | Home (Command Center) | `home` · `features/home` | greeting, briefing (read aloud), today's priorities, coming up, projects + next step, missions, recent conversations, recently finished, status tiles, recap, customise |
| 2 | Companion (chat) | `companion` · `features/companion` | conversation list, thread with markdown/code/tables, live turn with tool activity and sources, composer (attachments of shared files, model picker, personality), regenerate, copy, budget prompt |
| 3 | ORBIT | `orbit` · `features/orbit` | sessions, plan versions, workflow steps, environments (Command/Design/Operations/Intelligence), panels, stage track, immersive HUD, voice talk |
| 4 | Projects + workspace | `projects` · `features/projects` | list, brief, next step, milestones, tasks, decisions, goals, requirements, blockers, notes, references, ORBIT sessions, activity, export |
| 5 | Tasks | `tasks` · `features/tasks` | quick entry, views (today/week/overdue/…), task details, subtasks, recurrence, reminders, schedule settings, history |
| 6 | Atlas Forge | `forge` · `features/forge` | folders, four disciplines, file tree, diff view, runs/terminal, git, change log + revert |
| 7 | Knowledge Vault | `vault` · `features/vault` | library, import, search with page citations, reader, re-index, move, remove |
| 8 | Files | `files` · `features/files` | workspace files, shared files (grants) |
| 9 | Memory | `memory` · `features/memory` | memories with provenance, review, edit, supersede, history, pinned, search |
| 10 | Atlas Map | `map` · `features/atlas-map` | graph of tasks/tools/memories, inspector |
| 11 | Specialists | `specialists` | teams, missions, results |
| 12 | Siblings | `siblings` | pairing with Prometheus, missions, avatar |
| 13 | Mission Control | `mission` | running/finished tasks, steps, approvals, emergency stop |
| 14 | Trust Center | `trust` | activity timeline by category/actor, what left the device |
| 15 | Integrations | `integrations` | providers (keys, tests, models), web search, catalogue |
| 16 | Voice | `voice` | engines, models download, devices, voice check, ring |
| 17 | Settings | `settings` | companion, routing, permissions, memory, projects, vault, limits, usage & budgets, appearance, desktop, data/backup |
| — | Overlays | app shell | first-launch sequence, onboarding, command palette (Ctrl+K), approval dock, notification bell/centre, focus bar, voice bar, toasts, dialogs, tooltips, error boundary |

### 1.3 Gaps between the mockup and reality (and how the proposal handles them)
| Mockup element | Reality | Proposal |
|---|---|---|
| Labelled sidebar: Home, Projects, Missions, Forge, ORBIT, Voice, Memory, Research, Tasks, Settings | 10 sections exist; 17 pages | **Labelled sidebar with the 10 sections; sections with several pages expand inline** (e.g. Research → Knowledge Vault, Files). Collapsible to the 1.0 icon rail. All page labels kept |
| "Ask ATLAS anything… Ctrl+K" | Command palette (Ctrl+K) exists | Top bar search field **opens the palette**; typing a question there starts a conversation (palette already has "New conversation") |
| Mic button in the top bar | Push-to-talk exists (Ctrl+Shift+Space) | Real button bound to `voice.toggleListening`; disabled with the existing explanation when speech recognition is not set up |
| Second top-bar icon (screen/expand) | ORBIT immersive exists | "Enter ORBIT immersive" button; omitted on pages where it makes no sense |
| Custom window controls | Native title bar today | **Keep the native title bar** in this phase (Windows snap, accessibility, drag regions); revisit later |
| Welcome hero with the core | Emblem + greeting exist | Hero with the **real voice ring / core** (state-driven), greeting, primary "View your projects" |
| "Active Projects 3 ↑+1" + progress | `project_summaries` | Count of active projects; "+N this week" from real `created_at`; bar = milestones reached / total across them |
| "Pending Tasks 7 · Due soon" | todo counts | open tasks; "N due today / overdue" from real counts |
| Recent Activity | audit events + project activity | Last 5 real events (project record added, mission completed, memory approved …) |
| System Status: AI Providers, Voice Engine, Memory, ORBIT "Online" | provider health, voice status, memory setting exist; ORBIT has no "online" | AI provider (real health and name), Voice (ready / not set up), Memory (on/off, count), **Approvals waiting** instead of a fake "ORBIT online" |
| Quick actions: Continue Project, Run a Mission, Open ORBIT, Launch Forge | all exist | Four real actions; "Continue project" uses the most recently updated project |
| Right "ATLAS UI FEATURES" column | marketing copy, not app UI | **Not built** |
| Missions page | Mission Control + specialist/sibling missions + ORBIT workflows | "Missions" label in the sidebar = Mission Control (activity section keeps Trust Center) |

---

## 2. Design system (phase 2)

### 2.1 Colour tokens (dark, default)
| Token | Value | Use |
|---|---|---|
| `--bg-void` | `#030712` | window background (behind atmosphere) |
| `--bg-0` | `#060B1A` | sidebar, deepest panels |
| `--bg-1` | `#0A1226` | page surface |
| `--glass-1` | `rgba(14, 26, 54, 0.62)` | standard glass panel (solid fallback `#0E1A36`) |
| `--glass-2` | `rgba(20, 36, 72, 0.72)` | raised glass: hover, menus (fallback `#142448`) |
| `--line-1` | `rgba(96, 165, 250, 0.14)` | hairlines |
| `--line-glow` | `rgba(56, 189, 248, 0.45)` | focused/active panel edge |
| `--accent` | `#38BDF8` | electric blue: primary actions, active nav |
| `--accent-strong` | `#7DD3FC` | text on dark accent surfaces |
| `--cyan` | `#22D3EE` | live states (listening, running) |
| `--indigo` | `#818CF8` | controlled secondary: Intelligence, ideas, memory |
| `--text-1 / 2 / 3` | `#EAF2FF / #A9B8D6 / #6E7FA3` | text hierarchy (contrast ≥ 4.5:1 on `--glass-1` for text-1/2) |
| `--ok / warn / err` | `#34D399 / #FBBF24 / #F87171` | status only; never decoration |

**Light theme** (exists today, kept): same structure, `--bg-1 #F4F7FD`, glass `rgba(255,255,255,0.72)`, accent
`#0284C7` (AA on white), no atmosphere particles. **Gold never appears in ATLAS** (that is Prometheus's).

### 2.2 Typography
* UI: **Inter** 13/14/16 px body; **Sora** for display (greeting 34 px, page titles 24 px, section eyebrows 11 px
  uppercase, tracking 0.18em). Both are already bundled through `@fontsource-variable` (no network fonts, no new
  dependency).
* Numbers: tabular figures for counts and times. Code: JetBrains Mono (bundled).
* `appearance.font_scale` scales the root size, so every layout uses `rem`.

### 2.3 Space, radius, elevation
4-px grid (4, 8, 12, 16, 20, 24, 32, 40). Radius 8 (controls), 14 (panels), 20 (hero). Elevation is expressed by
**light, not shadow**: glass level + an inner top highlight (`inset 0 1px 0 rgba(255,255,255,.06)`) + a soft outer
glow only for the focused/active panel.

### 2.4 Surfaces
| Surface | Recipe |
|---|---|
| Atmosphere | page background: radial navy gradients + one faint neural-network layer (static SVG) + slow particles (canvas, ≤ 60 dots, paused when hidden or reduced motion) |
| Glass panel | `--glass-1`, 1 px `--line-1` border, `backdrop-filter: blur(14px) saturate(1.2)` where supported and motion ≠ reduced; otherwise solid fallback |
| Hero | larger radius, inner radial light behind the core, no blur (the core is the light source) |
| Stat card | glass + top accent stripe whose length is the real ratio (e.g. milestones reached) |
| Approval card | glass with warm amber edge (status colour, not brand), reversible/irreversible row as built in 1.0 |

### 2.5 Iconography
Lucide (already used), 1.75 stroke, 18 px in nav, 16 px inline. Section icons stay as in 1.0 so muscle memory holds.
Glow on icons only for the active nav item.

### 2.6 Motion tokens
| Token | Value | Use |
|---|---|---|
| `--dur-instant` | 90 ms | hover colour |
| `--dur-fast` | 160 ms | press, toggles |
| `--dur-base` | 240 ms | panel expand/collapse, menus |
| `--dur-page` | 360 ms | page transition (fade + 8 px rise) |
| `--dur-cinematic` | 900–1600 ms | ORBIT entry/exit, first launch only |
| `--ease-out` | `cubic-bezier(.2,.8,.2,1)` | entrances |
| `--ease-in-out` | `cubic-bezier(.65,0,.35,1)` | layout changes |

**Intensity** (new appearance setting, reusing ORBIT's vocabulary): *Subtle* (no particles, no glow pulse),
*Balanced* (default), *Spectacular* (particles + ambient light drift). **Reduced motion** (system or setting)
removes all movement except opacity changes ≤ 160 ms; the core shows state with colour and a static ring.

### 2.7 Interaction states
Every control: default, hover (+glass level, 90 ms), focus-visible (2 px `--accent` ring + 2 px offset, always
visible on keyboard), active/pressed (scale .98), disabled (40 % opacity + a tooltip that says *why*), loading
(inline spinner that replaces the icon, label kept).

---

## 3. Component inventory

| Component | Exists as | Change |
|---|---|---|
| App shell | `app/Shell.tsx` | add top bar (search → palette, mic, immersive), atmosphere layer, page transition |
| Sidebar | `app/Rail.tsx` (icon rail, 10 sections) | **labelled sidebar** (232 px) with sections, inline sub-pages, approval badge, emergency stop, user/status footer ("Online · You're all set!" only when the provider check passes); collapse to the 76 px rail (setting, remembered) |
| Top bar | — | new: search field (opens palette), mic (real voice), notifications bell (moved from rail), immersive |
| Button / IconButton | primitives | glass secondary, glowing primary, focus ring tokens |
| Input / Textarea / Select / Switch / Segmented | primitives | glass fields, consistent 36 px height |
| Panel | primitives | glass recipe + fallback |
| StatCard | — (Home tiles) | new primitive: label, value, real ratio stripe, detail, action |
| ActivityList | Home/Trust lists | new primitive: icon by category, text, relative time |
| QuickAction | — | new primitive: icon tile + title + subtitle + arrow, whole card is one button |
| PageHeader | primitives | eyebrow + display title + actions; optional breadcrumb |
| Badge / StatusPill | primitives | token colours; StatusPill gets a live dot only for real live states |
| EmptyState / ErrorNote / Skeleton | primitives | illustration line-art in accent; skeleton shimmer off under reduced motion |
| Dialog / ConfirmDialog | `ui/dialog.tsx` | glass, 240 ms scale-in |
| Tooltip | Radix | glass-2 |
| Toast / Notification centre | sonner + `NotificationBell` | glass, category colour edge |
| ApprovalCard / ApprovalDock | components | glass + amber edge; layout unchanged (facts from 1.0 kept) |
| Markdown / code | `Markdown.tsx` | code blocks on `--bg-0`, copy button |
| Core / avatar | `Emblem`, `VoiceRing`, ORBIT core | Home hero uses the **VoiceRing + core** at 220 px; states only from real signals |

---

## 4. Screen-by-screen plan (phase 3)

Each screen keeps its route, labels, data and actions. "Layout" is the change; "states" lists what must be designed.

1. **Home** (prototype `atlas-home.png`) — hero (core, greeting, date, "View your projects") left; two stat cards
   right (Active projects, Pending tasks); row: Recent activity, System status; row: four quick actions; below
   (scroll): today's priorities, coming up, recent conversations, recently finished, briefing (all existing
   cards, restyled). Customise keeps every show/hide switch. *States:* first run (no projects/tasks: stat cards
   show 0 with "Create your first project"), provider down (status row red, action "Open Integrations").
2. **Companion** (prototype `atlas-companion.png`) — three columns: conversations (glass list, project filter),
   thread (max 760 px reading width, assistant messages on glass, user messages accent-tinted), context drawer
   (sources, memories used, tools, route reason — all already sent in `TurnEvent::Started`). Composer as a
   floating glass bar with model/personality chips and mic. *States:* streaming (cursor + core THINKING in the
   header), tool running (inline activity row), approval needed (card in thread + dock), error (inline retry),
   offline (composer disabled with reason).
3. **ORBIT** — keeps its universe; adopts the new tokens and the top bar's immersive control; non-immersive header
   becomes a slim glass strip. No functional change.
4. **Projects + workspace** (prototype `atlas-project.png`) — list as glass cards with progress stripe and next step;
   workspace: hero row (brief + next step + progress), then milestones/tasks, decisions, goals/requirements;
   right column blockers, ORBIT, notes, references, activity (1.0 content).
5. **Tasks** — split view: views list + task list + details drawer; quick-entry bar at top styled like the composer.
6. **Forge** — IDE-like three panes (tree, editor/diff, runs/terminal) on `--bg-0` for density; discipline switch as a
   segmented control with each discipline's permission summary.
7. **Knowledge Vault / Files** (Research) — library grid with format badges; search results with page citations as
   glass rows; reader full-height.
8. **Memory / Atlas Map** — memory list with provenance chips (confirmed, inferred, needs review) in indigo; map
   canvas on atmosphere, inspector as glass side panel.
9. **Mission Control / Trust Center** (Activity) — timeline with category colours, filters as chips, emergency stop
   prominent in Mission Control.
10. **Specialists / Siblings** (Intelligence) — team cards, mission result panels.
11. **Integrations / Voice / Settings** — settings as a two-pane layout (section list + form); provider cards with
    health; Voice page with the ring live preview. New appearance controls: *Animation intensity*, *Glass effects*
    (auto/on/off), *Sidebar* (labelled/compact).
12. **Overlays** — command palette (glass, sections, keyboard first), approval dock, notification centre, focus bar,
    voice bar, toasts, dialogs, first-launch (unchanged sequence, new tokens).

**Empty / loading / error / offline / success** — one pattern each, used everywhere: empty = line illustration +
one sentence + one real action; loading = skeleton matching the final layout (no spinner pages); error = ErrorNote
with the real message and Retry; offline = banner at the top of the page saying which feature needs the network;
success = toast + the item highlighted for 1.2 s.

## 5. Implementation plan (after approval)
1. Tokens + glass primitives + capability check (+ unit tests for fallback choice).
2. Shell: sidebar (labelled/compact), top bar, atmosphere, page transitions, intensity setting.
3. Home → Companion → Projects → Tasks → the remaining pages, one commit each, screenshots per screen.
4. Accessibility: axe audit in the e2e suite (exists) must stay at zero serious/critical; keyboard pass; contrast check
   of tokens (script).
5. Performance budget: 60 fps idle on the default window in WebView2; particles off automatically on low-power or
   when the window is hidden; measure first paint and memory before/after.
6. Release as ATLAS 1.1 through the existing gates.

## 6. Decisions requested from the owner
1. Labelled sidebar by default (mockup) with a compact option — **recommended** — or keep the icon rail default?
2. Keep the native title bar (recommended) or move to custom window controls as in the mockup?
3. Animation intensity default: *Balanced* (recommended) or *Spectacular* as in the mockup?

## 7. Owner decisions (2026-12-02)

* Labelled sidebar by default, optional compact icon mode, remembered per computer.
* Native Windows title bar; the app customises its content only.
* Animation *Balanced* by default; *Spectacular* optional (ORBIT is where spectacular motion belongs); reduced motion supported and following Windows.
* Both existing themes (dark and light) preserved.
* Complete layout reimagination; every route, action, accessibility label and test hook preserved.
* Refinements: subtle glass (no excessive blur, glow, particles or decorative gradients); a Home hero that complements the
  information rather than dominating it; strict project-context isolation, opt-out controls and transparency about what
  is sent to providers; real application state and visual presentation strictly separate.

## 8. Revised prototypes (v2)

The first prototypes were judged too flat; v2 follows the owner's references (Vision-style depth and charts for ATLAS;
the planet-horizon Home and a CAD-grade Engineering Lab for Prometheus). It is one interactive page
(`prototypes/atlas.html`, also published privately for the owner: https://claude.ai/artifact/HGjzPKZZpbekcBJ7zSwntY) with a native Windows title bar, every major
screen, six states (normal, active, empty, loading, error, offline), three window sizes (1024×700, 1320×860,
1600×1000), both themes, both sidebar modes and three motion levels. Motion: staggered page entrance, chart draw-in,
progress fill, a canvas neural core whose speed and colour follow the state shown, skeleton shimmer for loading; all off under
reduced motion. The prototype contains no app code; sample data follows the shape of the app's real records.

| Screen / state | Name |
|---|---|
| ![home](prototypes/shots/atlas-home.jpg) | `home` |
| ![companion](prototypes/shots/atlas-companion.jpg) | `companion` |
| ![orbit](prototypes/shots/atlas-orbit.jpg) | `orbit` |
| ![projects](prototypes/shots/atlas-projects.jpg) | `projects` |
| ![project](prototypes/shots/atlas-project.jpg) | `project` |
| ![tasks](prototypes/shots/atlas-tasks.jpg) | `tasks` |
| ![forge](prototypes/shots/atlas-forge.jpg) | `forge` |
| ![vault](prototypes/shots/atlas-vault.jpg) | `vault` |
| ![memory](prototypes/shots/atlas-memory.jpg) | `memory` |
| ![missions](prototypes/shots/atlas-missions.jpg) | `missions` |
| ![trust](prototypes/shots/atlas-trust.jpg) | `trust` |
| ![integrations](prototypes/shots/atlas-integrations.jpg) | `integrations` |
| ![voice](prototypes/shots/atlas-voice.jpg) | `voice` |
| ![settings](prototypes/shots/atlas-settings.jpg) | `settings` |
| ![home-active](prototypes/shots/atlas-home-active.jpg) | `home-active` |
| ![home-empty](prototypes/shots/atlas-home-empty.jpg) | `home-empty` |
| ![home-loading](prototypes/shots/atlas-home-loading.jpg) | `home-loading` |
| ![home-error](prototypes/shots/atlas-home-error.jpg) | `home-error` |
| ![home-offline](prototypes/shots/atlas-home-offline.jpg) | `home-offline` |
| ![companion-active](prototypes/shots/atlas-companion-active.jpg) | `companion-active` |
| ![companion-empty](prototypes/shots/atlas-companion-empty.jpg) | `companion-empty` |
| ![companion-error](prototypes/shots/atlas-companion-error.jpg) | `companion-error` |
| ![companion-offline](prototypes/shots/atlas-companion-offline.jpg) | `companion-offline` |
| ![home-1024x700](prototypes/shots/atlas-home-1024x700.jpg) | `home-1024x700` |
| ![home-1600x1000](prototypes/shots/atlas-home-1600x1000.jpg) | `home-1600x1000` |
| ![companion-1024x700](prototypes/shots/atlas-companion-1024x700.jpg) | `companion-1024x700` |
| ![home-light](prototypes/shots/atlas-home-light.jpg) | `home-light` |
| ![companion-light](prototypes/shots/atlas-companion-light.jpg) | `companion-light` |
| ![home-compact](prototypes/shots/atlas-home-compact.jpg) | `home-compact` |

## 9. Start-up sequence concepts (2026-12-03, awaiting the owner's choice)

The owner asked for a big, eye-catching start-up. The interactive mockup is `prototypes/atlas-boot.html`. It plays each
concept in the real window with the title bar, the start-up checks and the hand-off to Home. It has three versions:
Cinematic, Everyday and Reduced motion. A "No network at start" switch shows the offline path.

The cinematic version replaces today's first-launch introduction (`features/first-launch`). It keeps
"Created with love." and "Welcome. I'm Atlas. It's good to finally meet you." exactly as written, with the same reading
time (4.3 s and 3.8 s).

| Concept | Story | Cinematic | Everyday |
|---|---|---|---|
| **Neural Genesis** (recommended) | One neuron pulses. Synapses branch across the window with signals racing along them. Every branch tip is pulled into the neural core. Its rings snap on, a hex wave runs out, and ATLAS decodes letter by letter. | 16.4 s | 2.7 s |
| **Holding the Sky** | Constellations draw in. The rings of an armillary sphere (equator, meridians, the ecliptic at 23.44°, both tropics) fly in and lock one by one. The stars are gathered onto the sphere, which rests on a ring of light. | 16.4 s | 2.6 s |
| **Command Uplink** | A scan line, a hex grid and the self-check. A wireframe globe forms and uplink arcs report each service's real state (not set, not running and offline shown as such). Holographic panels unfold into the exact Home card positions. | 16.4 s | 2.7 s |

![Neural Genesis synapses](prototypes/shots/boot/boot-neural-synapses.jpg)
![Holding the Sky](prototypes/shots/boot/boot-sky-held.jpg)
![Command Uplink, offline](prototypes/shots/boot/boot-uplink-offline.jpg)

More stills are in `prototypes/shots/boot/`.

**Rules for every concept:**
* **When it plays:**
  * Cinematic plays on the first launch, once after a major update, and from Settings.
  * Everyday (new, about 2.6–2.7 s, no words except the name) plays on normal launches and can be switched off.
  * It does not play when ATLAS is restored from the tray or opened with the shortcut.
  * Reduced motion shows the settled scene, the words with their full reading time, then a fade.
* **It never delays start-up:**
  * Data loads underneath.
  * Click, Esc, Space or Enter skips. Skipping the first-launch introduction still counts as seen.
  * The core lands exactly on the Home hero core.
* **The check lines come from the start-up self-check.** Nothing is called just to decorate the intro: "key stored" means a key is in the vault, not that a provider was contacted.
* **Implementation:**
  * WebGL in the existing React overlay with a canvas 2D fallback;
  * `sequence.ts` stays the pure, tested phase model;
  * no shared code or assets with Prometheus;
  * 60 fps at 1600×1000, measured on a real Windows PC.
* **Measured in the mockup:** 16.7 ms median frame at 1320×860 in this container's software renderer. Command Uplink has occasional 33 ms frames from its full-window hex grid, which the implementation should cache.
