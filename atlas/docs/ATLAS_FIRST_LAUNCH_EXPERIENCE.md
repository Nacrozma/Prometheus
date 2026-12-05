# First-launch experience: Neural Genesis

What Atlas plays the first time it opens and, much shorter, at every start after that. Neural
Genesis replaced the Stage 1 (0.3.0) globe introduction in 1.1.0 (released 2026-12-05). It is a port of concept 1 in
`docs/redesign/prototypes/atlas-boot.html`.

## The story (full version)

| Time | Phase | On screen |
|---|---|---|
| 0.0 s | pulse | A single neuron fires twice in the dark; stars fade in |
| 0.9 s | synapses | Synapses branch out to every edge of the window; two signals race along them |
| 3.4 s | converge | Every branch tip is pulled back into the centre and becomes a point of the neural core |
| 5.2 s | online | The core links up; rings form; a chromatic shockwave and a hex wave pass through the window |
| 5.8 s | (online) | Atlas's chevron draws itself in and ATLAS decodes letter by letter; then "Your intelligent co-pilot" |
| 7.0 s | dedication | **Created with love.** (4.3 s to read) |
| 11.3 s | welcome | Welcome. I'm Atlas. It's good to finally meet you. (3.8 s) |
| 15.1 s | leaving | The core settles and the scene fades; the app is already underneath |
| 16.4 s | done | Onboarding (first install) or the app (upgrade) |

![Synapses](screenshots/neural-genesis/a-synapses.jpg)
![Core online](screenshots/neural-genesis/b-online.jpg)
![Dedication](screenshots/neural-genesis/c-dedication.jpg)
![Welcome](screenshots/neural-genesis/d-welcome.jpg)

**The words:**
* The dedication is exactly `Created with love.` It is not translated, personalised or logged.
* The welcome line is exactly as written and never uses the owner's name; the owner chose this.
* Both strings are constants in `src/features/first-launch/sequence.ts`, and tests check them
  character for character.
* They are page text (a polite live region), not drawn on the canvas, so screen readers announce them.
* **One line at a time:** the dedication fades out in 0.5 s and the welcome fades in only after a 0.35 s
  pause. The two never overlap on screen; the old version crossfaded them in the same spot.

Atlas's electric-blue voice ring surrounds the core while the words show. It moves only with real
audio: when a voice is installed (usually on a replay), Atlas speaks the welcome aloud and the scene
waits for the sentence to finish (at most 8 s longer). On a first launch no voice is installed, so the
ring rests in its idle glow.

## Three versions

| Version | When | What |
|---|---|---|
| Full | First launch; Settings → About → Introduction → Replay | The whole 16.4 s story with the words |
| Everyday | Every later start, if Settings → Desktop → Start-up animation is on (default) | The same story compressed to **2.7 s**: pulse, synapses, convergence, core online, ATLAS, hand-off. No words, no voice |
| Reduced motion | OS or Atlas set to reduced motion | Full: a still frame of the finished core and name while the words change with the same reading times (8.5 s). Everyday: does not play at all |

The everyday version maps real time onto the story's key moments (`EVERYDAY_SEGMENTS` in
`sequence.ts`), so it is the same picture, not a separate animation.

![Everyday start-up at 1.15 s](screenshots/neural-genesis/e-everyday.jpg)
![Reduced motion](screenshots/neural-genesis/f-reduced.jpg)

## Rules

| Requirement | How |
|---|---|
| Runs once | The core stores `first_launch.completed_at` when the full introduction ends or is skipped. `settings_update` cannot change it; only the `first_launch_complete` command can set it, once. Replays and the everyday start-up record nothing. |
| Upgrades | An installation without a completion time sees the full introduction once. An upgrade from 1.0.x has one, so it gets the everyday start-up. |
| Everyday setting | `desktop.startup_animation` (Rust and zod default `true`, so older settings files turn it on). It is decided once when Atlas opens. |
| Started hidden | The everyday start-up does not play when the window is not visible at startup (started in the tray). |
| Skip | A Skip button (Tab reaches it) and Esc, at any moment. The scene fades out in 0.45 s (at once with reduced motion). |
| Never blocks startup | It sits above the app, which loads normally and is inert underneath. If recording completion fails, the app opens anyway and the introduction plays next launch. |
| Closed part-way | Nothing is recorded, so the full introduction plays again from the start next time. |
| Window size and DPI | The picture is laid out in a 1320×829 design space fitted to the window, and the synapses are regrown for each window shape so they still reach every edge. The canvas renders at the screen's pixel ratio (capped at 2). Text sizes use `clamp()`. |
| Offline, no keys | No network or provider is involved. |
| Privacy | The dedication never appears in notifications, diagnostics or the audit log. The audit event is `intro.completed`, with no text. |
| Accessibility | A labelled region ("Introduction", or "Atlas is starting" for the everyday version); the canvas is hidden from assistive technology; words that have faded out leave the accessibility tree. |

**Not carried over from the mockup, on purpose:**
* The mockup's boot-check lines ("memory: OK" and so on). Atlas doesn't run those checks while the scene
  plays, and the scene must not imply state that doesn't exist.
* The core flying into a Home hero. Home has no hero core yet, so the core settles in place and fades.

## Performance

Measured in headless Chromium (software rendering, 1320×829, pixel ratio 1) with `requestAnimationFrame`:
median frame 16.7 ms and 95th percentile 16.8 ms across the full story, so it holds 60 fps. No console
errors. Not yet measured on the target Windows PC.

## Code

* `src/features/first-launch/sequence.ts`: timelines (full, reduced, everyday), phases, the
  concept-time mapping, start-up decisions and the two strings (pure).
* `src/features/first-launch/neuralGenesis.ts`: the canvas renderer (stateless about time: `draw(ct, rt)`).
* `src/features/first-launch/FirstLaunch.tsx`: the three modes, words, voice ring, Skip, Esc, completion.
* `src/app/App.tsx`: decides once at startup between the introduction, the everyday start-up and nothing.
* `src/features/desktop/DesktopSettings.tsx`: the Start-up animation switch.
* `core/src/desktop.rs` (`startup_animation`), `core/src/settings.rs` (`FirstLaunchState`),
  `core/src/app.rs` (`complete_first_launch`, and `update_settings` keeping the state core-owned).

## Tests

| Test | Checks |
|---|---|
| `tests/unit/first-launch.test.tsx` | Exact strings; phase order; reading times of exactly 4.3 s and 3.8 s; one line at a time; the picture stays in step with a held or skipped phase; everyday timing (2.7 s, phases shown) and when it plays; plays through and records once; Skip and Esc; replay and everyday record nothing; reduced-motion still scene; everyday never plays with reduced motion; a recording failure never blocks |
| `startup_animation_defaults_on_including_for_older_settings_files` (Rust) | The setting defaults on, including in settings files written before it existed |
| `the_introduction_is_recorded_once_and_settings_updates_cannot_reset_it` (Rust) | Idempotent completion; the UI cannot clear or forge it |
| e2e "the introduction plays once on first launch…" | Real app: the dedication is exactly as written; the welcome follows; one line at a time; it ends by itself; the core records it; a reload plays the everyday start-up (no words) and it ends by itself |
| e2e "…the introduction replays as a still scene under reduced motion" | Replay from Settings → About; `data-reduced="true"`; Esc skips |
| e2e desktop settings | The Start-up animation switch is on by default and the core saves it off and on |

**Still needs a person:** watching both versions on the target Windows PC (timing, feel, text
rendering at that DPI). Automated tests check behaviour, not taste.
