# Prometheus: current state

**Updated:** 2026-12-29 (Presence Phases A–L) · **Branch:** `claude/prometheus-ai-evaluation-pxqzfr` · **Desktop version:** 2.7.0
(published under the owner's standing release authorisation once every Windows check passes) · Atlas (`atlas/`) is a separate product with its own state file (ATLAS 1.2.0 published 2026-12-28; its state: `atlas/docs/project/CURRENT_STATE.md`).

**Next generation (2026-12-13):** baseline audit `NEXT_GENERATION_AUDIT.md`. **P0 (foundations) implemented**, no
version bump and nothing published:
* **CI:** `prometheus-tests.yml` runs the full test suite, the desktop self-test and the upgrade gate on Linux on every
  push and pull request that touches Prometheus (any failure fails the job). The Windows workflow
  `prometheus-desktop.yml` still runs only on `prometheus-desktop-v*` tags and manual dispatch, with all its gates.
* **Upgrade gate:** the Windows workflow now installs the **previous published release's real installer** (SHA-256
  checked against its `SHA256SUMS.txt`). That release's own code writes memory (added, confirmed, forgotten),
  a desktop conversation, a terminal session, two experiments with a CSV table, a reminder and settings
  (`packaging/upgrade_gate.py`). After the upgrade, the files must be byte-identical and this build's code must read
  every item back (21 checks, including experiment re-runs). It replaces the old same-code-as-0.0.9 marker-file check.
  The publish job now refuses to touch an already-published release.
* **Honesty:** the system prompt no longer claims unrestricted OS authority; it describes the real tool and approval
  model. The unsourced per-provider price guesses were removed: usage is reported as token counts only.
  The prompt opens with a "PROMETHEUS" line: ATLAS's sibling integration test recognises Prometheus's prompt by it (the
  first P0 version dropped it and broke that test; fixed in `e65b36b`).
* **ATLAS** (separate product): A0 and A1 were done in the same session; see `atlas/docs/project/CURRENT_STATE.md`.

**P1 — engineering registry 2.0 (2026-12-28), implemented**, no version bump and nothing published:
* Every engineering model has metadata (`eng/metadata.py`): its own version, parameters with units and valid ranges,
  outputs with units, assumptions, limitations, validation class and evidence. The Engineering Lab shows it, and
  `docs/validation/MODEL_REGISTER.md` plus the model table in `VALIDATION.md` are generated from it (a test fails if stale).
* Inputs may be `{"value": 30, "unit": "km"}` and are converted centrally (`eng/units.py`); incompatible dimensions and
  unknown units are refused; bare numbers keep working in the declared (SI) units with an info diagnostic; values
  outside the stated range give a warning; non-finite inputs are refused and non-finite outputs are flagged.
* The atmosphere ambiguity is explicit: `altitude_type` geometric | geopotential, each calculator keeping its old default.
* Experiment records (schema /2, /1 still read) keep units, per-model version, warnings and diagnostics; old records
  still load and reproduce (outputs added later are listed, not counted as differences).

**P2 — engineering project store (2026-12-28), implemented**, no version bump and nothing published
(`ENGINEERING_PROJECTS.md`):
* Engineering → **Engineering projects**: brief, objectives, requirements with measurable acceptance criteria,
  constraints, assumptions, decisions with rationale, revisions, risks, validation evidence, linked experiments and
  reports, history. Separate from *Project intelligence* (workspace folders for Forge).
* `eng/projects.py`, schema `prometheus.eng_project/1`, one atomic JSON file per project in
  `engineering/projects/`. Stale writes refused, unreadable files moved aside and listed, newer schemas read-only,
  backup before any schema change, archive instead of delete, removed items kept in history.
* Experiments stay the authoritative records: linking never edits an experiment file; runs recorded into a project
  carry optional `project`/`revision`. Requirements are assessed from stored outputs with unit conversion (a model
  result is never presented as a measurement). Export: JSON bundle with full linked records and hashes, plus Markdown.
* The Lab's *Run & record* can target a project and revision; *Link* adds the selected experiment to a project.
  The assistant can read, assess, export and link projects (`engineering_lab`), not author requirements or decisions.
* Tests: `tests/test_eng_projects.py` (34), desktop smoke, self-test `eng_projects`, upgrade gate seeds and verifies a
  project. `packaging/prometheus.spec` now lists every `eng` module (P1 had omitted `eng.units` and `eng.metadata`;
  they were bundled only through imports), and a test keeps it complete.

**P3 — one unit registry, one catalogue, revision comparisons (2026-12-28), implemented**, no version bump and nothing
published (`validation/UNITS.md`, `validation/UNIT_MIGRATION.md`, `validation/CATALOGUE.md`):
* **Units:** `eng/units.py` is the only conversion table (named, case-sensitive symbols, explicit aliases; `KN` is refused
  as ambiguous, `MPA` as a case mismatch, energy and torque kept apart, overflow refused). `engineering_calc`
  `convert_units` is an adapter over it: old lower-case spellings still work with `interpreted_as` and a warning; the old
  force-to-speed defect (`kN` → `m/s`) is fixed. Temperature differences (`difference=True`) refuse degC/degF.
  `docs/validation/UNITS.md` is generated (staleness test); NIST SP 811 reference tests; every old unit pair regression-tested.
* **Catalogue (audit T-2 resolved):** the 15 closed-form engineering_calc calculators are registered models (41 in all);
  `isa_atmosphere` and `truss` are deprecated adapters over `standard_atmosphere_1976` and `truss_stiffness` (their
  second implementations were removed). Same tool names and result shapes.
* **Comparisons:** `eng/compare.py` compares stored runs only (no model run), naming model version, units and
  assumptions per run and flagging runs that are not like for like; `comparison_id` + `verify` make it reproducible.
  `engineering_lab` action `compare`; Engineering projects → Revisions → **Compare**.
* **Optimisation provenance:** cantilever_optimisation 1.1.0 / truss_sizing 1.2.0 record `solver`, `constraints` and
  every `infeasible` candidate (invalid tube geometries were skipped silently before).
* Tests: `test_units_registry.py`, `test_eng_catalogue.py`, `test_eng_compare.py`; suite 765 passed, 2 skipped; self-test
  ok (comparison round trip); upgrade gate 28 checks, same-code and seeded by `d2d9c8b`.

**P4 — engineering intelligence (2026-12-28), implemented**, no version bump and nothing published
(`ENGINEERING_INTELLIGENCE.md`):
* **Studies over any registered model** (`eng/studies.py`, registered as `parameter_sweep` with a Pareto front,
  `sensitivity` and `model_uncertainty` with GUM and Monte Carlo side by side): every number is a run of the named model
  and version; studies are recorded, re-run and compared like other runs; an over-long study is refused up front.
* **Requirements-to-model suggestions and guided workflows** (`eng/advisor.py`): deterministic catalogue matching on
  the acceptance output, its physical dimension and words; Projects → Requirements → *Suggest models* opens the chosen
  model in the Lab aimed at the project revision, with the steps.
* **Assistant proposals need a person:** the `engineering_lab` tool can only *propose* requirements, constraints,
  assumptions, decisions and risks (stored apart as pending); the store refuses accept/reject/add from the assistant;
  accepted items carry their origin. Desktop: *Proposals* tab, labelled ASSISTANT SUGGESTION.
* **Decision records cite saved comparisons** (verified against the stored runs whenever shown or exported).
* **Technical report** (Export): results by experiment with units, versions, validation and assumptions; saved
  comparisons with verification; assistant proposals in their own section, accepted items marked.
* Tests: `test_eng_studies.py`, `test_eng_intelligence.py`; self-test (study, suggestion, proposal guard); upgrade gate 29
  checks (same code and seeded by `7eb2dfb`); screenshots 20-27. Project schema unchanged (additive optional lists).

**P5 — physical engineering and arm safety (2026-12-28), implemented in software**, no version bump and nothing
published. **No bench (HIL) or physical test has been performed; the arm is not physically validated.**
(`hardware/ARM_SAFETY.md`, `hardware/ARM_BRINGUP.md`, `hardware/ARM_VALIDATION_SEQUENCE.md`, `hardware/ARM_VALIDATION_REPORT.md`):
* **Resume vulnerability fixed.** Protocol 2 (`arduino/arm_controller/arm_controller.ino` build 200, `arm_bridge.py`):
  boot DISARMED with servos detached; HELLO session + strictly increasing sequence numbers; arming only by
  ARM_REQUEST → single-use challenge → ARM_CONFIRM; watchdog, e-stop (software and NC loop on D2) and hardware faults
  latch and are never cleared by reconnecting or by valid, repeated or delayed frames (HELLO + ACK_FAULT + deliberate arm);
  out-of-range angles refused, never clamped; `CLEAR_ESTOP` retired. The state machine is data
  (`arm_bridge.TRANSITIONS`, 22 rows), and the document's table is generated from it (test keeps it current).
* **Two firmware implementations under test:** the Python model and the sketch itself compiled for the host against a
  stub of the Arduino API (`eng/firmware_native.py`, `tests/firmware/`); same scenarios (`tests/arm_scenarios.py`),
  conformance to every transition row, a differential byte-for-byte comparison, and mutation tests (the protocol-1
  resume bug and a boot-motion bug compiled back in are caught). CI job `firmware-avr` compiles the sketch for Uno/Nano.
* **Host enforcement on every path:** `ArmBridge` needs a named operator to arm, a fresh ARMED status to move, and
  latches its own fault; `arm_demo.py` needs an interactive terminal; `eng.arm_benchmark.execute` refuses an unarmed
  bridge; the assistant has no tool that can connect, arm or move (`tests/test_arm_safety_boundaries.py`).
* **Bench HIL** `python -m eng.hil` (`--sim`, `--native`, `--port … --servo-power-disconnected`): 34 checks, identity
  and evidence class in every report; NOT RUN is never PASS.
* **Desktop:** the page is now "Robot arm" (saved "Robot arm (simulation)" still opens it) with *Simulation studio* and
  *Controller link*: the controller's real state, E-STOP, Disarm, Acknowledge fault, deliberate Arm (checklist, typed
  ARM, name, audited), no motion commands, a dead man (a frozen window stops heartbeats). Default target is the
  labelled simulated controller. Screenshots `docs/screenshots/arm-safety/`.
* **Owner-run validation:** `eng/arm_validation.py` V01–V13 with methods, units, repeats, criteria (design / proposed /
  UNVERIFIED) and record templates; scoring never passes without evidence or a confirmed criterion; only PASS becomes
  "hardware tested" in the experiment store.
* Tests: suite 912 passed, 2 skipped; self-test `arm_safety` ok (34 bench checks, arm without a person refused, serial
  ports listable via pyserial, now a dependency); upgrade gate same code and seeded by `8ac140f` ok.

* CI for P5 (commit `8793a1e`): `prometheus-tests` run 52311424721 passed (incl. `firmware-avr`, the sketch compiled for
  Uno/Nano); Windows `prometheus-desktop` dispatch run 52311434715 passed (build, self-test, install, upgrade gate,
  uninstall). The first Windows run on `ae688ed` failed: the host-compiled firmware DLL did not load under MinGW;
  fixed in `8793a1e`.

**Presence (owner-approved master directive 2026-12-29), Phases A–L implemented**, no version bump and nothing
published. The owner approved the whole programme (wake word, hotkey, hands-free voice, barge-in, desktop orb, spoken
personality, optional premium voice and Anthropic, awareness, risk-tiered actions, proactive notices, engineering);
phases A→L in order. Docs: `PRESENCE_ARCHITECTURE_AUDIT.md`, `PRESENCE_ARCHITECTURE.md`, `PRESENCE_PRIVACY.md`,
`PRESENCE_VALIDATION_REPORT.md`; prototype `redesign/prototypes/presence/`.
* **A:** audit + interactive prototype (866c58e).
* **B (b02fa02, Windows CI green):** `app/services/presence/state.py` voice-phase machine (the only voice state;
  conversation state stays the Cockpit's, the orb's state is computed by `display_state`); system-wide
  Ctrl+Shift+Space (`hotkey.py`: RegisterHotKey on Windows, XGrabKey on X11, honest "none" elsewhere); Private mode
  (`privacy.py` gate checked by every recorder; tray + Settings → Presence).
* **C–D:** local wake word "Prometheus" (sherpa-onnx keyword spotter, `wake.py`; models downloaded on demand with
  pinned SHA-256, `models.py`); Silero voice activity + endpointer (`vad.py`); one microphone owner (`audio.py`);
  hands-free submission with transcript checks (`transcript.py`); `sherpa-onnx==1.12.40` added to requirements, CI
  and the installer. Wake word is **off by default**. Synthetic accuracy: 53/60 detected, 2/90 false on near-word decoys.
  Windows CI (f23d52f, run 52502388442) green: real downloads, 2/6 synthetic renditions woke, both transcribed exactly
  by whisper.cpp; packaged self-test loads the sherpa-onnx runtime; RegisterHotKey test ran and passed.
* **E:** barge-in (`echo.py`: playback reference fed by the speech player's tap, streaming resampler, frequency-domain
  echo canceller, voice-band detector), "Interrupt by talking" **off by default**. Simulated rooms with Piper speech:
  1/50 false stops, 147/150 interruptions detected, median 115 ms / p95 158 ms (person as loud as the echo);
  not armed during the first 4 s of playback in a session.
* **F:** the floating orb shows the voice phase, a real microphone dot (device open/close from the engine) and a
  caption of what was heard and said; "always" mode and three sizes (Settings → Presence). Spoken replies are a
  separate track (`spoken.py`): brief opening + "The rest is on screen." for voice requests, "On it." when a tool
  starts, failure line, hush after barge-in; voice requests are answered aloud with the on-device voice only.
* **G:** optional premium voice (ElevenLabs REST, owner's own key in the credential store, disclosure + agreement,
  monthly character count, falls back to the local voice). Request built from the current API docs; **no real call
  made** (host unreachable here, no key). `PRESENCE_VOICE_PROVIDERS.md`.
* **H:** optional Anthropic provider (`anthropic_provider.py`, official SDK, OpenAI-shape adapter; paid, off by
  default behind a disclosure) and routing profiles Fast/Standard/Heavy/Local/Manual on the existing router; a free
  provider never falls back to a paid one. **No live Anthropic call made.** CLAUDE.md provider note updated.
  Windows run 52515494587 green.
* **I:** desktop awareness (`awareness.py`): a framed, untrusted context note per request (time, workspace, today's
  changed files, next reminder; the last other app only if allowed, sampled on real events, never stored);
  "look at my screen" only from the owner's own message, 1.5 s cancellable countdown with the orb's LOOKING state,
  one in-memory picture sent with that message only, never saved; pictures route only to image-capable models.
* **J:** risk tiers on the existing gate (`risk.py`): auto-approve covers moderate only; high and critical always
  ask; critical needs a typed code. Approvals in words (typed or spoken) for the one waiting card: bound to the exact
  action, single use, 3-minute expiry, stale speech and ambiguous or blanket replies rejected, audited. Low-risk
  desktop actions `open_website`/`open_file`. `PRESENCE_SECURITY.md`.
* **K:** proactive notices from real events (reminders, replies and failures while away, waiting approvals) by
  priority: toast in front, orb caption + tray when away; quiet hours hold non-urgent notices; repeats counted;
  bursts folded; persistent 14-day history in the bell; optional morning brief made locally from real data.
* **L:** "what's happening with my project?" → `engineering_lab project_status` (read-only summary from the record
  and stored runs, honest about model vs physical results); test runs, builds, recorded experiments, all-met
  milestones and Forge mission steps become notices; per-kind notice controls. User guide:
  `docs/PRESENCE_USER_GUIDE.md`; measurements (median/p95) in the validation report.
* Not verified anywhere: a real microphone, a person's voice, real rooms and speakers, the orb on a real Windows
  desktop, a real ElevenLabs or Anthropic call, a real screen grab or foreground-window read on Windows, a vision
  model answering about a picture. Next: owner handover, then validation on a real Windows desktop with a microphone.

**Command cockpit (2026-12-28), implemented**, no version bump and nothing published
(`PROMETHEUS_COMMAND_VISUAL_REPORT.md`, mockup in `redesign/prototypes/command-cockpit/`):
* Overview → **Cockpit**, added after Home (Home unchanged): live telemetry with source, unit and interval (GPU always
  "not available": no portable source), the solar reactor showing the Companion's real state, an event feed from real
  signals and notifications, a dock with drop zone (path only, never opened), Talk, Send and a hard INTERRUPT (Esc).
  It is a front over the Companion: one conversation, worker and approval gate; approvals are shown and can be
  denied, never approved, from the Cockpit.
* Interrupt stops reply, tool loop and speech and denies a waiting approval; with a controller link open and the
  setting on (default) it also sends E-STOP.
* Spatial view over the real stores (conversations, engineering projects, reminders, experiments, memory);
  positions in `cockpit_spatial.json`.
* Floating orb (`app/ui/orb_window.py`): frameless, on top, no focus, drag, menu, position per screen with a primary
  fallback; **off by default**; shown only while the main window is not in front.
* Hand gestures (`app/services/gestures.py`): experimental, **off by default**, consent dialog, camera only while the
  Cockpit is shown, CAMERA ON pill; open palm held 1 s = Interrupt; needs opencv-python + mediapipe (not dependencies,
  not installed here: the setting says so and stays disabled).
* Settings → Cockpit. New settings keys `cockpit_*` (defaults keep old behaviour).
* Tests: `tests/test_cockpit.py` (43, one drives the real window); suite 955 passed, 2 skipped; self-test ok; upgrade gate
  ok. Screenshots `screenshots/prometheus-command/` (15). CI green on `44376df`: Windows run 52323948930 (build, install,
  upgrade gate, uninstall, Windows tests) and `prometheus-tests` 52323951112. The Windows test run found two real faults
  (timestamps Windows cannot format; text fitting with a wider font), fixed in `17b99b4`/`1171abb`/`44376df`.
  Not verified: a physical Windows desktop (Segoe UI text, real monitors), camera, microphone.

**2.7.0 (2026-12-03), [published](https://github.com/Nacrozma/Prometheus/releases/tag/prometheus-desktop-v2.7.0)** on the
owner's instruction ("Release them ALL") after every Windows check passed (run 47165206049, commit `06bc587`): Stellar
Genesis start-up sequence with the launch sun ported from the approved mockup (`app/ui/launch.py`,
`app/ui/launch_sun.py`). Installer SHA-256 `6879acea7119361013861d8761e3d4f5f8c71a8e30761cba0228f407f2df85bb`. Not yet
watched on a physical Windows PC (the notes say so). See `RELEASE_NOTES_2.7.0.md`.

Prometheus 2.0 "Renaissance" is implemented and tested on Linux, through three passes: the Renaissance
(design system, shell, new capabilities), the experience-first redesign (a distinct environment per
screen, toasts, activity centre) and the Second Birth (the birth-of-the-sun launch, distinct avatar
states, approval cards with real diffs, memory map, grouped search, secure-storage explanation). Windows
CI builds, installs and tests on release tags and manual runs (corrected 2026-12-13: it never ran on every push; the
Linux suite does since P0). **Released 2026-11-17 with the owner's approval as
[prometheus-desktop-v2.0.0](https://github.com/Nacrozma/Prometheus/releases/tag/prometheus-desktop-v2.0.0)** (unsigned installer).

**2.6.0 (2026-11-21):** the engineering laboratory (`eng/`, Engineering → Engineering lab, `engineering_lab` tool):
stiffness-method structures, machine design, design optimisation, 1976 atmosphere to 86 km, compressible flow, nozzles,
RK4 3-DOF trajectories, control sandbox, arm dynamics, uncertainty, experiment records, reports. Arm firmware boots
disarmed with an optional hardware e-stop loop; bench HIL harness; bring-up procedure. **No hardware test has been
done**: see `VALIDATION.md` (status of every model) and `ENGINEERING_JOURNAL.md`. [Published](https://github.com/Nacrozma/Prometheus/releases/tag/prometheus-desktop-v2.6.0) (commit `c140050`); installer SHA-256 `6e18bc6e6fbba8b86e646c684e321e60f397005b9563bf81ade668cce36ea45d`.

**2.5.0 (2026-11-20):** ORBIT closer to the owner's reference image — particle-torus core with a geodesic shell, curved connections, chamfered panels with real actions (Compare ideas, + Add, Edit brief), full-screen heads-up layer in immersive mode; see `RELEASE_NOTES_2.5.0.md`. [Published](https://github.com/Nacrozma/Prometheus/releases/tag/prometheus-desktop-v2.5.0) (run 20); installer SHA-256 `79446b8b976842861d46cc833305b49108c10e5b2fedfdc3220f5625cddb6dd5`.

**2.4.0 (2026-11-20, [published](https://github.com/Nacrozma/Prometheus/releases/tag/prometheus-desktop-v2.4.0), SHA-256 `c30f115c3e5cd5f82403da4c590e7ac9a5c0533524f276fa7837c2691ed80b5f`):** the ORBIT universe (layered solar core, holographic panels, project journey, four environments); see `ORBIT_UNIVERSE_REPORT.md`.

**2.3.0 (2026-11-19):** [spoken replies with a local voice](https://github.com/Nacrozma/Prometheus/releases/tag/prometheus-desktop-v2.3.0), one shared speech service; see `VOICE_EXPERIENCE_REPORT.md`.

**Releases 2026-11-19 (owner-approved):** [2.1.0](https://github.com/Nacrozma/Prometheus/releases/tag/prometheus-desktop-v2.1.0) (ORBIT) and
[2.2.0](https://github.com/Nacrozma/Prometheus/releases/tag/prometheus-desktop-v2.2.0) (voice input set up in Settings → Voice: whisper.cpp + model,
SHA-256 verified; `app/services/local_stt.py`, `app/ui/voice_setup.py`). 2.2.0 installer SHA-256
`1f1f1c757d41b121e9a5917daf3780fe1d51977b7effe05d12f07b5dc705c5c3`. Speech output is still online edge-tts.

**ORBIT:** a voice-first planning space — talk with Prometheus, the plan forms as
orbits around the sun, versioned plans you edit by voice or by hand, approval, workflows mapped to real
capabilities under per-mission autonomy and the existing approval gates, restart recovery that never re-runs a step.
Code: `app/services/orbit.py`, `orbit_voice.py`, `app/ui/pages/orbit.py`. Docs: `ORBIT_*.md`. Atlas received its
own independent ORBIT in `atlas/` (authorised by the ORBIT directive).

Waiting for the owner: the first test on a physical Windows PC; decisions on new providers (paid
services) and code signing.

Read next: `ORBIT_RELEASE_READINESS.md`, `ORBIT_ARCHITECTURE_AUDIT.md`, `../CLAUDE.md` (the permanent project constitution), `SESSION_HANDOVER.md`,
`RENAISSANCE_SECOND_BIRTH_AUDIT.md`, `RENAISSANCE_PRODUCT_EXPERIENCE.md`, `RENAISSANCE_PAGE_SPECIFICATIONS.md`,
`RENAISSANCE_TEST_REPORT.md`, `RENAISSANCE_FEATURES.md`.
