# Prometheus next-generation baseline audit (Prometheus Desktop 2.7.0)

**Date:** 2026-12-13 · **Scope:** the owner's "ATLAS & Prometheus Next-Generation Transformational Roadmap",
step 2 ("Run the Prometheus 2.7.0 baseline audit"). This is an audit only: no application code, engineering data,
experiment records or release artifacts were changed.

**Code audited:** tag `prometheus-desktop-v2.7.0` (`06bc587`). The branch head (`04cc65b`) has no changes since that tag in
`app/`, `eng/`, `prometheus.py`, `gui_*.py`, `packaging/`, `arduino/` or the root modules.

**Companion report:** ATLAS has its own audit in `../atlas/docs/NEXT_GENERATION_AUDIT.md`. The two products share no code.

**Evidence classes:** **Verified** = code read or run in this audit · **Partially verified** = code read, not exercised
end to end · **Unverified** = only documentation says so · **Proposed** = a recommendation.

**Hardware:** no board, servo, camera or instrument was connected in this audit or at any earlier time
(`docs/VALIDATION.md`: "No capability in this document is hardware tested"). Nothing below claims physical validation.

**Status update (2026-12-13, P0 implemented):** the owner's "Prometheus Next-Generation Transformation Programme"
assigned P0 (foundations) first. Done in that change, with no version bump and nothing published:
* T-5: the price guesses were removed (usage is reported as token counts only);
* T-6: a Linux push and pull-request CI (`.github/workflows/prometheus-tests.yml`) was added, and the upgrade gate now
  upgrades from the previous published release with seeded data (`packaging/upgrade_gate.py`);
* T-7: `CURRENT_STATE.md` and the other CI claims were corrected;
* the system prompt no longer claims unrestricted OS authority. (Its first version dropped the "PROMETHEUS" name that
  ATLAS's sibling integration test looks for; restored in `e65b36b`. Lesson: a Prometheus change can break `atlas.yml`.)

**Status update (2026-12-28, P1 implemented: engineering registry 2.0):** no version bump, nothing published.
* N-3, N-5, P-4: every registered model has structured metadata in `eng/metadata.py` (stable id, own version, parameter
  descriptions, units and valid ranges, outputs with units, assumptions, limitations, validation class, evidence,
  deprecation fields). `eng/registry.py` converts explicit `{"value": x, "unit": "..."}` inputs centrally
  (`eng/units.py`, case-sensitive, dimension-checked), reads bare numbers in the declared units (SI unless the name
  says otherwise) with an info diagnostic, refuses incompatible dimensions and unknown units, and warns outside the
  stated range. Experiment records (schema `prometheus.experiment/2`; `/1` still read) keep the units, the per-model
  version, the inputs as passed to the model, warnings and diagnostics.
* N-4: both calculators now take `altitude_type`; each keeps its earlier reading by default (eng: geometric,
  `engineering_calc`: geopotential) and says which it used. They agree once told the same altitude type (tested).
* N-7: non-finite inputs are refused (`non_finite_input`); non-finite outputs carry `infinite_output` (info) or
  `non_finite_output` (warning, NaN) diagnostics with their paths.
* P-5: each model has its own version; the package `MODEL_VERSION` is frozen at 1.0.0 (what old records hold).
  `standard_atmosphere_1976` and `truss_sizing` are 1.1.0. `truss_sizing` records stored no outputs before (its
  results came back beside an empty `results`); fixed, and an old empty record re-runs as "nothing stored to compare".
* `rerun` compares only the outputs a record stored and lists outputs added since, so old records still reproduce.
* `docs/validation/MODEL_REGISTER.md` and the model table in `VALIDATION.md` are generated from the metadata
  (`python tools/gen_model_register.py`); a test fails when they are stale. The Engineering Lab shows the metadata.
Plan items 2 and 3 of §12 are done; T-2 (two catalogues) remains for P3.

**Status update (2026-12-28, P2 implemented: engineering project store):** no version bump, nothing published.
Details in `docs/ENGINEERING_PROJECTS.md`.
* Gap 1 and P-6: engineering projects (`eng/projects.py`, schema `prometheus.eng_project/1`, one atomic JSON file per
  project) hold the brief, objectives, requirements with measurable acceptance criteria, constraints, assumptions,
  decisions with rationale, revisions, risks, validation evidence, linked experiments and reports, and an append-only
  history. Experiments stay the authoritative numerical records; linking never edits an experiment file. New runs
  recorded into a project carry optional `project` and `revision` fields.
* Safe loading: stale writers are refused (`rev`), unreadable files are moved aside and listed, newer schemas open
  read-only, a schema change backs the old file up first, projects are archived rather than deleted.
* Requirements are assessed from stored experiment outputs with unit conversion; export writes the project, the
  assessment, the full linked records with hashes, and a readable report.
* Desktop: Engineering → *Engineering projects* (separate from *Project intelligence*, which remains workspace
  folders); the Lab records runs into a project and links existing experiments.
Plan item 4 of §12 is done. Revision comparison (§11 item 5) is P3; AI-proposed project facts with confirmation are P4.


**Status update (2026-12-28, P3 implemented: catalogue unification and revision intelligence):** no version bump,
nothing published. Details in `docs/validation/UNIT_MIGRATION.md`, `docs/validation/CATALOGUE.md`, `docs/validation/UNITS.md`.
* T-2 / N-4 / Gap 4 resolved: one catalogue (`eng/registry.py`, 41 models). The 15 closed-form `engineering_calc`
  calculators are registered with metadata and validation entries; `isa_atmosphere` and `truss` are deprecated adapters
  over `standard_atmosphere_1976` and `truss_stiffness`, and their second implementations are gone. Tool names and
  result shapes are unchanged.
* §11 item 2: units convert through one table. `engineering.convert_units` is an adapter over `eng.units` with an
  explicit legacy-spelling map; the old table's case folding and its `kN` → `m/s` defect are gone; deliberate changes
  are listed in UNIT_MIGRATION.md.
* §11 item 5: `eng/compare.py` compares revisions and experiments from stored runs (no model run), naming model version,
  units and assumptions, with a reproducible `comparison_id` and `verify`.
* §11 item 6: the optimisation models record solver settings, constraints and every infeasible candidate.
Plan item 5 of §12 is done. P4 (engineering intelligence) builds on this.

**Status update (2026-12-28, P4 implemented: engineering intelligence):** no version bump, nothing published. Details in
`docs/ENGINEERING_INTELLIGENCE.md`.
* Requirements-to-model suggestions and guided calculation workflows (`eng/advisor.py`), deterministic.
* Parameter sweeps with Pareto fronts, sensitivity and uncertainty over any registered model (`eng/studies.py`), recorded
  and comparable like other runs.
* Decision records cite saved, verifiable comparisons; the export is an evidence-backed technical report.
* AI interpretation is separated structurally (pending proposals, never facts until a person accepts; the store refuses
  confirmation from the assistant) and visually (Proposals tab, ASSISTANT SUGGESTION banner, its own report section).
P5 (hardware safety, 2026-12-28): done in software. The resume vulnerability in item 6 below is fixed (protocol 2: latched
faults, sessions, challenge-based arming, no resume after reconnect), verified on the model and on the sketch compiled for
the host, with a mutation test proving the tests catch the old behaviour; the desktop shows the controller's real state;
bring-up, validation sequence and report are in `docs/hardware/`. **No physical or bench testing has been done.**
Results are recorded in `CURRENT_STATE.md` and `SESSION_HANDOVER.md`. The rest of this report is the original baseline,
unchanged.

---

## 1. Summary

Prometheus 2.7.0 has three front ends (terminal, the `gui_orb.py` HUD, the PyQt6 desktop app in `app/`) over one Python
core (`prometheus.py`, 4 898 lines, plus focused modules). It also has a separate numerical engineering laboratory (`eng/`,
3 646 lines, numpy only) and Arduino arm firmware. The engineering laboratory is the strongest base for the roadmap:
* every model runs through one registry;
* experiments record inputs, a provenance hash, software versions and a guarded validation status;
* re-runs report reproducibility;
* `docs/VALIDATION.md` classifies every `eng/` model.

The gaps that matter most for the Engineering Lifecycle Studio, all verified in code:

1. **There is no engineering project.**
   * Experiments have no project field (`eng/experiments.py:96-102`).
   * Memory is global, not per project (`memory_graph.py`).
   * "Projects" in the desktop app are workspace folders for Forge (`app/services/project_intel.py`).
   * Requirements, constraints, revisions and decisions have no home.
2. **Units are a convention, not a contract.**
   * Models take bare numbers in SI by convention.
   * The registry declares no units or valid ranges per parameter (`eng/registry.py:180-205`).
   * Experiment runs store `"units": {}` (`eng/experiments.py:157-166` never passes units).
   * Two atmosphere calculators read the same `altitude_m` input differently: geopotential in `engineering.py:277`,
     geometric in `eng/atmosphere.py:1`. At 11 km their pressures differ by 0.3% (22 632 Pa vs 22 700 Pa, measured
     in this audit).
3. **Model metadata is thin.**
   * There is one global `MODEL_VERSION = "1.0.0"` (`eng/__init__.py:22`), not one per model.
   * Validation status lives only in `docs/VALIDATION.md`, not in the registry.
   * The 18 older closed-form calculators in `engineering.py` are not in the validation register at all.
4. **Two engineering catalogues overlap:**
   * `engineering_calc` (`engineering.py`, 31 entries): 18 native calculators (simple truss, ISA atmosphere, orbits,
     beams, …) plus 13 `eng` models registered into it (`engineering.py:389-412`);
   * `engineering_lab` (`eng/registry.py`, 24 models: stiffness truss, 1976 atmosphere, …).
   The shared models run the same code; the native ones duplicate `eng` capabilities with different conventions.
5. **Release and continuous-integration gaps:**
   * The full test suite runs only when the Windows release workflow is triggered by hand or by a tag; there is no
     test run on push (`.github/workflows/prometheus-desktop.yml` triggers).
   * The upgrade gate upgrades from the *same code* rebuilt as version 0.0.9, not from the previous published release,
     and checks only a marker file (`prometheus-desktop.yml:102-136`). The roadmap requires an upgrade test from the
     immediately previous public release with real data.
6. **Hardware safety design point:** after a watchdog link loss, the firmware returns to the active state on the next
   valid frame, without a deliberate re-arm (`arduino/arm_controller/arm_controller.ino:99-100`). This is safe while the
   host sends nothing. A host that reconnects and sends a stale command moves the arm. It is documented in code, but not
   called out in `docs/hardware/ARM_BRINGUP.md`. *(Fixed in P5: `docs/hardware/ARM_SAFETY.md` §1.)*

**Recommendation (proposed):** Phase A as the roadmap describes it, in this order:
1. per-model metadata (units, ranges, version, validation status) in the registry;
2. an engineering project record that owns requirements, assumptions, experiments and revisions;
3. units captured in every experiment;
4. one atmosphere definition (or explicit `altitude_kind`);
5. a push CI job and a real previous-release upgrade gate.

Hardware work (Phase D) should start with the bring-up procedure that already exists (`docs/hardware/ARM_BRINGUP.md`)
and the link-loss re-arm decision.

---

## 2. Architecture map (verified)

```
prometheus.py        core (4 898 lines): data paths, memory facade, RAG, sessions, scheduler, conscience tripwire,
                     MultiProviderClient + RotatingLLMRouter (Groq, OpenRouter, Cerebras, Ollama), 33 built-in tools,
                     dispatch_tool (policy → tool → audit → reflection), REPL, slash commands
memory_graph.py      typed knowledge graph (entities, facts with source/confidence/status, relations), one JSON file
safety.py            policy (deny / confirm lists), audit log (hash-chained JSONL), undo
reflection.py        tool statistics and lessons;  skill_forge.py  learned skills (static policy, tests, sandbox)
patch_gate.py        self-patch proposals checked (parse, required symbols, tests on a patched copy)
state_io.py          atomic JSON writes (temp + fsync + replace), corrupt-file quarantine
obsidian_memory.py   Obsidian mirror and ingest;  sibling_adapter.py  localhost adapter for ATLAS
engineering.py       18 closed-form calculators incl. unit conversion, plus 13 eng models (engineering_calc tool)
eng/                 engineering laboratory (engineering_lab tool, Engineering → Engineering lab)
  registry.py          24 runnable models, one code path, JSON-safe results, never raises
  experiments.py       experiment records, provenance hash, guarded "hardware tested", rerun, data logger
  structures, machine, optimize, atmosphere, compressible, propulsion, trajectory, control,
  arm_dynamics, arm_benchmark, calibration, hil, gesture_lab, uncertainty, plots, report
arm_sim.py / arm_bridge.py / arm_gesture.py / arm_demo.py   arm IK + safety envelope, serial protocol, gesture filters
arduino/arm_controller/arm_controller.ino   firmware: boots disarmed, e-stop latch, watchdog, slew, clamps, CRC-8
app/                 PyQt6 desktop: application.py, launcher, settings, credentials (keyring), migration, single instance
  services/          core facade, conversations, approval diffs, forge_missions, orbit*, speech, local_stt, search, …
  ui/                main window, 13 pages, launch sequence (Stellar Genesis), solar avatar, ORBIT universe, eng_lab
gui_orb.py           the HUD; also hosts PrometheusWorker (the streaming/tool loop and the confirmation gate used by app/)
packaging/           PyInstaller spec + Inno Setup script;  tests/  33 test files (pytest/unittest)
```

**Persistence:** JSON and JSONL files in the data folder (`PROMETHEUS_HOME`, `%APPDATA%\Prometheus` when installed),
written atomically through `state_io.py`. There is no database.

**Where approval is enforced:**
* Model-initiated tool calls go through `PrometheusWorker._confirm_tool` (`gui_orb.py:1077-1083`), which asks for every
  tool in `DANGEROUS_TOOLS` unless auto-approve is on. Auto-approve is forced off in Forge missions
  (`app/ui/pages/companion.py:822`) and in ORBIT (`app/ui/pages/orbit.py:1195`).
* `dispatch_tool` itself enforces the deny policy (`prometheus.py:4434-4436`) but not confirmation.
* Direct desktop calls to `core.dispatch` are user-initiated and target non-dangerous tools only (verified list:
  `arm_plan`, `read_task_state`, `update_task_state`, `rollback_skill`, `engineering_calc`, `schedule_task`,
  `cancel_scheduled`).

---

## 3. Engineering capability inventory and model validation register

Status comes from `docs/VALIDATION.md` and its tests. I checked that each named test file exists and that the suite
passes (§7). I did not re-derive each reference value.

| Model (registry name) | Category | Status (VALIDATION.md) | Tests | Audit class |
|---|---|---|---|---|
| truss_stiffness, frame | structures | analytically verified | `test_eng_structures_machine.py` | Verified (tests pass) |
| kt_elliptical_hole, fatigue_kf, marin, fatigue, finite_life, shaft, bolted_joint | machine | analytically verified (method formulas, tabulated values) | same | Verified (tests pass) |
| cantilever_optimisation, truss_sizing | design | numerically verified (non-domination, monotonicity) | same | Verified (tests pass) |
| standard_atmosphere_1976 | aerospace | analytically verified, 0–86 km geometric | `test_eng_aerospace.py` | Verified |
| isentropic, normal_shock, oblique_shock, expansion_fan, mach_sweep | aerospace | analytically verified (NACA 1135, textbook) | same | Verified (tests pass) |
| nozzle, nozzle_sweep | aerospace | analytically verified; **ideal rocket, not a measured engine** | same | Verified |
| trajectory, trajectory_convergence | aerospace | analytically + numerically verified (4th order without drag; with drag, layer crossings degrade the order, gap 7) | same | Verified |
| control | control | analytically + numerically verified | same | Verified (tests pass) |
| arm_trajectory | arm | analytically + numerically verified dynamics; **physical parameters provisional** | `test_eng_arm_dynamics.py` | Verified |
| uncertainty | method | analytically + numerically verified (GUM vs Monte Carlo) | `test_eng_lab.py` | Verified (tests pass) |
| Experiments and reports | method | simulation tested (bit-identical re-run) | same | Verified |
| Arm firmware protocol and safety | arm | CRC analytically verified; safety simulation tested; **hardware: awaiting** | `test_arm_bridge.py`, `test_eng_mechatronics.py` | Verified (simulation only) |
| Arm accuracy / sim-to-real benchmark | arm | **awaiting physical validation** (planner, sheet, analysis ready) | `eng/arm_benchmark.py` | Verified (software only) |
| Gesture control | arm | simulation tested on synthetic landmarks; **real tracker awaiting** | `test_eng_arm_dynamics.py::GestureLab` | Verified (synthetic only) |
| **engineering.py** native calculators (18: beam, bending stress, safety factor, torsion, Euler buckling, plane stress, thermal expansion, simple truss, ISA 0–20 km, lift, stall speed, Reynolds number, circular orbit, vis-viva, Hohmann, rocket equation, section properties, unit conversion) | mixed | **not in the validation register** | `test_engineering.py` (30 tests) | Verified (tested, unregistered) |

**Simplified or educational by design (stated in code):** ideal nozzle; point-mass 3-DOF trajectory; discrete control
sandbox; Euler–Bernoulli frames; the whole `eng` package ("an educational and experimental engineering tool, not certified
design software", `eng/__init__.py:19`).

---

## 4. Numerical reliability assessment

| ID | Finding | Class |
|---|---|---|
| N-1 | Input validation is consistent for numbers: finite, sign and range checks produce named errors (`eng/_util.py:8-24`). Strings and booleans are rejected (`isentropic(M='2')` → "'M' must be a number", measured). | Verified |
| N-2 | Unknown parameters are rejected with the model's usage text (`isentropic(units='imperial')` → "wrong or missing parameters …", measured). Nothing is silently ignored. | Verified |
| N-3 | **No unit contract.** Parameter units are implied by names (`altitude_m`, `thrust_vac_N`) or by docs (`pc`, `Tc`, `E`, `A`, `I` have no suffix). Nothing converts or checks dimensions at the registry boundary. | Verified |
| N-4 | **Definition ambiguity:** `engineering_calc isa_atmosphere(altitude_m)` treats altitude as geopotential (11 000 m → 216.65 K, tropopause), while `standard_atmosphere_1976(altitude_m)` treats it as geometric (11 000 m → 216.77 K). Both are correct under their own definitions, but the same name gives different answers. | Verified (measured) |
| N-5 | Valid operating ranges are enforced inside some models (ISA 0–20 km, 1976 0–86 km) but not declared in registry metadata, so a UI or an AI layer cannot show them before a run. | Verified |
| N-6 | Convergence is checked for the trajectory integrator (timestep refinement). Known gap: layer crossings with drag reduce the observed order (VALIDATION gap 7). | Verified (documented, tested) |
| N-7 | Non-finite results are turned into strings ("inf", "nan") in JSON (`registry._clean`). The caller does not get a warning that a non-finite value appeared. | Verified |

---

## 5. Hardware safety assessment (firmware and host; all simulation-only)

| ID | Point | Assessment | Class |
|---|---|---|---|
| H-1 | Boots disarmed; motion only after the deliberate `CLEAR_ESTOP` | Good | Verified (`.ino:47, 116-121`) |
| H-2 | Hardware e-stop is a normally-closed loop with a pull-up, so a broken wire reads as pressed; it latches and refuses re-arm while open; enabled by default (`USE_ESTOP_INPUT 1`) | Good (fail-safe wiring) | Verified (`.ino:34, 90-93, 173-176`) |
| H-3 | E-stop, disarmed and watchdog **stop motion but keep the servos powered and holding**; only the supply switch or contactor removes power (stated in code) | Acceptable if the bring-up procedure's power isolation is followed | Verified (`.ino:17-18`) |
| H-4 | **Link loss auto-resumes:** any valid frame (even a heartbeat) changes `STATE_LINK_LOST` to `STATE_OK` (`.ino:99-100`), so a later `SET_ANGLES` moves the arm without a re-arm. The old target is dropped, which limits the effect. | Design risk; proposed: require `CLEAR_ESTOP` after link loss | Verified |
| H-5 | At power-up each servo jumps to its rest angle at full speed (stated in code, `.ino:162`); position is open loop (no feedback) | Known hazard; procedure-dependent | Verified |
| H-6 | Firmware clamps every angle to its own limits and slew-limits to 90 °/s; it does not trust the host | Good | Verified (`.ino:33, 105-108, 184-190`) |
| H-7 | The bench HIL harness fails a firmware without a watchdog, one that boots armed and one that slews too fast | Good (the harness is itself tested) | Verified (`tests/test_eng_mechatronics.py`) |
| H-8 | Not measured on hardware: watchdog stop time, e-stop with powered servos, disconnect stopping distance, calibration, repeatability, hand tracking under real lighting | Awaiting physical validation | Verified (absent) |

---

## 6. Data provenance assessment

| ID | Finding | Class |
|---|---|---|
| P-1 | Every experiment stores the model name, inputs, `input_hash` (SHA-256 of model and inputs), `software` (eng model version, app version, git commit when run from a checkout), timestamps, assumptions and outputs (`eng/experiments.py:39-63, 96-102`). | Verified |
| P-2 | "Hardware tested" is refused unless the record is a hardware experiment with data attached; `set_status` goes through the same check (`experiments.py:82-84, 149-154`). | Verified |
| P-3 | `rerun` re-executes the stored model and reports the largest relative difference, the stored vs. current model version and whether the input hash still matches (`experiments.py:171-182`). | Verified |
| P-4 | **Units are not recorded** for model runs (`run` never passes `units`; records hold `"units": {}`). Units exist only in series axis labels. | Verified |
| P-5 | **One version for all models** (`MODEL_VERSION`). Any change to one model invalidates the version meaning of every record. | Verified |
| P-6 | Experiments have `parent` (revision chain) and `tags`, but no project, requirement or decision links. | Verified |
| P-7 | Memory facts carry `source`, `confidence`, `status` and history; untrusted sources are flagged (`memory_graph.py:1-25, 415-470`). There is no project scope. | Verified |
| P-8 | The Forge mission log keeps only the newest 200 missions (`forge_missions.py:96`), so older entries are dropped silently. | Verified |

---

## 7. Test coverage assessment

| Layer | Result | Class |
|---|---|---|
| Full suite (`python -m pytest tests`), Linux, offscreen Qt, throwaway data folders, PID namespace | **640 passed, 2 skipped**, 97 s (this audit) | Verified |
| Line coverage (coverage.py, main test process only) | **49 %** overall (24 392 statements). `eng/` 77–100 % per module (registry 94 %, experiments 87 %, arm_dynamics 96 %); `safety.py` 91 %; `memory_graph.py` 91 %; `state_io.py` 87 %; `prometheus.py` 40 %; `gui_orb.py` 65 % | Verified |
| Coverage caveat | Pages and the main window show 0 % because the window smoke tests run the app in a **subprocess** that coverage did not follow. The UI is exercised (`test_every_page_opens_and_approvals_still_gate_tools`, the self-test), so these numbers undercount the UI. | Verified |
| Windows | The same suite, the packaged app's self-test, install, upgrade and uninstall run only in `prometheus-desktop.yml` (manual dispatch or tag). Last full run: release run 47165206049 (2.7.0). | Verified (workflow file, CI) |
| Push CI | **None for Prometheus.** `atlas.yml` runs on `*.py` changes but executes only `tests.test_sibling_adapter`. | Verified |
| Test isolation | A full run with `PROMETHEUS_HOME` set still appended to the checkout's `prometheus.log` (lines at 16:36 during this run); some subprocess or test clears the variable. It is git-ignored, so the risk is low. | Partially verified (exact test not pinpointed) |
| Hardware | None | Verified (absent) |

---

## 8. Performance baseline

| Measure | Value | Class |
|---|---|---|
| Desktop self-test (`python -m app --self-test`: opens every page, checks the approval gate, one calculation), Linux offscreen | **4.0 s** wall clock, **173 MB** peak RSS | Verified (this audit) |
| Test suite | 97 s, 640 tests | Verified |
| Launch animation frame time | median 17.1 ms, 95th percentile 31.8 ms (Xvfb software rendering) | Unverified here (from `RELEASE_NOTES_2.7.0.md`) |
| Windows start-up, GPU behaviour, long-session memory, memory-graph size limits | Not measured | Verified (absent) |
| Scaling concern | The memory graph is one JSON file rewritten atomically on each change; cost grows with the graph size. Not measured. | Partially verified |

---

## 9. Other areas

| Area | Finding | Class |
|---|---|---|
| Providers | The router has Groq, OpenRouter, Cerebras and Ollama (OpenAI-compatible); OpenAI was removed by the owner. The approximate prices (`prometheus.py:2850-2855`) are undated and unsourced and are reported as `approx_cost_usd`. CLAUDE.md §7 requires prices to be sourced, dated and marked with their verification status. There are no budget controls and no Auto/Budget/Balanced/Quality modes, only a priority list with cooldowns (`prometheus.py:2839-2843`). | Verified |
| System prompt | It calls Prometheus "PROMETHEUS APEX SOVEREIGN v6.3, an omni-capable AI system … with full OS-level authority" (`prometheus.py:2624-2626`), which overstates what the gated tools allow and conflicts with the honesty rules. It is a prompt-quality and honesty risk, not a permission bypass. | Verified |
| Shell tool | `execute_shell` uses `shell=True` in the workspace with a 120 s cap (`prometheus.py:3617-3643`). Protection is the conscience tripwire plus confirmation (it is in `DANGEROUS_TOOLS`); there is no OS sandbox. | Verified |
| Credentials | Keys are kept in the OS credential store via `keyring` (`app/credentials.py`); `.env` still works and wins. | Verified |
| Voice | Local Piper voices via sherpa-onnx (downloads pinned by SHA-256) or Microsoft online (edge-tts, sends text out); local STT via whisper.cpp | Partially verified (code read; not run) |
| ORBIT recovery | After a restart, running or approval-waiting nodes are paused, never re-run (`app/services/orbit.py:502-508`) | Verified |
| Data migration | `app/migration.py` copies a source-checkout data folder into the per-user folder with SHA checks. JSON files carry their own schema markers (`prometheus.experiment/1`, `SESSION_SCHEMA_VERSION = 1`); there is no general migration framework. | Verified |

---

## 10. Technical debt register

| ID | Debt | Effort | Class |
|---|---|---|---|
| T-1 | `prometheus.py` is a 4 898-line module mixing terminal art, core, router, tools and REPL | L | Verified |
| T-2 | Two engineering catalogues with overlapping models and different conventions (N-4) | M | Verified; resolved in P3 |
| T-3 | `gui_orb.py` hosts `PrometheusWorker`, which the desktop app depends on; the HUD and the app share it through import | M | Verified |
| T-4 | One global `MODEL_VERSION`; no per-model metadata | S | Verified |
| T-5 | Undated, unsourced provider prices — **resolved in P0: removed** | S | Verified |
| T-6 | No push CI; the upgrade gate uses the same code labelled 0.0.9 — **resolved in P0** (Linux push/PR CI; previous-release upgrade gate) | S–M | Verified |
| T-7 | `CURRENT_STATE.md` says "Windows CI builds, installs and runs the tests on every push", but the workflow runs only on dispatch or tags (CLAUDE.md already notes this) | S | Verified — **resolved in P0** |

---

## 11. Proposed Engineering Lifecycle Studio architecture

Build on `eng/` and keep the AI layer outside it.

1. **Model metadata in the registry.** Each `MODELS` entry gains a declaration with:
   * per-parameter unit, range and description;
   * output units;
   * assumptions and limitations;
   * a per-model version;
   * a validation status with an evidence pointer (test id or document section).
   `run()` checks units and ranges at the boundary and returns them with the result. `docs/VALIDATION.md` is generated from
   these declarations, so the two cannot drift.
2. **Units.** Keep the internal calculations in SI. At the boundary, accept explicit `{value, unit}` and convert through
   one table (extend `engineering.convert_units`). Bare numbers stay accepted as SI for backwards compatibility, with a
   warning. Rename or qualify ambiguous inputs (`altitude_geometric_m` / `altitude_geopotential_m`).
3. **Engineering project store** (`<data>/engineering/projects/<id>.json`, atomic writes, schema
   `prometheus.eng_project/1`): brief, requirements (with acceptance criteria), constraints, assumptions, decisions and
   revisions. Each holds links to experiment ids, which stay the authoritative result records. Experiments gain an
   optional `project` and `revision`.
4. **Calculation provenance:** experiment records add units, per-model version, warnings and non-finite-value flags.
   `rerun` compares per-model versions.
5. **Revision comparison:** a revision is a named parameter set plus links to its runs. A comparison is computed from the
   stored runs (no new model code).
6. **Optimisation** reuses `optimize.py` (sweeps, Pareto front) and records solver settings, constraints and infeasible
   candidates in the experiment.
7. **Sim-to-real:** `arm_benchmark.py` and `calibration.py` already define the measurement sheets. They are linked to
   arm-project revisions. No physical claim is made without hardware experiment records (P-2 already enforces this).
8. **AI layer:**
   * the assistant may propose parameters and explain results;
   * every number shown as a result comes from `registry.run`;
   * AI text is labelled as interpretation in the UI and in reports.

---

## 12. Prioritised implementation plan (proposed)

| Order | Work | Roadmap link | Why |
|---|---|---|---|
| 0 | Push CI job (Linux pytest, offscreen) and correct `CURRENT_STATE.md` | 6 (gates) | Regressions are caught today only at release |
| 1 | Upgrade gate from the previous published installer with real data (memory graph, sessions, an experiment) | 6, 5.2 | Required by the roadmap's release gates |
| 2 | Registry metadata (units, ranges, per-model version, validation status) and generated `VALIDATION.md` | A2, A4 | Foundation for every later phase |
| 3 | Units at the boundary, units in experiment records, resolve the atmosphere ambiguity | A3, A4 | Correctness |
| 4 | Engineering project store with experiment links and revisions | A1, B | The Lifecycle Studio's core |
| 5 | Register or retire the `engineering.py` calculators (one catalogue) | A2 | Removes duplicate, unvalidated paths |
| 6 | Firmware: require re-arm after link loss (H-4); document it in `ARM_BRINGUP.md`; extend the HIL harness | D3 | Safety before new hardware features |
| 7 | Provider prices: source and date them, or remove them; consider routing modes and budgets | (CLAUDE.md §7) | Honest cost |
| 8 | Replace the "APEX SOVEREIGN" system-prompt claims with an accurate description | (honesty) | Model behaviour |
| 9 | Physical validation programme (`VALIDATION.md` gaps 1–6), owner-run | D4 | Only the owner can do it |

No version bump or publication is part of this plan.

**Decision gate (from the roadmap):** no large-scale implementation until this report and the ATLAS report are reviewed
by the owner.
