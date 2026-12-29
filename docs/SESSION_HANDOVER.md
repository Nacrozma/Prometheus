# Session handover (Prometheus)

## Run and test
* Run: `pip install -r requirements.txt` then `python -m app` (set `PROMETHEUS_HOME`/`PROMETHEUS_WORKSPACE`
  to throwaway folders when testing).
* Tests: `python -m pytest tests -q` (about 1050 pass, 4 skipped by design; also run on every push by `prometheus-tests.yml`). Window smoke test is in `tests/test_desktop_app.py`.
* Screenshots: `xvfb-run -s "-screen 0 1600x1000x24" python tools/renaissance_screens.py docs/screenshots/renaissance [names]`.
  Cockpit: `xvfb-run -a -s "-screen 0 1920x1200x24" python tools/cockpit_screens.py docs/screenshots/prometheus-command`
  (do not run while another Prometheus instance is open: the single-instance lock makes it exit silently).

## Done (Renaissance)
Design system, shell, Home, search, conversations, solar avatar, memory controls, Forge disciplines,
workspace, engineering, tasks, reflection, trust, provider tests, export, onboarding, docs, 24 screenshots.

## Done (experience-first pass)
UX audit; per-screen experiences (Home welcome, immersive Companion, Memory library + inspector + review,
Engineering workbench + project intelligence, Forge mission studio, Workspace explorer, Planner, Obsidian
reader, Robot arm lab, Reflection insights with charts, Trust oversight timeline, Settings rail); toasts;
activity centre; intent-based navigation; 31 screenshots at three sizes; UX specs, interaction guide,
visual QA.

## Done (Second Birth)
Launch sequence (`app/ui/launch.py`, reusing `gui_birth.py`), avatar signs per state (`app/ui/avatar_overlay.py`,
PAUSED for approvals), approval cards (`app/services/approval.py`), memory map (`app/ui/memory_map.py`,
`memory_ops.graph`), grouped search, mission diffs, secure-storage explanation (`credentials.explain_unavailable`),
~ paths, arm technical output, engineering copy; 40 screenshots; docs: SECOND_BIRTH_AUDIT, PRODUCT_EXPERIENCE,
PAGE_SPECIFICATIONS (renamed from UX_SPECIFICATIONS), MOTION_SYSTEM, LAUNCH_ANIMATION, AVATAR_SYSTEM,
ACCESSIBILITY, and updates to DESIGN_SYSTEM, VISUAL_QA, TEST_REPORT.

## Done (ORBIT, 2026-11-19)
Commits `5030ec1` (Prometheus ORBIT) and `5576fd7` (Atlas ORBIT, `atlas/` only), pushed; docs commit follows.
Prometheus: `app/services/orbit.py` (plans, versions, edits, workflow state machine, recovery, JSON store
`<data>/orbit/`), `app/services/orbit_voice.py` (turn-taking), `app/ui/pages/orbit.py` (stage, outline, transcript,
voice, workflow controls, versions), PLANNING/EXECUTING avatar states, nav + Ctrl+Shift+O / Ctrl+Shift+Space +
immersive + palette + `/orbit`, settings `orbit_*`, Companion Esc scoped to the Companion. Tests:
`tests/test_orbit.py` + smoke checks; screenshots `tools/orbit_screens.py` → `docs/screenshots/orbit/`.
Atlas: `core/src/orbit.rs` (rules in the core), schema 10, engine `orbit_session` context, 7 Tauri commands,
`src/features/orbit/*`, route/rail/immersive; Rust + vitest tests pass. Atlas page not visually checked.

## ORBIT universe (2026-11-20) — Prometheus 2.4.0, ATLAS 0.6.0
New: `app/services/orbit_space.py`, `orbit_motion.py`, `orbit_sound.py`, `app/ui/orbit_universe.py`; ATLAS
`src/features/orbit/orbitSpace.ts`, `OrbitSpace.tsx`, core actions mark_reviewed/mark_complete/set_layout, visual
harness `atlas/tests/visual/orbit-shots.mjs` (run `npx vite --port 5179` first). Fixed the ATLAS 0.5.0 ORBIT
infinite re-render. Report: `docs/ORBIT_UNIVERSE_REPORT.md`. Owner asked: commit and push once CI is done without
waiting for approval; publish when every check passes (CLAUDE.md §20).
Note: the session disk filled once from `atlas/target` (25 GB of stale test binaries); stale binaries were deleted.

## Engineering evolution (2026-11-21) — Prometheus 2.6.0
Owner's master prompt "Prometheus Engineering Evolution". Done in software (phases 0–7): audit
(`docs/ENGINEERING_AUDIT.md`); firmware boots DISARMED + deliberate arm + optional NC hardware e-stop loop (sketch,
`FirmwareSim`, tests); `eng/` package (calibration, hil, arm_dynamics, arm_benchmark, gesture_lab, structures, machine,
optimize, atmosphere, compressible, propulsion, trajectory, control, uncertainty, experiments, plots, report, registry);
`engineering_lab` tool + system-prompt guidance; Engineering → Engineering lab (`app/ui/eng_lab.py`); 13 scalar eng
calculators in the calculation studio; `docs/VALIDATION.md`, `docs/ENGINEERING_JOURNAL.md`, `docs/hardware/ARM_BRINGUP.md`;
benchmark plots `python tools/eng_benchmarks.py` → `docs/validation/`; lab screenshots `tools/eng_screens.py` →
`docs/screenshots/engineering/`.
* Not done / pending physical: everything in VALIDATION.md "Known gaps" (no board, servo, camera or instrument here).
* Software follow-ups: event-locate atmosphere layer crossings in `eng/trajectory.py` (restores 4th order with drag);
  CAD import (only parameterised geometry exists; no CAD file reader — not promised); gesture filter tuning waits for
  real recordings; frame elements have no internal hinges; no 6-DOF.
* **Published** 2.6.0 (commit `c140050`, all Windows checks passed), installer SHA-256 `6e18bc6e6fbba8b86e646c684e321e60f397005b9563bf81ade668cce36ea45d`.
* Next action: the owner's physical bring-up (ARM_BRINGUP.md §3-4, then `python -m eng.hil --port ... --servo-power-disconnected`).
* Experiment data lives in `<data>/engineering/` (experiments/, reports/, arm_calibration.json, arm_benchmark_sheet.csv).

## ORBIT reference look (2026-11-20) — Prometheus 2.5.0, ATLAS 0.7.0
The owner sent a reference image (particle torus, geodesic sphere, curved links, chamfered panels with actions,
full-screen HUD). Built in both, from real data only:
* Prometheus: `orbit_motion.py` geometry (torus, geodesic, rotate, curve_ctrl, bezier, torus_count);
  `orbit_universe.py` CoreFX torus + shell, curved links/pulses, chamfered `HoloPanel.paintEvent` + `paint_icon` +
  `add_action`, `StageTrack`, `Hud` (reserve band for panels), `caption_text`; page: `_panel_action`
  (compare_ideas → real message, add_idea / set_field brief → plan versions), immersive hides rows and shows the HUD,
  *Conversation* toggles the right column. `orbit.py`: add_idea / remove_idea / brief edits + "add idea:" command.
* Fixed: delayed materialise animation starting after a resize (panels misplaced); automatic geometry changes were
  being saved as the owner's layout (now only grip resizes persist).
* ATLAS: core `Edit::AddIdea/RemoveIdea/SetBrief` (+ test), parseCommand "add idea:" / "remove idea",
  `orbitUniverse.ts` (renamed from `orbitSpace.ts`: it collided with `OrbitSpace.tsx` on Windows and broke the 0.6.0
  release build; `tests/unit/filenames.test.ts` now guards this), canvas torus/shell/curves, chamfered panels with
  lucide icons and actions (inline editors), immersive HUD (`hud` prop) and caption in `Orbit.tsx`.
* **Published:** Prometheus 2.5.0 (run 20, SHA-256 `79446b8b976842861d46cc833305b49108c10e5b2fedfdc3220f5625cddb6dd5`) and ATLAS 0.7.0 (atlas-release run 12, commit `53fa7e2`, setup SHA-256 `2745acc62f7cf8f038c17431d73cff3217a8b537979b158a86e6bfae8a476cf8`, MSI `bd6ccca2da0c101825dc3edef2f9ca66728091133ed064c1781720001fe23a69`). Run 11 failed because the first casing guard used Node APIs absent from the app tsconfig; always check with `pnpm typecheck` (tsc -b), not `tsc -p`.
* ATLAS 0.6.0 was never published (release run 9: Forge test 10 s timeout on Windows → raised to 60 s; run 10: the
  casing collision). Its content ships in 0.7.0; the changelog says so.

* ~~Open: Ubuntu `cargo test --workspace` killed~~ **Root cause found and fixed 2026-12-03 (`5df6fad`)**: see the
  start-up sequences section below. It was never a hang or a resource limit.

## Released 2026-11-19 (owner-approved)
* Prometheus 2.1.0 (run 15) and 2.2.0 (run 16, `8cec89e`): 2.2.0 adds Settings → Voice → Set up voice input.
  Windows CI really downloaded the engine + Tiny model, verified SHA-256 and ran one transcription.
  Installer SHA-256 `1f1f1c757d41b121e9a5917daf3780fe1d51977b7effe05d12f07b5dc705c5c3`.
* Prometheus 2.3.0 (run 18, `b3d8e68`): local speech (sherpa-onnx) generated on Windows CI (3.19 s, RMS 0.0485);
  playback not testable on the runner. SHA-256 `dae9a3966805d630b4bdb56a8ef192c3146e9aa4ce787f65aa8c5aab1ac55ccb`.
* ATLAS 0.5.0 (atlas-release run 8): published after giving the publish job its own `contents: write` (runs 7/7b
  got HTTP 403 creating the release). Setup exe SHA-256 `e9895ed87b553c582f891f2cc4e0c30cb9d267d5cd8e8b8eb950a20014adb0ed`.
* Owner gave standing authorisation to publish new versions (recorded in CLAUDE.md §20) when every check passes.
* Note: the Windows workflow runs only by hand or on tags (no branch-push trigger since the 2.0.0 release
  commit). Start it with workflow_dispatch, publish=false for a check.
* Offered to the owner, not started: speech output controls in Settings → Voice and an on-device voice.

## Next action (ORBIT)
1. Check the Windows workflow for the ORBIT commits and the Atlas workflow (run 80 was queued at hand-off).
2. Try ORBIT with a real provider and voice; look at the Atlas ORBIT page in the built app.
3. Then: versions as diffs / saves off the UI thread; Atlas specialist/Forge step operations; ORBIT buttons on
   Prometheus Workspace and Forge pages.

## Next action (before ORBIT)
Windows CI run 12 (commit 4fe3a1d, all Second Birth code) passed: tests, build, install, upgrade,
uninstall, packaged self-test. Released as prometheus-desktop-v2.0.0 (run 13, SHA-256 2a5a7756…faadd).
Next: act on the owner's report from their Windows PC.

## Needs the owner
1. Try it on a real Windows PC (CI artifact) — the release gate in `desktop-evolution/RELEASE_CHECKLIST.md`.
2. Decide on new providers (Anthropic, Mistral; OpenAI was removed on purpose) — paid services need approval.
3. Code signing decision. 2.0.0 is published (unsigned).

## Suggested next work
Document import (PDF/DOCX/XLSX) feeding memory and search; diff view for edit approvals; persisted
notifications; global shortcut on Windows; workflow automation designed as its own reviewed engine.

## ATLAS 1.0 (2026-12-01, `atlas/` only)
Published: https://github.com/Nacrozma/Prometheus/releases/tag/atlas-v1.0.0 (setup SHA-256
`4b4119e7e7e3480d3adcef071b4e96dc9c8b71daef3fb53fe368b81535ad44d3`), built from `4cea889` after every gate passed
(release run 46672388186). Start from `atlas/docs/project/CURRENT_STATE.md` and `atlas/docs/ATLAS_1_0_FINAL_REPORT.md`.
Release process for ATLAS now: `atlas-release` with `publish: false` first (build + install/upgrade/uninstall gates),
then `publish: true`; `atlas-install-gates` re-runs only the gates on an earlier run's installer. Prometheus code
was not changed by this mission.

## UI transformation (2026-12-02): direction APPROVED; revised v2 prototypes waiting for final sign-off
Phases 1–3 of the owner's "Complete UI transformation" brief, for both apps, separately:
`docs/redesign/SOLAR_ENGINEERING_PROPOSAL.md` (Prometheus) and `atlas/docs/redesign/NEURAL_COMMAND_PROPOSAL.md`
(ATLAS): audit, design system, component inventory, screen-by-screen plan, mockup-to-reality mapping, decisions
requested, and rendered prototypes in each `prototypes/` folder. **Do not implement until the owner approves**;
then follow §5 of each proposal. Also done today: ATLAS rail fits the default window (e2e 27/27 locally) and all
54 ATLAS real-app screenshots were retaken (`2f01f62`).
Owner approved the direction with decisions and refinements (recorded in §7 of each proposal). v2 interactive
prototypes: `atlas/docs/redesign/prototypes/atlas.html`, `docs/redesign/prototypes/prometheus.html` (+ JPEG galleries
in `prototypes/shots/`). Next: owner sign-off on v2, then implement per §5, one commit per screen or component group.
2026-12-03: owner called both v2 prototypes beautiful; Prometheus revised (living layered sun, futuristic ORBIT command
space; proposal §8.1), then a 3D ORBIT pass at the owner's request for more spectacle (§8.2, incl. frame-time
measurements), artifact version 4. ATLAS v2 unchanged.
Start-up sequence concepts for both apps (owner request "huge, extravagant"): `docs/redesign/prototypes/prometheus-boot.html`
(Stellar Genesis / Stolen Fire / Dyson Ignition) and `atlas/docs/redesign/prototypes/atlas-boot.html` (Neural Genesis /
Holding the Sky / Command Uplink), each with cinematic, everyday and reduced versions; §9 of each proposal. Next: owner
picks one concept per app; implement only after the UI redesign sign-off.

## Start-up sequences (2026-12-03) — owner chose Stellar Genesis (Prometheus) and Neural Genesis (ATLAS)
Commits on `claude/prometheus-ai-evaluation-pxqzfr`, all pushed: `f8a362a` Stellar Genesis; `fe4e32d` launch sun
matching the mockup (`app/ui/launch_sun.py`); `5037fb8` ATLAS Settings → Desktop → Start-up animation; `38690b6` ATLAS
Neural Genesis (`atlas/src/features/first-launch/{sequence,neuralGenesis}.ts`, `FirstLaunch.tsx`, `App.tsx`);
`6ab3b23`/`e54b40d` e2e; `8c98991` docs + screenshots (`atlas/docs/ATLAS_FIRST_LAUNCH_EXPERIENCE.md`,
`atlas/docs/screenshots/neural-genesis/`); `df1ff65` release gates (atlas-release upgrades from atlas-v1.0.0; CLAUDE.md
note on the Windows workflow trigger corrected); `5df6fad` killpg fix.
* **Mistake to know about:** `fe4e32d` (the "isolated" sun commit) also deleted `atlas/src/features/first-launch/Starfield.tsx`,
  so ATLAS did not compile at `fe4e32d` and `5037fb8`; `38690b6` fixed it (the new introduction doesn't use Starfield).
  History was not rewritten. The Prometheus code in `fe4e32d` is only the sun.
* **Prometheus sun on Windows:** dispatched `prometheus-desktop.yml` for `fe4e32d` (run 47152048423, publish off):
  tests-windows and build-and-verify passed (build, install, upgrade, uninstall). Unsigned installer artifact
  `prometheus-desktop-windows-x64-unsigned` (expires 2026-12-17). **Waiting for the owner to review the sun on a real
  Windows PC before 2.7.0.**
* **Neural Genesis verified here:** `pnpm typecheck` clean, `pnpm lint` 0 errors (8 old warnings in Orbit.tsx),
  vitest 22 files / 127 tests pass; Chromium harness: frames 16.7 ms median / 16.8 ms p95, the dedication and welcome
  never both visible (0 of 40 samples during the hand-over), replay and everyday end by themselves, no console errors.
  Not yet watched on the target Windows PC.
* **Ubuntu CI kill, root cause:** `forge/runner.rs` `kill_tree` ran `kill -KILL -<pgid>`; procps-ng 4.0.4 (Ubuntu
  24.04) keeps only the first digit, so a group id starting with 1 became `kill(-1, SIGKILL)` and killed the runner
  agent ("lost communication"), ~48 min later the job was marked failed. Traced with strace inside a PID namespace
  (`kill -KILL -77` → `kill(-7)`, `-13` → `kill(-1)`). It also restarted this container once. Fixed with `libc::killpg`;
  regression test `stopping_a_command_kills_its_group_and_nothing_else` (fails on the old code with realistic pids).
  Same bug would have killed a Linux user's session when a Forge command was cancelled or timed out.
  **Run Rust tests inside `unshare --pid --fork --mount-proc` when testing process-killing code.**
* Rust here: atlas-core 257 passed, 0 failed, 7 ignored by design (each binary in its own PID namespace). The
  `src-tauri` crate's tests need GTK/WebKit dev packages (apt mirror was timing out; see below).
* e2e: the Windows job did not see the everyday start-up after a reload; most likely the Windows Server runner
  reports reduced motion (then it correctly does not play). Not confirmed (artifact download host is blocked here);
  `e54b40d` logs `# start-up environment: prefers-reduced-motion=… visible=…` and asserts the rule that applies.
* **CI after the fixes:** atlas.yml run 47158358989 (`e54b40d`) all five jobs green. Ubuntu `cargo test --workspace`
  passed in 3 min 52 s (2 min 47 s on `5df6fad`), the first time since November; the Ubuntu runner reports
  `prefers-reduced-motion=false visible=true` and the everyday start-up played and ended. The Windows e2e passed with the
  new rule (whether it saw reduced motion is in that job's log line). Ubuntu e2e attempt 1 failed once in the specialists
  test ("Planner finished its part." not shown within 10 s after the mission completed) and passed on re-run: **intermittent,
  not fixed**; it passed in every other recent run.
* **Releases (owner: "Release them ALL", 2026-12-03):**
  * **Prometheus 2.7.0 published** (run 47165206049, `06bc587`, SHA-256 `6879acea…df85bb`).
  * **ATLAS 1.1.0 published** 2026-12-05 (run 47555202019, tag at `776dfee`, setup SHA-256
    `90fde5f6d8fd19021bdf6136d45d9c230136cb61c50d7de81cf7eb32bdfb8816`, MSI `3c1d9efa…6372262`). Gate log: fresh install
    OK (schema 11, integrity ok), uninstall keeps data, upgrade from 1.0.0 OK (v11 → v11, all seeded records present),
    final uninstall, "ALL INSTALL GATES PASSED". atlas-v1.0.0 assets unchanged.
    * Earlier failed runs: 47165472845 (Forge debugger auto-approver gave up after 4 s; fixed `5dc5771`) and
      47166961219 (gate demanded a pre-upgrade backup on a same-schema upgrade).
    * **Owner-approved gate change** (`776dfee`): `install-gates.ps1` requires the backup only when
      `schema_before < schema_after`, matching Atlas, which backs up just before a migration (`storage/mod.rs`).
      Schema, self-check and record-survival checks are unchanged.
* **Next action:** both releases are out. Remaining: the owner watches Stellar Genesis (Prometheus 2.7.0) and Neural
  Genesis (ATLAS 1.1.0) on the physical Windows PC; the Ubuntu e2e specialists test is still intermittently slow;
  installers remain unsigned.

## Next-generation programme: baseline audits (2026-12-13) — audit only, no code changed
The owner supplied the "ATLAS & Prometheus Next-Generation Transformational Roadmap" (baselines ATLAS 1.1.0, Prometheus
2.7.0). Its first decision gate: **no large-scale implementation until both audits are reviewed by the owner.**
* Prometheus audit: `docs/NEXT_GENERATION_AUDIT.md`. ATLAS audit: `atlas/docs/NEXT_GENERATION_AUDIT.md`.
* Verified this session: Prometheus pytest 640 passed / 2 skipped (97 s), line coverage 49 % (UI undercounted: the smoke
  tests run in a subprocess); desktop self-test 4.0 s, 173 MB peak (Linux offscreen). ATLAS typecheck clean, lint
  0 errors / 8 warnings (`Orbit.tsx`), Vitest 127 passed, main bundle 1.37 MB (404 KB gz). ATLAS Rust tests not re-run
  (cited from release run 47555202019).
* Top findings (details and file:line in the reports):
  * Prometheus: no engineering project record; units by convention only (`"units": {}` in experiment runs); one
    global `MODEL_VERSION`; two atmosphere calculators read `altitude_m` differently (0.3 % at 11 km); no push CI; the
    upgrade gate upgrades from the same code labelled 0.0.9; the firmware leaves link-lost on any valid frame without
    re-arming.
  * ATLAS: a running step is recorded `cancelled` after a restart (no "uncertain"); `recoverable` is never set; tier
    routing can step up to a more expensive tier with `fell_back: false` (tooltip only); memory has no confidence or
    stated/inferred origin; stale README status table and `KNOWN_ISSUES.md`.
* **Next action:** the owner reviews both reports and approves (or trims) each product's plan (§12 of each report).
  Then start with each plan's order 0–1 items. Do not bump versions or publish.


## Next-generation programme: Prometheus P0, ATLAS A0 and A1 (2026-12-13) — implemented, nothing released
Owner's two programme documents: Prometheus "P0 only"; ATLAS "A0 and A1 only, in separate reviewable changes".
No version bump, no release, nothing published. Branch `claude/prometheus-ai-evaluation-pxqzfr`.
* **Prometheus P0** (`6916c81`, `0ce4425`, follow-up `e65b36b`):
  * `.github/workflows/prometheus-tests.yml`: Linux pytest, desktop self-test and upgrade gate on every push and pull request
    outside `atlas/` (first run 49139284619: 643 passed).
  * `packaging/upgrade_gate.py` and `prometheus-desktop.yml`: the Windows job installs the newest published release older
    than APP_VERSION (today 2.6.0, SHA-256 checked), seeds real data with that release's own code
    (`Prometheus.exe -I upgrade_gate.py seed`), upgrades, then checks byte-identical files and 21 read-back checks. The
    publish job refuses an existing release. Run 49139290235: "install 2.6.0 / seed / upgrade to 2.7.0 / verify / uninstall: OK".
  * Honest system prompt; unsourced price table removed (tokens only); docs corrected; `tests/test_honest_claims.py`.
  * **Regression found and fixed:** the new prompt lost the "PROMETHEUS" name, which ATLAS's
    `real_prometheus_runtime` test (atlas.yml, Ubuntu build) uses to recognise Prometheus's prompt. It failed for `0ce4425`
    and `6ff65ab`. `e65b36b` adds a "PROMETHEUS" first line (the ATLAS test is unchanged); the test passes locally.
* **ATLAS A0** (`6ff65ab`): README status table, KNOWN_ISSUES, PROVIDERS routing text, bundle size; the 8 ORBIT lint warnings
  fixed (lint 0/0). Intermittent specialists e2e test still recorded as unresolved.
* **ATLAS A1** (`0c76055` routing, `31a2555` restart recovery, `a808e97` status docs):
  * Routing: `Route::stepped_up` and `requested_tier`; a warning notice in the conversation (and for specialist missions);
    a "stepped up" mark on the live reply; optional `routing.block_step_up`, which refuses before sending.
  * Recovery: running steps become `uncertain` and their task `recoverable` at restart; never replayed. Mission Control
    adds a read-only check (`core/src/recovery.rs`; files.create and docs.draft compare the SHA-256 of the exact action;
    others report unknown), stored evidence (`task_steps.recovery`, schema 12, additive) and the owner's decision.
    Only read-only, offline steps can be re-run, by hand, after the check.
  * Local: Rust workspace 268 passed / 0 failed / 7 ignored; `restart_recovery.rs` 7; Vitest 132; typecheck and lint clean;
    real-runtime test passes.
* **Open:** check atlas.yml for `e65b36b` (all five jobs, including e2e with the restart phase) and prometheus-desktop
  run 49142531558. The restart checks know only files.create and docs.draft; the step-up warning has no screenshot.
* **Next action:** report to the owner and wait for review. The next milestones (P1 for Prometheus, A2 for ATLAS) need
  the owner's go-ahead.

## ATLAS Spatial AI Workshop (2026-12-27) — implemented, nothing released, no version bump
* Spec: the owner's "ATLAS CO-PILOT — SPATIAL AI WORKSHOP". `atlas/` only; Prometheus untouched.
* Commits:
  * `1701d51`: core `workshop.rs`;
  * `54c4e14`: desktop commands, orb, CSP;
  * `7a603bc`: frontend;
  * `e69875c`: tests;
  * `86238c3`: docs;
  * `438d610`: narrow windows;
  * `e1100ee`: orb created off the command thread (it deadlocked on Windows);
  * `9425467`: orb and main window share WebView2 options (0x8007139F on Windows).
* Doc: `atlas/docs/workshop/README.md`. It covers:
  * the state-source table and architecture decisions;
  * the security and privacy review;
  * verification and measurements;
  * the mockup-versus-production comparison and deferred items.

  The mockup is in `atlas/docs/workshop/mockup/`; real-app screenshots are in `atlas/docs/screenshots/workshop/`.
* Local results:
  * cargo workspace 275 passed / 0 failed / 7 ignored;
  * vitest 156;
  * typecheck and lint clean;
  * e2e 28 of 28 plus the restart phase (third full run);
  * hand-tracking harness: the real model detected a hand in MediaPipe's still test photo through a fake camera
    in Chromium.
* Not verified:
  * a live webcam;
  * hand tracking inside the Tauri webview;
  * the orb's look on Windows (CI checked that it opens, shows states and closes) and anything on macOS;
  * start-up and idle CPU on real hardware.
* CI: atlas.yml 52155883390 for `9425467`. All five jobs pass; Windows e2e 28 of 28 plus restart, orb included.
* Open: the voice reduced-motion e2e test is intermittent (KNOWN_ISSUES).
* Next action: report to the owner. Releasing needs separate authorisation.
* **Released 2026-12-28 as ATLAS 1.2.0** on the owner's "go ahead": `05c5ea5` bumps 1.2.0 (package.json, tauri.conf.json,
  Cargo), CHANGELOG, `atlas/docs/releases/ATLAS_1.2.0.md`. atlas-release.yml run 52246941584 passed (checks, build,
  no-test-hooks, fresh install, upgrade 1.1.0 → 1.2.0 with schema 11 → 12 backup, uninstall) and published
  [atlas-v1.2.0](https://github.com/Nacrozma/Prometheus/releases/tag/atlas-v1.2.0). Setup SHA-256
  `13e39fe5166c72ee97ffce37b017b9e5a7859ac652eae684820ef8cece25d361`, MSI
  `9a277853c9b19b5113fb9356dcc078476628b23ba22e1865df463e13d21367d3`. READMEs, INSTALL.md and ATLAS state updated.

## Prometheus P1: engineering registry 2.0 (2026-12-28) — implemented, no version bump, nothing published
* Scope: the programme's Phase P1 (owner's "get started w Prometheus").
* New:
  * `eng/units.py`: case-sensitive unit table, dimension check, offset temperatures, readable quantity names;
  * `eng/metadata.py`: a `ModelSpec` for each of the 24 models;
  * `tools/gen_model_register.py`, which writes `docs/validation/MODEL_REGISTER.md` and the marked table in `VALIDATION.md`;
  * `tests/test_eng_registry2.py`: 41 tests.
* Changed:
  * `eng/registry.py`: boundary conversion, diagnostics, `describe`, doc generators; `MODELS` is kept as a compatibility
    view;
  * `eng/experiments.py`: schema /2, units, `model_version`, `inputs_si`, warnings and diagnostics; `rerun` compares
    stored keys only;
  * `eng/atmosphere.py` and `engineering.py`: `altitude_type`;
  * `prometheus.py`: the tool's `describe` action, units note and record fields;
  * `app/ui/eng_lab.py`: model reference before a run, version and validation, conversions;
  * `packaging/upgrade_gate.py`: seeds an atmosphere experiment;
  * `tools/eng_screens.py`: shots 08 and 09.
* Decisions:
  * a bare number is read in the declared unit (SI unless the name says `_deg`, `_C`, `dps`…);
  * a range violation is a warning, never an error, so old experiments still re-run;
  * unknown parameters still reach the function: a fixed signature errors as before; an open (`**p`) model gets an
    `unknown_parameter` warning;
  * `±inf` outputs give an info diagnostic (infinite life is meaningful); NaN gives a warning;
  * the package `MODEL_VERSION` is frozen at 1.0.0; models have their own versions (atmosphere and truss_sizing are 1.1.0);
  * `engineering.convert_units` keeps its own table (its "kn" means kilonewton); merging the two is for P3.
* Verified locally:
  * full suite 685 passed, 2 skipped;
  * desktop self-test ok;
  * upgrade gate, same code: ok;
  * upgrade gate across versions: records written by the HEAD-before-P1 code, verified and re-run by the new code: ok;
  * Engineering Lab screenshots 01–09 inspected at 1440×900 and 1280×800.
* CI for `cd3df77`: prometheus-tests 52250266654 pass; prometheus-desktop 52250278733 (Windows build, install, gates;
  publish skipped) pass; atlas 52250266674 all jobs pass. (atlas 52246908441 for `05c5ea5`: macOS build cancelled by the
  runner after 4 other jobs passed; the next run on the same code passed on macOS.)
* Next action: wait for the owner before P2.

## Prometheus P2: engineering project store (2026-12-28) — implemented, no version bump, nothing published
* Scope: the programme's Phase P2, recovered verbatim from the owner's programme ("Engineering project store": brief,
  objectives, requirements with measurable acceptance criteria, constraints, assumptions, decisions and rationale,
  revisions, links to experiments and reports, risks, validation evidence; versioned schema, atomic persistence, safe
  loading). Full description: `docs/ENGINEERING_PROJECTS.md`.
* New:
  * `eng/projects.py`: `ProjectStore` (schema `prometheus.eng_project/1`, `<data>/engineering/projects/PRJ-….json`),
    `assess`, `export`, `markdown`;
  * `app/ui/eng_projects.py`: Engineering → *Engineering projects* (rail, five tabs, detail inspector, form dialogs);
  * `tests/test_eng_projects.py`: 34 tests; screenshots `docs/screenshots/engineering/10-14`.
* Changed:
  * `eng/experiments.py`: optional `project`/`revision` on records created inside a project (additive in schema /2);
    `list()` returns them;
  * `prometheus.py` `engineering_lab`: `project_list|get|assess|export|link`; `run` (with `record`) and `report` take
    `project_id`, `revision`, `requirements`; the project and revision are checked before running;
  * `app/ui/pages/engineering.py`: fourth mode (index 2; *Project intelligence* moved to index 3); `refresh()` now
    refreshes the visible mode (it reloaded workspace projects when the Lab was showing, a leftover);
  * `app/ui/eng_lab.py`: project and revision pickers for *Run & record*, *Link* button; unit column no longer wraps
    letter by letter in the model reference;
  * `app/application.py`: self-test reports `eng_projects` (user projects listed read-only; round trip in a temp folder);
  * `packaging/upgrade_gate.py`: seeds a project when `eng.projects` exists, verifies content, links and assessment;
    always checks the new code opens the store without creating anything;
  * `packaging/prometheus.spec`: `eng.metadata`, `eng.units`, `eng.projects` listed (a test now checks every module);
  * `tools/eng_screens.py`: project shots.
* Decisions:
  * linking an existing experiment never edits it; the project keeps a provenance snapshot (incl. record SHA-256) and
    flags a record that changed later;
  * `rev` optimistic concurrency, desktop always sends `expected_rev`; conflicts reload and tell the user;
  * newer schema → read-only; unreadable → moved aside by `state_io` and listed; backup before any schema change;
  * no delete for projects (archive); removing an item keeps its full content in history; referenced items are protected;
  * a requirement needs a measurable or a written criterion; a decision needs a rationale; hardware evidence needs a
    reference to measured data;
  * assessment is computed on request, never stored; a met verdict below *hardware tested* says it is a model result;
  * the assistant cannot author requirements/decisions (P4 confirmation rule); it can read, assess, export and link.
* Verified locally:
  * full suite 719 passed, 2 skipped;
  * desktop self-test ok (`eng_projects` round trip verdict met);
  * upgrade gate, same code: ok (27 checks, including the seeded project);
  * upgrade gate across versions: seeded by HEAD-before-P2 (`73223da`), verified by the new code: ok (24 checks; the
    store opens empty and creates nothing);
  * pyflakes: no new warnings (three pre-existing: unused `typing` names in `eng/experiments.py`, unused `QTimer` in
    `app/application.py`, unused `base` in `prometheus.py`);
  * screenshots 10-14 inspected at 1440×900 and 1280×800 (tab overflow, rail clipping and raw-unit evidence fixed).
* Known issues (not P2 scope): the Lab's model reference for models with long parameter descriptions (e.g.
  trajectory) pushes the meaning column out of view (P1 table layout). `engineering.convert_units` "kn" consolidation
  stays in P3.
* CI for `a3caa75`: prometheus-tests 52257880857 pass; prometheus-desktop 52257893719 (dispatched, publish off:
  Windows build, install, upgrade from the previous release, self-test, tests-windows) pass, publish skipped; atlas
  52257880811 all jobs pass (no atlas files changed).
* Next action (superseded): the owner asked for P3 and P4 on 2026-12-28; see below.


## Prometheus P3: one unit registry, one catalogue, revision comparisons (2026-12-28) — implemented, no version bump, nothing published
* Scope (original programme text): catalogue unification and revision intelligence. Audit the overlap between
  `engineering.py` and `eng/`; register, migrate or retire the native calculators; keep tool names through adapters;
  no duplicate numerics; reproducible revision comparisons; record optimisation solver settings, constraints and
  infeasible candidates. The owner's P3 brief added the unified unit-conversion requirements (one canonical registry,
  case-sensitive symbols, kn ≠ kN, affine temperatures, explicit diagnostics, legacy compatibility, generated docs).
* Commits: `dbd0ac5` (units), `a5ba0df` (catalogue), then comparisons/provenance and docs (see git log).
* Changes:
  * `eng/units.py`: `UNIT_INFO` (symbol → name, unit), `ALIASES`, `CASE_DISTINCT`, `case_mismatch` / `ambiguous_unit` /
    `incompatible_quantity` (energy vs torque by spelling) / `overflow`, `is_affine`, `symbols_table`, `units_markdown`;
    new symbols BTU, ozf, rpm (+ km/h, ft/s, ft lbf, kgf cm, lbf in, ozf in as compounds);
  * `engineering.py`: `convert_units` adapter (canonical first; legacy spellings only when a unit is not canonical,
    with `interpreted_as` and warnings; `kg cm` servo shorthand kept); `isa_atmosphere` and `truss` delegate to eng
    (method-of-joints `_solve` removed); `CalcError` subclasses `EngError`; `legacy_units_markdown`;
  * `eng/metadata.py`: 17 specs for the engineering_calc calculators (2 deprecated adapters), `Param.difference`,
    optimisation provenance outputs; `eng/registry.py`: registers them (`_closed_form`), refuses affine units for
    temperature differences (`temperature_difference`);
  * `eng/optimize.py`: `solver`, `constraints`, `infeasible` (cantilever_optimisation 1.1.0, truss_sizing 1.2.0);
  * `eng/compare.py` (new): `compare_records|experiments|revisions`, `verify`, `markdown`;
  * `prometheus.py`: `engineering_lab` action `compare` (`experiment_ids`, `revisions`, `baseline`);
  * desktop: Lab result shows "5 kN = 5,000 N" and plain-language unit errors; studio shows "Read as …"; Revisions →
    Compare with a stacked comparison in the inspector;
  * `app/application.py` self-test `comparison_reproduced`; `packaging/upgrade_gate.py` check "old records compare with
    the new code"; `packaging/prometheus.spec` adds `eng.compare`;
  * docs: `validation/UNITS.md` (generated), `validation/UNIT_MIGRATION.md`, `validation/CATALOGUE.md`,
    `ENGINEERING_PROJECTS.md` (Comparing revisions), audit status, register regenerated; screenshots 15-19 (01-14 retaken).
* Deliberate behaviour changes (UNIT_MIGRATION.md): kN↔speed refused (was a number); `kn`↔canonical force refused
  with a hint; wrong-case units refused with a suggestion; isa_atmosphere agrees with its old code to 1.2e-6 relative.
* Verified locally: suite 765 passed, 2 skipped; self-test ok; upgrade gate same code ok (28 checks) and seeded by
  `d2d9c8b` ok (28 checks); `gen_model_register.py --check` ok; pyflakes: no new warnings; screenshots inspected at
  1440×900 and 1280×800.
* Known issues: the studio's "Ask Prometheus to check this" button text is clipped at 1440 wide (pre-existing).

## Prometheus P4: engineering intelligence (2026-12-28) — implemented, no version bump, nothing published
* Scope (original programme text): requirements-to-model suggestions; guided calculation workflows; parameter sweeps and
  Pareto analysis; sensitivity and uncertainty; decision records; evidence-backed technical reports; AI interpretation
  separated visually and structurally. Acceptance: displayed numbers originate from registry execution; AI suggestions
  need confirmation before becoming project facts; reports keep units, assumptions, versions and validation status;
  experiments can be rerun and compared. Details: `docs/ENGINEERING_INTELLIGENCE.md`.
* Changes:
  * `eng/studies.py` (new): `parameter_sweep`, `sensitivity`, `model_uncertainty`, `pareto_nd`, time budget; registered in
    `eng/registry.py` (`_study`, EXAMPLES) with specs in `eng/metadata.py` (`_STUDIES`);
  * `eng/advisor.py` (new): `suggest_models`, `guide`;
  * `eng/projects.py`: `PROPOSAL_KINDS`, `MACHINE_SOURCES`; `propose`, `accept_proposal`, `reject_proposal` (refused for
    source `assistant`; `add` refused for it too); `save_comparison`, `remove_comparison`, decision `comparisons`;
    `verify_comparisons`; the Markdown export gains a reading guide, results by experiment, saved comparisons and
    assistant proposals;
  * `prometheus.py` `engineering_lab`: actions `suggest`, `guide`, `propose`; args `kind`, `data`, `rationale`, `text`;
  * desktop: `app/ui/eng_lab.py` (`study_html`, `guide_html`, `open_for`); `app/ui/eng_projects.py` (Proposals tab,
    Suggest models, Save last comparison, saved comparisons list, decision comparisons field, `proposal_html`,
    `suggestions_html`, tighter tabs without scroll arrows); `app/ui/pages/engineering.py` (`_open_in_lab`);
  * `app/application.py` self-test keys `study_ran`, `model_suggested`, `proposal_needs_a_person`;
    `packaging/upgrade_gate.py` check on a copy of the seeded project; `packaging/prometheus.spec` adds `eng.studies`,
    `eng.advisor`; `tools/eng_screens.py` shots 20-27.
* Decisions: suggestions are deterministic (no LLM); proposals validated like real items but stored apart; schema stays
  /1 (optional lists); a saved comparison stores basis + summary, not numbers; studies are registry models so they record,
  rerun and compare for free.
* Known issues: the proposals list shows long text on one line (horizontal scroll); suggestions for vague requirements can
  be weak (stated in the doc); the Lab plot area stays empty for models without series (pre-existing layout).
* CI: P3 `7eb2dfb` — prometheus-tests 52268113458 pass, atlas 52268113552 pass; its Windows run 52268123625 passed
  tests-windows and was then cancelled by the next dispatch (`cancel-in-progress`). P4 `d51983a` (contains P3) —
  prometheus-tests 52271341295 pass; prometheus-desktop 52271356099 (dispatched, publish off) pass: tests-windows,
  build, install, upgrade from the previous release, self-test, uninstall; publish skipped. atlas 52271341287 was still
  queued when this was written (no atlas files changed).
* Next action (superseded): the owner then asked for P5 and the command cockpit (below).

## Prometheus P5: physical engineering and arm safety (2026-12-28) — implemented in software, no version bump, nothing published
* Owner's request: "do p5 first and then the rest and push evth according to the exact artifact/mockup u create". P5
  spec: deliberate re-arm, state machine, e-stop/power review, startup safety, host enforcement, tests, HIL harness,
  ARM_BRINGUP (24 sections), validation sequence, experiment-store integration, real UI states, full verification,
  no version bump or release.
* **No HIL or physical test has been done. Nothing has run on a board.** Say so in every report.
* Files: firmware `arduino/arm_controller/arm_controller.ino` (protocol 2, build 200); `arm_bridge.py` (protocol,
  `ArmBridge`, `FirmwareSim`, `TRANSITIONS`, `describe_state`, table generators); `eng/firmware_native.py` +
  `tests/firmware/` (sketch compiled for the host); `eng/hil.py` (34 checks, identity, evidence class);
  `eng/arm_validation.py` + `docs/hardware/ARM_VALIDATION_SEQUENCE.md` + `docs/hardware/templates/`; `arm_demo.py`,
  `arm_gesture.py`, `eng/arm_benchmark.py` (protocol 2, operator); `prometheus.py` (`hil_simulation` firmware_logic, no
  arm tool); desktop `app/services/arm_link.py`, `app/ui/pages/arm_controller.py`, `app/ui/pages/arm.py`,
  `app/ui/main_window.py` (rename + `LEGACY_SECTIONS`), `app/application.py` (`_self_test_arm`); tests
  `tests/arm_scenarios.py`, `test_arm_bridge.py`, `test_arm_firmware_native.py`, `test_arm_safety_boundaries.py`,
  `test_arm_controller_panel.py`, `test_arm_validation.py` (+ updates to gesture, mechatronics, arm dynamics, desktop);
  `tools/arm_safety_screens.py` → `docs/screenshots/arm-safety/` (12 shots); CI `firmware-avr` job; pyserial in
  requirements, both workflows and the spec. Docs: `docs/hardware/ARM_SAFETY.md` (new), `ARM_BRINGUP.md` (rewritten),
  `ARM_VALIDATION_REPORT.md` (new), VALIDATION, README, UI_MAP, NEXT_GENERATION_AUDIT.
* Decisions: a COMM_FAULT destroys the session (old frames can never be accepted); GET_STATUS does not feed the
  watchdog; first arm after boot commands the rest pose (pulse written before attach; documented hazard: it moves at
  servo speed, place the arm there by hand first); later arms hold the current pose; the desktop sends no motion; the
  desktop's simulated controller is cached per link so a latch survives reconnect; brown-out detection depends on the
  bootloader keeping MCUSR (stated as unverified).
* Verified locally: suite 912 passed, 2 skipped; `eng.hil --sim` and `--native` 34/34; self-test ok; upgrade gate same
  code ok and seeded by `8ac140f` ok; `eng.arm_validation --check` ok; pyflakes clean on changed files (one pre-existing
  unused import in `app/application.py`); screenshots inspected.
* Not verified: the AVR build (first CI run of `firmware-avr`), Windows workflow for these changes (dispatch after push),
  anything on hardware.
* CI: `prometheus-tests` 52311424721 passed (incl. `firmware-avr`); Windows dispatch 52311434715 passed after the MinGW
  fix `8793a1e` (the run on `ae688ed` failed loading the host-compiled firmware DLL).

## Command cockpit (2026-12-28) — implemented, no version bump, nothing published
* Owner's spec "JARVIS / ULTRON command experience": references, mockup with every state, production matching it,
  parity screenshots. The owner said to build and push to the mockup, so there was no separate Stage C stop (stated in the
  report).
* Mockup: design canvas artifact (13 boards); source + board renders in `docs/redesign/prototypes/command-cockpit/`.
* Files: `app/services/telemetry.py`, `app/services/cockpit.py`, `app/services/gestures.py`, `app/ui/pages/cockpit.py`,
  `app/ui/orb_window.py`, `app/ui/cockpit_settings.py`, `tools/cockpit_screens.py`, `tests/test_cockpit.py`; changes to
  `app/settings.py` (`cockpit_*` defaults), `app/ui/icons.py`, `app/ui/pages/companion.py` (new signals: activity,
  tool_started/result, approval, reply_text, transcribed, audio_level; `interrupt()`, `approval_waiting()`, mic helpers),
  `app/ui/pages/arm.py` + `arm_controller.py` (`link_status`, `estop_if_connected`), `app/ui/pages/settings.py`
  (Cockpit section, `show_section`), `app/ui/main_window.py` (nav, orb, gestures, camera pill, nav scroll area),
  `tests/test_desktop_app.py` (page set includes Cockpit).
* Decisions: the Cockpit never owns a conversation or approvals; the orb and gestures are off by default; Interrupt
  e-stops the arm only with an open link and the setting on; telemetry never invents a value (GPU unavailable); the
  approval state uses the WORKING solar state as in the mockup; compact layout below 1000 × 640.
* Verified locally: suite 955 passed, 2 skipped; `test_cockpit.py` 43; self-test ok; upgrade gate ok; pyflakes clean on
  new files (two pre-existing warnings in `app/ui/pages/settings.py`); all 15 screenshots inspected against the boards.
* Not verified: Windows build of these changes (dispatch after push), real multi-monitor placement, camera gestures
  (no camera, no opencv/mediapipe here), real microphone/playback levels.
* CI for `517c82d`: `prometheus-tests` 52320486193 passed; Windows 52320494333 build/install passed but `tests-windows`
  failed 2 tests: `time.localtime` raises OSError on Windows for a negative timestamp (the event feed now shows "--:--"
  for any timestamp the platform cannot format), and the wider Windows font elided the compact drop-zone note (the compact
  width now follows the font). Fixed in `17b99b4`: Windows run 52321972498 then had one failure left (the drop-zone note
  still elided; the test showed the zone as a top-level window and the fit assumed 22 px of chrome). The next commit
  measures margins and frame, polishes the labels first, and tests the zone inside a parent as in the dock; the
  test message now records the measurements. Windows run 52323027639 (`1171abb`) showed why: Qt's headless platform on
  the Windows runner falls back to a "Sans Serif" about twice as wide as Segoe UI (253 px for the short note), so the
  code correctly elided it. The test now checks font-independent rules (shown text always fits, short note chosen when
  the full one does not fit, whole when it fits). How the note looks in Segoe UI on a real Windows desktop is not verified.
* **CI green on `44376df`:** Windows `prometheus-desktop` 52323948930 passed (build, self-test, install, upgrade gate,
  uninstall, tests-windows); `prometheus-tests` 52323951112 passed (tests-linux, firmware-avr).
* Next action: the owner's review of
  the Cockpit on a real Windows desktop. No release or version bump without the owner.

## Presence (2026-12-29) — Phases A–L implemented, no version bump, nothing published
* The owner's latest message was two pasted master directives (Prometheus and ATLAS "PRESENCE EVOLUTION"),
  approving everything; phases A→L for each, Prometheus first. `PRESENCE_DIRECTION.md` keeps the original direction.
* Commits: 866c58e (A: audit + prototype), b02fa02 (B: state engine, system-wide shortcut, Private mode; Windows run
  52496253818 green), f23d52f (C–D: wake word, VAD, audio engine, hands-free; Windows run 52502388442 green), a2a6f66 (E:
  barge-in with echo cancellation), ea838b4 (F: orb + captions + spoken-reply track), ad6f8d9 (G: premium voice; Windows
  run 52513045471: build/install green, one test failed on a cp1252-written script, fixed in H), 84eab4a (H: Anthropic
  provider + routing profiles; Windows run 52515494587 green), 783366a (I: desktop awareness), then J (this
  commit: risk tiers, conversational approvals, desktop actions, PRESENCE_SECURITY.md) as 9232ddf (Windows run 52520900518 green), then K as 9c3b900 (proactive
  notices), then L (this commit: engineering integration, user guide, measurements); K Windows run 52522368676 green. L as 9b2e0d5, Windows run 52524723826 green.
* Key files: `app/services/presence/` (state, hotkey, privacy, models, wake, vad, audio, echo, spoken, transcript,
  diagnostics), `app/ui/orb_window.py` (FloatingOrb + OrbCaption), `MainWindow._orb_state/_caption`,
  `app/ui/presence_bridge.py`, `app/ui/presence_settings.py`, `MainWindow._setup_presence/_presence_talk/_presence_heard`,
  `Companion.presence_phase/voice_heard`; tests `tests/test_presence.py`, `tests/test_presence_voice.py`.
* Real-model test locally: set `PROMETHEUS_PRESENCE_MODELS` to a data folder holding `presence/models/` and a
  `vits-piper-en_US-ryan-medium` voice folder. Windows CI runs `python -m app.services.presence.diagnostics --ci-check`
  (real downloads, Alba voice, whisper.cpp tiny) and the packaged self-test checks the sherpa-onnx runtime loads.
* Decisions: wake word off by default (always-listening is opt-in); balanced sensitivity; extra keyword spellings
  did not help (measured) so not used; the talk shortcut uses the engine (auto-stop on silence) once voice input is
  set up, else the old Companion recorder; hands-free goes to the Companion (Cockpit/ORBIT: into their box).
* Not verified: real microphone, a person's voice, real rooms, Windows audio devices (CI has none).
* Phase E decisions (all measured, see `PRESENCE_VALIDATION_REPORT.md`): microphone blocks 60 ms (3 canceller
  blocks); reference read 20 ms *after* the mic stamp (reading early is non-causal); the canceller's delay line is
  flushed at each new reply, the learned room kept; detection in 150–1200 Hz, expected residual = echo estimate ÷
  min(measured reduction, 7 dB) + max(noise, residual floor), margin 8 dB, 80 ms within 250 ms; armed after 4 s of
  learned playback per session. Barge-in is off by default (microphone open while speaking). Windows CI's
  diagnostics step now also runs `run_barge_in` (reply alone must not stop; talked over must stop, < 1 s).
* Phase F decisions: the spoken track is derived locally from the real answer (no extra model call, cannot say
  what the answer does not); "Answer voice requests aloud" forces speech only with the on-device voice (never sends
  text to the online voice when Speak replies is off); the orb uses the phase of the transition being handled;
  `mic_changed` comes from the engine's real device open/close; captions are a second tool window (screen-share
  caveat documented in PRESENCE_PRIVACY).
* Windows run 52508847362 (E, a2a6f66) green: barge-in ok on the runner (162 ms, 25.4 dB), self-test echo 24.6 dB.
* Phase G decisions: `PremiumEngine` uses urllib (no SDK dependency); `ELEVENLABS_API_KEY` is a `SERVICE_KEYS`
  entry (credential store, not copied to the environment, not a model provider); premium failures fall back to the
  local voice (free, nothing sent), never to another online service; consent is withdrawn when leaving premium.
* Phase H decisions: native Messages API through the official SDK (not the OpenAI-compatible shim), adapted to
  the router's OpenAI shape in `anthropic_provider.py`; Claude's blocks kept per turn and replayed, `drop_block`
  because the core edits its system prompt; paid gate `ROUTING["allow_paid"]` (off by default); profiles saved in
  the HUD config (`routing_profile`, `allow_paid_providers`); `anthropic` added to requirements, CI installs and the
  spec. Fixed on the way: `apply_router_settings` KeyError for a provider whose key was added after start-up.
* Phase I decisions: one context builder (the core's `build_context_block` calls `DESKTOP_CONTEXT_FN`), framed as
  untrusted data; Prometheus data on by default, other apps off by default (`presence_aware_app` off/app/title);
  window sampled only on focus loss / wake / shortcut, never on a timer, never our own pid; the look is triggered
  only by the owner's own message (`wants_screen`), 1.5 s cancellable countdown, own windows hidden for the grab,
  picture attached to the request copy only (`gui_orb.with_image`, worker `attach_image`), never in history; the
  router sends pictures only to image-capable models (`model_sees_images`, heuristic) and explains otherwise.
  Files: `app/services/presence/awareness.py`, `app/platform/{base,windows,linux}.py` `foreground_window`,
  `MainWindow._setup_awareness/_look_*`, `Companion.send(image=, shown=)/look_not_taken`, tests
  `tests/test_presence_awareness.py` + additions in `test_gui_worker.py` and `test_presence.py`.
* Phase J decisions: `risk.py` (core, protected from file tools) classifies from actual arguments; auto-approve now
  covers moderate only, high and critical always ask (deliberate tightening; settings text and dialog updated);
  critical needs a 4-character code typed on the card, never words; consent rules in `consent.py` (binding hash,
  single use, 3-minute expiry, stale speech by `Heard.started`, ambiguity/blanket re-asked); answers audited in the
  one audit log; `open_website`/`open_file` added as low-risk gated desktop actions; the system prompt names them
  and the tiers (honesty test). Files: `risk.py`, `app/services/presence/consent.py`, `gui_orb._confirm_tool`,
  `Companion._confirm/_answer/_expire/approval_words`, `ApprovalCard(risk, code, expires_text).say`,
  `MainWindow._presence_heard`, ORBIT card, Settings → Privacy & autonomy; tests `tests/test_presence_actions.py`.
* Phase K decisions: `MainWindow.announce` is the one path for proactive events (reminders urgent; reply/failure while
  away normal; waiting approval while away urgent; brief normal); `proactive.Proactive.offer` picks channels; the
  existing `Notifications` became persistent (`notifications.json`) instead of a new store; quiet hours/brief/voice
  are opt-in; the brief is local composition from real data. Files: `app/services/presence/proactive.py`,
  `MainWindow._setup_proactive/announce/_companion_event/_approval_event/_maybe_brief`, `Notifications` (path, bump,
  clear), `feedback.ActivityDrawer`, Settings → Presence rows; tests `tests/test_presence_proactive.py`.
* Phase L decisions: `engineering_lab` action `project_status` + `eng.projects.status_summary` (read-only, from the
  record and stored runs, `spoken` summary, says "models, not physical tests"); system prompt routes "what's
  happening with my project" / "compare with the previous revision" to project_status / compare; Companion
  `tool_detail(tool, args, result)` signal → `presence/engineering_events.classify` (test runs and builds at command
  position, recorded experiments, all-met milestones, mission steps) → `announce`; per-kind controls
  `presence_notice_off`. `tools/presence_measure.py` (orb, speech, idle). `docs/PRESENCE_USER_GUIDE.md` written.
* Next action: the owner handover report for Prometheus Presence (all
  phases, commits, tests, builds, measurements median/p95, what is not validated: real mic/speakers on Windows, any
  real cloud provider, end-to-end speech latency, false wakes). README only after the owner validates on real
  hardware. Then ATLAS Presence A (audit + prototype) in `atlas/`. After Prometheus L: ATLAS Presence A–L in `atlas/` (blue identity, Rust owns state). No release without the owner.
  (Done: handover given in chat on 2026-12-29.)

## ATLAS Presence (2026-12-29) — Phase D done (voice modes, automatic sending), no version bump

* Core: `presence::ConversationMode {HandsFree, PushToTalk, Review(default)}` + `acknowledge_wake` in
  `PresenceSettings`; `Settings::migrate_conversation_mode` (no saved mode: `voice.auto_send` → PushToTalk, else
  Review); `update_settings` keeps `voice.auto_send = mode.sends_automatically()`, audits `presence.mode_changed`,
  releases the spotter in PushToTalk; `wake_feed` refuses in PushToTalk, `wake_status.mode/blocked`.
  `core/src/voice/speech.rs`: `analyse` (20 ms frames, floor = 10th percentile, threshold ×3 clamped 0.008–0.03,
  runs ≥100 ms, trailing 60 ms) and `doubt`; `voice_transcribe(pcm, rate, after_wake)` skips the recogniser for
  silence, strips "Atlas" after a wake (`stt::strip_wake_word`, moved from the window), sets `speech_ms`,
  `doubt`, `wake_word_only` on `Transcript`. Shell: `x-after-wake: 1` header; tray "Voice mode" submenu.
* Window: `src/features/presence/ConversationModes.tsx` (`MODES`, `chooseMode` one save, `ModePicker`,
  `ModeMenu` beside the mic); voice store `mode`, `draft {send, doubt}`, `Endpointer` (adaptive, learnMs 300,
  0.02–0.06); Companion sends `draft.send` (waits + toast when doubtful or a reply is running); Hands-free sets
  `awaitingReply` and VoiceProvider speaks it; `audio.chime()` on wake; Settings → Voice auto-send switch
  replaced by a pointer to the modes. Test hooks `__atlasVoice.chimes()/quiet()` (test builds).
* Verified locally: core lib 172 + voice/presence/wake integration tests; vitest 28 files / 182; typecheck; lint;
  e2e 31/31 + restart 1/1 (new test #22). Screenshots `17g-voice-modes.png`, `17e` retaken.
* Phase C CI (674ce58): atlas build ×3 + e2e ×2 green; atlas-voice-engines Windows + Ubuntu green; Windows
  real wake 8/10, 0 false, p95 8.2 ms (`atlas/docs/presence/wake_real_engine_windows_2026-12-29.json`).
* Not verified: real voices/rooms for doubt rules and end-of-speech values; tray Voice mode on Windows; whether
  the tone leaks into recordings through speakers.
* Next action: ATLAS Presence E — barge-in under 250 ms with echo cancellation (wake/voice activity while
  speaking → stop playback; measure AEC during playback per audit §8), then F (orb + personality).

## ATLAS Presence (2026-12-29) — Phase C done (local wake word “ATLAS”), no version bump

* Core: `atlas/core/src/voice/kws.rs` (sherpa-onnx 1.12.40 C API via `libloading` 0.8 from the installed TTS engine's
  `lib/`: ONNX Runtime first, then the C API; Windows `LOAD_LIBRARY_SEARCH_DLL_LOAD_DIR|DEFAULT_DIRS`; keyword
  `▁AT LA S @ATLAS` checked against `tokens.txt`; presets low 0.10/1.0, balanced 0.10/1.25, high 0.05/1.5;
  `FixtureKws` = 880 Hz tone for test builds); `core/src/wake.rs` (`wake_status`, `wake_feed` refused when off or
  Private, ≤1 s of 16 kHz per call, cooldown/speaking/busy ignored and counted, `PresenceEvent::Wake`, outcomes,
  timings p50/p95, load %); catalog `wake-kws-zipformer-gigaspeech-3.3m` (`ArtifactKind::WakeModel`, dir `wake`,
  sha f170013b…, 17 626 723 bytes); settings `presence.wake_word/wake_sensitivity/wake_cooldown_ms` (500–10 000 ms,
  `#[serde(default)]`), audited; a stale `wake_detected` (5 s) no longer blocks the next wake; spotter released when
  off/Private/sensitivity change/voice removal.
* Shell: commands `wake_status`, `wake_feed` (raw body, `spawn_blocking`), `wake_outcome`, `wake_reset_stats`; tray
  check item “Listen for “ATLAS””.
* Window: `src/features/presence/wakeMonitor.ts` (own capture graph on the shared AudioContext, 100 ms blocks, one
  request in flight, ≤1 s backlog, hand-over of post-wake audio as pre-roll, honest `suspended` state before a
  gesture); `WakeBridge.tsx` (controller, `WakeIndicator` ear in the rail, floating when immersive);
  `WakeSettings.tsx`; `useVoice.startListening("wake", {preroll})` with `WAKE_ENDPOINT` (RMS 0.02, 1 s silence,
  4 s no speech → cancelled + `wake_outcome(false)`), leading “Atlas” stripped; drafts only (auto-submit is D).
* Evaluation: `atlas/scripts/wake_eval.py` + `atlas/docs/presence/wake_eval_2026-12-29.json` (synthetic, 3 Piper
  voices × 3 speeds); real engine through the app path on Linux: `atlas/docs/presence/wake_real_engine_linux_2026-12-29.json`
  (9/10, 0/8 ordinary, 0/6 decoys, p95 9.6 ms per 100 ms, 2.4 % of a core). CI: `real_wake_word_hears_atlas_in_synthesised_speech`
  in `atlas-voice-engines.yml` (Windows + Ubuntu).
* Fixed on the way (found by the e2e run): a voice draft stayed in `useVoice.draft` after the conversation took it,
  so opening the Companion again later re-placed (or with auto-send, re-sent) an old spoken request. The page that
  places or sends a draft now consumes it (`consumeDraft(nonce)`, Companion and ORBIT); a wake also brings the
  conversation forward. The spotter now loads outside the monitor's lock.
* Verified locally: `cargo test --workspace` all green; vitest 27 files / 176 tests; typecheck; lint; e2e 30/30 +
  restart 1/1 (new wake test #21). One `sibling_bridge` failure seen once in a full run passed 6/6 alone and in the
  next full run (not related; watch it).
* Not verified: real microphone and voice; Windows runtime inside the app (WebView2 capture → core); monitoring while
  the window is hidden in the tray; end-to-end wake latency (target < 300 ms); real-room false-wake rates.
* Next action: ATLAS Presence D — STT + auto-submit with the modes Hands-free / Push-to-talk / Review before sending /
  Private; reuse `WAKE_ENDPOINT` as the voice-activity basis; Voice check report before tuning defaults.

## ATLAS Presence (2026-12-29) — Phase B done (state engine, talk shortcut, Private mode), no version bump

* Core: `atlas/core/src/presence.rs` (11 derived states, refusals recorded, 64-entry history, `Topic::Presence`);
  `settings.presence {private, talk_shortcut_enabled, talk_shortcut}` with `#[serde(default)]`; Private mode enforced
  in `presence_event` and `voice_transcribe`, audited `presence.private_on/off`; `desktop.rs` no longer reserves
  Ctrl+Shift+Space globally (`parse_summon_shortcut` refuses it for summon only); summon ≠ talk enforced.
* Shell: two shortcuts told apart by hot-key id, `reconcile_both` (swap-safe); tray "Private mode (microphone off)"
  check item; commands `presence_status/event/set_private/history`.
* Window: `useVoice.startListening(source)` asks the core first, sends listen_end/transcribed (refusal drops the
  audio/text), 350 ms toggle debounce; `src/features/presence/PresenceBridge.tsx` (playback/error events, closes the
  mic on Private, `atlas://talk` + `atlas://talk-refused`); Settings → Presence; Composer mic disabled in Private.
* Verified: `cargo test --workspace` green; vitest 26 files / 165 tests; typecheck; lint; e2e 30/30 locally (new
  Presence test #20; vault search read hardened against a stale element seen once). Screenshot
  `atlas/docs/screenshots/17e-presence-settings.png`. Docs: `atlas/docs/PRESENCE_ARCHITECTURE.md`, PRIVACY,
  ATLAS_DESKTOP_PRESENCE, WHATS_NEW_SCREENSHOTS, CURRENT_STATE.
* Not verified: a real talk-shortcut press from another app and the tray item on Windows hardware.
* Next action: ATLAS Presence C — local wake word "ATLAS" (sherpa-onnx keyword spotter spike: crate 2.x vs C API,
  Windows capture, never in Private mode, sends `wake` to the engine).

### Phase A (earlier the same day): audit + prototype, no code changed

* Directive: the owner-approved "ATLAS Co-Pilot — Presence Evolution" (full text was pasted in chat; ATLAS is a general
  co-pilot, blue identity, no Prometheus imports, no second history/memory/router/task store/approval system, no
  version/tag/release without the owner).
* Audit: `atlas/docs/PRESENCE_ARCHITECTURE_AUDIT.md` (extend vs new, shortcut conflict, wake-word evaluation,
  echo-cancellation finding: capture already requests `echoCancellation`, unmeasured during playback; risk-tier map;
  phase plan). Prototype: `atlas/docs/presence/` (7 boards on the real `src/orb/draw.ts`, Emblem and tokens; shots and
  production comparisons at 1320×860; typechecks under `tsconfig.app.json`).
* Decisions to carry into B: Ctrl+Shift+Space becomes the global talk shortcut (opt-in), the summon shortcut stays
  Ctrl+Alt+Space, `desktop.rs` reservation changes from "refused" to "talk shortcut"; Presence settings follow the
  production single-column Settings layout (the prototype's two columns were for one-screen review only); new state
  machine `core/src/presence.rs`, settings section with `#[serde(default)]`.
* Next action: ATLAS Presence B — `core/src/presence.rs` lifecycle state machine (Rust-owned, emitted as a topic),
  talk shortcut through the existing registrar in `src-tauri/src/presence.rs`, Private mode; Rust + vitest +
  typecheck + lint + e2e; then C (sherpa-onnx keyword spotter spike: crate 2.x vs C API, Windows capture).

