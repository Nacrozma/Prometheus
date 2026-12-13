# ATLAS next-generation baseline audit (ATLAS 1.1.0)

**Date:** 2026-12-13 · **Scope:** the owner's "ATLAS & Prometheus Next-Generation Transformational Roadmap",
step 1 ("Run the ATLAS 1.1.0 baseline audit"). This is an audit only: no application code, data or release
artifacts were changed.
**Code audited:** tag `atlas-v1.1.0` (`776dfee`). The branch head (`04cc65b`) differs from it in documentation only
(`git diff 776dfee..HEAD -- atlas` touches `README.md` and two docs).
**Companion report:** Prometheus has its own audit in `../../docs/NEXT_GENERATION_AUDIT.md`. The two products share no code;
nothing here applies to Prometheus.

**Evidence classes used below:**

| Class | Meaning |
|---|---|
| **Verified** | I read the code, or ran it, in this audit |
| **Partially verified** | Code read, but the behaviour was not exercised end to end here |
| **Unverified** | Only documentation or an earlier report says so |
| **Proposed** | A recommendation, not a fact about the code |

**Status update (2026-12-13):** the owner's ATLAS transformation programme assigned A0 and A1 first. A0 is done: the stale
items in section 11 were corrected (README status table, `KNOWN_ISSUES.md`, `CURRENT_STATE.md`, the routing description
in `docs/PROVIDERS.md`; the code comment in `providers.rs` is corrected with A1's routing change), the bundle size was
re-measured (1,370 kB main script) and the 8 ORBIT lint warnings (D-2, T-3) were fixed without changing behaviour. The
intermittent specialists e2e test (L-3) stays recorded as unresolved. **A1 is done (unreleased):** R-1 is fixed (step-ups
detected, warned in the conversation, optional block); B-1 and B-2 are fixed (a running step becomes `uncertain`, its task
`recoverable`; read-only check, recorded evidence and decision; no automatic replay). The rest of this report is the
original baseline.
---

## 1. Summary

ATLAS 1.1.0 is a mature, well-guarded base: a trusted Rust core (25.7 k lines) behind a Tauri 2 shell, a React/TypeScript
interface (18.8 k lines), SQLite at schema 11 with append-only migrations, and a permission model enforced in the core.
Most of what the roadmap's Phase A–C asks for already exists in some form: project workspaces, a memory lifecycle,
tiered routing with budgets, exact-action approvals, specialists, ORBIT and restart recovery. The next generation should
**extend these subsystems, not replace them**.

The gaps that matter most, all verified in code:

1. **Restart recovery loses "uncertain outcome".** A step that was running when Atlas closed is recorded as `cancelled`,
   whether or not its effect happened (`core/src/tasks.rs:265-283`). The `recoverable` task status is defined but
   nothing ever sets it. This is the core of roadmap B4.
2. **Routing can step up to a more expensive tier without a warning.** If the chosen tier is unusable, Standard falls
   to Heavy before Fast, and Fast (including Budget mode) climbs to Standard and then Heavy. The result has
   `fell_back: false`, so no warning notice is raised; the reason is only in a tooltip (`core/src/providers.rs:300-333`,
   `core/src/engine.rs:434`). The doc comment says it "steps down". This conflicts with CLAUDE.md §7: never silently move
   the user to a more expensive model.
3. **Memory has no confidence and no "inferred vs. stated" distinction.** The `source` is `user` or `assistant` only
   (`core/src/storage/migrations.rs:69-79`). Retrieval is keyword FTS5/bm25 only, with no semantic search.
4. **Project records are flat.** `project_items` have no dependencies, no "verified" state and no link to evidence
   (`migrations.rs:596-609`). The next step is rule-based. Missions (`tasks`, `specialist_missions`, `orbit_sessions`) are
   not connected to project items.
5. **Specialists run strictly in sequence.** An end-to-end specialists test is still intermittently slow on Ubuntu
   (recorded, not fixed).
6. **Status documents are stale in places** (section 11): the README status table and `KNOWN_ISSUES.md` contradict
   the code.

**Recommendation (proposed):** start with Phase A plus the B4 recovery fix. These are the smallest changes that
remove real risk: they make outcomes honest across restarts, make routing honest about cost, and add memory provenance
and confidence. Each fits as an additive migration (v12) on the existing tables.

---

## 2. Architecture map (verified)

```
atlas/
  src-tauri/   Tauri 2 shell: window, tray, global shortcut, dialogs, the IPC command list (no business logic)
  core/        atlas-core (Rust library) — the trusted core; every rule is enforced here
    app.rs          composition root: opens storage, recovery on start (tasks, scheduler), IPC-facing API (1 796 lines)
    engine.rs       a conversation turn: route → budget check → stream → tool calls → approvals → persist
    context.rs      system prompt, per-turn <atlas_context> block, history budget (≈3 chars/token)
    ai/             provider adapters: anthropic.rs, openai.rs (OpenAI-compatible, incl. Ollama)
    providers.rs    provider configs, routing modes and tiers (Fast/Standard/Heavy), availability
    pricing.rs      price table with verification status; shut-down model list
    usage.rs        usage records, per-request/daily/monthly/mission budgets, request limits
    tools/          registry, dispatch (validation, time limits, output validation), 43 built-in tools
    policy.rs       permission decisions per tool class (Allow / Ask / Deny)
    approvals.rs    approval records bound to step + tool + action hash; decide once, consume once
    tasks.rs        task/step state machine, restart recovery
    memory.rs       memories (FTS5), lifecycle (active/needs_review/outdated/superseded), history, duplicates
    projects.rs     project workspaces: brief + typed items + events (schema v11)
    specialists.rs  8 fixed specialists, sequential missions with per-specialist timeouts
    orbit.rs        ORBIT sessions: versioned plans, dependency graph (no loops), workflow node transitions
    forge/          Forge projects, changes, runs (runner.rs: no shell, model_policy, killpg)
    scheduler.rs    exactly-once jobs, restart recovery, missed-job grouping (notifications only)
    vault/          Knowledge Vault: TXT/MD/PDF/DOCX import, chunks, citations (FTS)
    voice/          local STT/TTS, pinned downloads with hashes
    sibling/        client-only link to Prometheus's adapter on 127.0.0.1 (pairing code, OS-stored secret)
    credentials.rs  OS credential store only; no plaintext fallback
    audit.rs, trust.rs, redact.rs   audit trail, Trust Center, secret redaction
    storage/        SQLite, migrations v1–v11, pre-migration backup, restore with validation
  src/         React 19 + TypeScript (Vite 8, Tailwind v4, zustand, zod schemas for every IPC payload)
    features/  21 feature folders (companion, projects, orbit, forge, specialists, tasks, memory, vault, trust, …)
  tests/       unit (Vitest, 22 files), e2e (Selenium/WebDriver against the real app: `app.e2e.mjs`, `restart.e2e.mjs`)
```

**Dependency boundaries (verified):** the UI talks to the core only through Tauri commands, and the payloads are
checked by zod (`src/lib/schemas.ts`, 1 228 lines). The ORBIT core comment states that the UI sends operations, never
whole sessions, so it cannot mark a step done by itself (`core/src/orbit.rs:1-7`). Credentials never cross to the UI
(`core/src/credentials.rs:1-5`).

**Size (verified):** Rust core 25 680 lines (largest: `app.rs` 1 796, `orbit.rs` 1 192, `specialists.rs` 1 056).
Frontend 18 768 lines (largest: `features/orbit/Orbit.tsx` 1 370).

---

## 3. Capability inventory and verified status

| # | Area | What exists | Status | Evidence |
|---|---|---|---|---|
| 1 | Repository, branch, releases | Branch `claude/prometheus-ai-evaluation-pxqzfr`; releases up to `atlas-v1.1.0` (2026-12-05, setup SHA-256 `90fde5f6d8fd…bdfb8816`) | Verified | `git ls-remote`, release API |
| 2 | Architecture | Trusted Rust core, thin Tauri shell, typed IPC | Verified | §2 |
| 3 | Database | SQLite, 11 append-only migrations, each in its own transaction with `user_version` | Verified | `storage/migrations.rs:631-647` |
| 4 | Memory | kinds preference/fact/note; source user/assistant; lifecycle; history; duplicate check; project scope; FTS5 | Verified | `migrations.rs:69-92, 479-506`; `memory.rs:141-206, 419-462` |
| 5 | Context assembly | Stable system prompt, per-turn context block, pinned memories (≤20), bounded history by character budget | Verified | `context.rs:43-215` |
| 6 | Project workspaces | Brief + goals/requirements/milestones/decisions/notes/blockers/references, events, source user/atlas | Verified | `migrations.rs:591-620`; `projects.rs` |
| 7 | Missions and recovery | Task state machine with enforced transitions; restart marks tasks interrupted and steps cancelled, expires approvals; nothing replayed | Verified (gap: §4.2) | `tasks.rs:60-80, 263-283` |
| 8 | Specialists (Forge roles + 8 specialists) | Fixed registry, least-privilege tools, structured result contract, per-specialist timeout, sequential | Verified | `specialists.rs:62-240, 288, 736-885` |
| 9 | Tools and approvals | 43 built-in tools; policy per permission class; approvals bound to step + tool + hash, consumed once; expiry | Verified | `approvals.rs:1-140`; `policy.rs` |
| 10 | Routing and budgets | Manual/Auto/Budget/Balanced/Quality, tiers, offline mode, shut-down models blocked; per-request/daily/monthly/mission budgets, request limit, unverified-price warning | Verified (gap: §4.3) | `providers.rs:263-337`; `usage.rs:166-238` |
| 11 | Voice | Local STT/TTS behind traits; downloads pinned by URL and hash | Partially verified (code read; not run here) | `voice/mod.rs:1-8`; `docs/ATLAS_VOICE_ARCHITECTURE.md` |
| 12 | ORBIT and navigation | Versioned plans, dependency graph without loops, workflow states, restart pauses running nodes; ten navigation sections | Verified (core), Partially verified (UI) | `orbit.rs:1-7`; e2e suite |
| 13 | Scheduler | Exactly-once claim, restart recovery, missed-job grouping, time zones; notifications only, never tools | Verified | `scheduler.rs:1-14` |
| 14 | Security and credentials | OS credential store only; redaction; Forge runner without shell; scrubbed env | Verified | `credentials.rs`, `forge/runner.rs:1-8, 96-122` |
| 15 | Tests and CI | See §6 | Verified | runs listed in §6 |
| 16 | Packaging | NSIS + MSI; release workflow runs checks, build, no-test-hooks check, install/upgrade-from-previous/uninstall gates, then publishes | Verified | `.github/workflows/atlas-release.yml`, `tests/release/install-gates.ps1`, run 47555202019 |
| 17 | Documentation | Extensive (`docs/`, ADRs, 1.0 set); several stale items | Verified (see §11) | §11 |

---

## 4. Findings by roadmap phase

### 4.1 Phase A — Intelligence foundations

| ID | Finding | Class |
|---|---|---|
| A-1 | Project items have kind, status, due date and source (`user`/`atlas`). There are no dependencies between items, no "verified" state, no evidence link and no health or risk measure. The suggested next step is rule-based (`KNOWN_ISSUES.md`: "by design"). | Verified |
| A-2 | Missions are not tied to project items. `tasks`, `specialist_missions` and `orbit_sessions` exist separately; only `orbit_sessions.project_id` links to a project (`migrations.rs:617`). | Verified |
| A-3 | Memory provenance is partial: `source` (user/assistant), `conversation_id`, `confirmed_at` and a full `memory_history`. It lacks a confidence value, the user-stated vs. Atlas-inferred distinction the roadmap asks for (assistant-saved could be either), and a freshness signal beyond `review_after`. | Verified |
| A-4 | Retrieval is keyword-only (FTS5 bm25, `memory.rs:419-451`), so related wording without shared words is missed. Duplicate detection also uses FTS (`memory.rs:141-154`). | Verified |
| A-5 | Project isolation is correct for memory: search and pinned queries use `project_id IS NULL OR project_id = ?` (`memory.rs:430, 460`), so global memories plus the active project's only. No test was found that proves another project's memory never reaches the context block of a turn. | Verified (code); isolation test not found |
| A-6 | Context budget is character-based (≈3 chars/token, `context.rs:176-215`). Pinned memories are capped at 20. There is no measured token or latency budget for the whole request. | Verified |
| A-7 | Routing explanations exist (`route_reason`, shown in a tooltip in `src/features/companion/LiveTurn.tsx:47`). | Verified |

### 4.2 Phase B — Mission engine

| ID | Finding | Class |
|---|---|---|
| B-1 | **Uncertain outcomes are not represented.** `recover_after_restart` sets every pending, awaiting-approval *or running* step to `cancelled` with "interrupted by application restart" (`tasks.rs:265-273`). A running write may have finished before the crash, but the record says it was cancelled. | Verified |
| B-2 | **`recoverable` is a dead state.** `TaskStatus::Recoverable` and its transitions exist (`tasks.rs:22, 75-76`), but no code sets it. `dismiss_task` accepts it (`app.rs:901`), and nothing resumes from a checkpoint. | Verified |
| B-3 | Replay safety is good: only read-only, offline steps can be retried; anything that writes or sends must go through Atlas and approval again (`app.rs:908-920`). Interrupted tasks are never resumed automatically (`app.rs:897`). | Verified |
| B-4 | Approvals are strong: bound to step, tool and action hash; decided once and consumed once; consumption fails if tool or arguments differ (`approvals.rs:1-7, 104-126`). Approval facts come from the tool's declared permission class, not from model text (`approvals.rs:26-28, 49`). | Verified |
| B-5 | Verification state exists (`Verifying` in the task machine), but there is no general result-verification contract per tool (for example, a file write re-read and compared). | Partially verified |
| B-6 | There is no dependency-aware scheduling or parallelism in tasks; ORBIT plans have a dependency graph, but the task engine runs one tool call after another. | Verified |

### 4.3 Model routing and cost (roadmap A4)

| ID | Finding | Class |
|---|---|---|
| R-1 | **Silent step-up to a more expensive tier** (see §1). The order is `Standard → Heavy → Fast` and `Fast → Standard → Heavy` (`providers.rs:300-304`). A tier other than the selected one returns `fell_back: false` (`providers.rs:333`), so `engine.rs:434` raises no warning. The doc comment (`providers.rs:283-286`) says "steps down". The test `shut_down_models_are_never_routed_to` exercises Budget mode landing on the Standard tier. Budget limits still apply, so spending stays capped where the owner set caps. | Verified |
| R-2 | Prices carry a verification status, and unverified seed prices produce a warning when budgets are set (`usage.rs:231-237`). | Verified |

### 4.4 Phase C — Specialists

| ID | Finding | Class |
|---|---|---|
| C-1 | There are 8 fixed specialists with least-privilege tool sets and timeouts of 90–300 s (`specialists.rs:62-228`). Results must match a structured contract, and malformed output is rejected (`specialists.rs:288`, test `results_are_validated_and_malformed_output_rejected`). | Verified |
| C-2 | Missions run specialists strictly one after another (`run_mission`, `specialists.rs:570`; "specialist teams sequential" in `CURRENT_STATE.md`). | Verified |
| C-3 | **Intermittent e2e failure.** On Ubuntu, "Planner finished its part." did not appear within 10 s once (atlas.yml run on `e54b40d`, attempt 1). It passed on re-run and in every other recent run. The root cause has not been found. | Verified (recorded); root cause unknown |
| C-4 | There is no conflict detection between specialists' conclusions and no per-specialist reliability metrics. | Verified (absent) |

### 4.5 Phase D — ORBIT

| ID | Finding | Class |
|---|---|---|
| D-1 | The ORBIT core enforces the rules: plans proposed by Atlas are drafts until the owner approves a version, the dependency graph cannot form a loop, and nodes change state only through defined transitions. After a restart, running nodes are paused, never repeated (`orbit.rs:1-7`). | Verified |
| D-2 | `src/features/orbit/Orbit.tsx` (1 370 lines) has 7 of the 8 `react-hooks/exhaustive-deps` lint warnings. These are possible stale-closure bugs in voice and session effects. Not proven to cause a defect. | Verified (warnings); impact unverified |
| D-3 | No ORBIT panel shows mission checkpoints, approval queues across missions or specialist evidence. | Partially verified (UI read via e2e and screenshots, not exhaustively) |

---

## 5. Security and reliability risk registers

### 5.1 Security

| ID | Risk | Severity | Class |
|---|---|---|---|
| S-1 | Forge runs project programs without a shell and refuses shells, inline code, deletion, network clients and publishing (`runner.rs:96-122`). A model-written script run with `python file.py` can still do anything the user can, and there is no OS sandbox (no filesystem or network boundary). The per-call approval is the boundary. | Medium | Verified |
| S-2 | Keys are kept in the OS credential store only, with no plaintext fallback, and are read immediately before a request (`credentials.rs:1-5`). | (strength) | Verified |
| S-3 | Prompt-injection rules are in the system prompt, and tool, vault and specialist outputs are labelled as data (`context.rs:55-70, 21-38`). These are model instructions; enforcement comes from the approval model, not from the prompt. | (as designed) | Verified |
| S-4 | The sibling link is client-only to `127.0.0.1`/`localhost`, with a pairing code and an OS-stored shared secret (`sibling/mod.rs:1-6`). | (strength) | Verified |
| S-5 | Installers are unsigned (SmartScreen warning). | Low | Verified |

### 5.2 Reliability

| ID | Risk | Severity | Class |
|---|---|---|---|
| L-1 | Uncertain outcomes are recorded as cancelled (B-1). | High (for missions that write) | Verified |
| L-2 | Silent cost step-up (R-1). | Medium | Verified |
| L-3 | Intermittent specialists e2e test (C-3). | Medium | Verified (recorded) |
| L-4 | One 1.37 MB main script (§7) means all features load at start. | Low | Verified |
| L-5 | Fixed: Forge `kill_tree` could kill every user process on Ubuntu (procps-ng 4.0.4); now `killpg` (`runner.rs:270`). Kept here as a regression to guard. | — | Verified |

---

## 6. Test coverage assessment

| Layer | Result | When and where | Class |
|---|---|---|---|
| Typecheck (`tsc -b`) | Clean (17 s) | This audit, Linux | Verified |
| Lint (ESLint) | 0 errors, 8 warnings (`react-hooks/exhaustive-deps`, in `src/features/orbit/Orbit.tsx`) | This audit | Verified |
| Frontend unit (Vitest) | 22 files, 127 tests passed (16 s) | This audit | Verified |
| Rust (`cargo test --workspace`) | All binaries passed, 0 failed | Windows release run 47555202019 (2026-12-05). Locally on 2026-12-03: atlas-core 257 passed, 7 ignored by design (live keys, real Prometheus, real voice engines). Not re-run in this audit. | Verified (CI log) |
| Desktop e2e (real app, WebDriver) | 27 tests (`app.e2e.mjs`, `restart.e2e.mjs`; count from the 1.1.0 release notes); green on Windows and Ubuntu at `e54b40d` (Ubuntu needed one re-run) | atlas.yml run 47158358989 | Verified (CI) |
| Install gates | Fresh install, uninstall keeps data, upgrade from 1.0.0 with seeded records, final uninstall | Run 47555202019 | Verified |
| Live providers | Never run with real keys; adapters tested against mock servers replaying each API's wire format | README status | Unverified (by design) |
| Line coverage | Not measured: no coverage tool is configured for Rust or Vitest | — | Verified (absent) |

**Gaps (proposed tests):** a restart while a write step is running (expects an uncertain outcome); routing step-up
raises a visible notice; another project's memory never appears in a turn's context; specialists with a timeout plus
cancellation in the middle of a step; a deterministic replacement for the timing-sensitive specialists e2e assertion.

---

## 7. Performance baseline

| Measure | Value | Class |
|---|---|---|
| Production frontend build (Vite) | Main script 1 369 991 B (403 631 B gzipped); Atlas Map chunk 199 206 B (63 871 B gzipped); CSS 74 833 B; build 3 s | Verified (this audit) |
| Neural Genesis animation | Median frame 16.7 ms, 95th percentile 16.8 ms, headless Chromium, software rendering | Unverified here (from `docs/ATLAS_FIRST_LAUNCH_EXPERIENCE.md`) |
| App start-up time, memory, CPU, database query times, large-project behaviour | Not measured | Verified (absent) |
| Voice latency | Not measured ("slight delay" reported by the owner) | Unverified |

`KNOWN_ISSUES.md` still says "one 1.1 MB script"; it is now 1.37 MB.

---

## 8. Data migration assessment

| Point | Status | Class |
|---|---|---|
| Migrations are append-only, never edited after release, and each is applied in its own transaction with `user_version` bumped inside it, so a failure leaves the last fully applied version | Good | Verified (`migrations.rs:1, 631-647`) |
| A newer database is refused (no downgrade corruption) | Good | Verified (`storage/mod.rs:38-41`) |
| Backup before migrating (`VACUUM INTO …pre-vN.bak`) only when the schema changes | Good; matches the install gate since `776dfee` | Verified (`storage/mod.rs:43-45`) |
| Restore validates integrity and schema, and uses the SQLite backup API | Good | Verified (`storage/mod.rs:88-120`) |
| The upgrade gate seeds projects, memories, todos and conversations; it does not seed ORBIT sessions, vault documents, specialist missions or Forge records | Gap | Verified (`install-gates.ps1:116-126`) |
| Next-generation needs (proposed): v12 adds memory `confidence` and `origin` (stated/inferred/imported), project-item dependencies and evidence links, a step outcome `uncertain`, and mission ↔ project links, all additive with defaults | — | Proposed |

---

## 9. Technical debt register

| ID | Debt | Effort | Class |
|---|---|---|---|
| T-1 | `app.rs` is 1 796 lines and `Orbit.tsx` 1 370; both mix several concerns | M | Verified |
| T-2 | Dead `recoverable` task state (B-2) | S | Verified |
| T-3 | 8 hook-dependency lint warnings in ORBIT | S | Verified |
| T-4 | One frontend bundle (no route-level code splitting except Atlas Map) | M | Verified |
| T-5 | No coverage measurement (Rust or Vitest) | S | Verified |
| T-6 | Stale status documents (§11) | S | Verified |

---

## 10. Recommended next-generation architecture (proposed)

Keep the trusted-core design. Add rather than replace:

1. **Outcome ledger in `tasks.rs`.** Add step outcomes `planned → attempted → completed → verified | failed | uncertain`.
   After a restart, a step that was running becomes `uncertain`, not `cancelled`. Recovery offers a reconcile step: a
   read-only check (for example, does the file exist with the expected hash?) before anything is retried. The existing
   `Recoverable` state becomes the task-level "needs reconciliation".
2. **Per-tool verification contract.** Each tool descriptor declares an optional read-only verifier. `Verifying` runs it
   and records the evidence on the step.
3. **Project intelligence layer.** Add `project_items.depends_on`, an `evidence` link (to a task step, memory, vault
   passage or Forge run), and a `verified` state. Missions gain `project_id` and `item_id`. Health is computed from
   records (overdue milestones, open blockers, stale decisions), never generated text.
4. **Memory provenance v2.** Add `origin` (user_stated / atlas_inferred / imported), `confidence` (inferred only) and
   `last_verified_at`. Retrieval stays FTS first; semantic search is an optional local index behind a setting.
5. **Routing honesty.** Any tier other than the one selected that costs more is `fell_back: true` with a warning
   notice; optionally a setting "never step up". Fix the doc comment.
6. **Specialists.** Keep them sequential by default. Allow parallel execution only for read-only specialists with
   disjoint tools. Add conflict detection on structured results, and per-specialist success and timeout counters.
7. **ORBIT** reads all of the above (approvals queue, checkpoints, uncertain steps, evidence) without new state of its own.

---

## 11. Documentation accuracy (stale items found)

| Document | Says | Code says | Class |
|---|---|---|---|
| `README.md` status table | "PDF / Word / Excel reading: Not supported" | The vault extracts TXT, Markdown, PDF and DOCX (`core/src/vault/extract.rs:1`); Excel is not supported | Verified |
| `README.md` status table | "Voice: Speech-to-text not implemented" | Local STT exists (`core/src/voice/stt.rs`, 0.4.x) | Verified |
| `README.md` status table | "Git … Planned" | Forge has Git support (`core/src/forge/git.rs`) | Verified |
| `docs/project/KNOWN_ISSUES.md` | Ubuntu `cargo test` hang, "suspected: credential store" | Cause found and fixed in 1.1.0: procps `kill(-1)` (`runner.rs:270`) | Verified |
| `docs/project/CURRENT_STATE.md` "Open items" | Ubuntu CI hang open | Fixed (atlas.yml green since `5df6fad`) | Verified |
| `core/src/providers.rs:283-286` | Tiers "step down" | They can step up (R-1) | Verified |

---

## 12. Prioritised implementation plan (proposed)

| Order | Work | Roadmap link | Why first |
|---|---|---|---|
| 0 | Fix the stale status documents (§11) | — | Zero risk; the documents mislead users today |
| 1 | Routing honesty (R-1): warning notice and optional "never step up" | A4 | Small; removes a cost surprise |
| 2 | Outcome ledger and restart reconciliation (B-1, B-2) | B4, B5 | Highest data-integrity risk |
| 3 | Memory provenance v2 (A-3) plus a project-isolation test (A-5) | A2, A3 | Foundation for everything that reasons over memory |
| 4 | Project intelligence layer (A-1, A-2) | A1 | Turns 1.0 workspaces into the "project partner" |
| 5 | Per-tool verification contract (B-5) | B5 | Evidence-based success |
| 6 | Specialists: root cause of C-3, then conflict detection, then parallel read-only execution | C | Reliability before capability |
| 7 | ORBIT views over the new records | D | Experience follows real state |
| 8 | Measure start-up, memory and query time; code-split the bundle | 5.4 | Baseline before optimisation |

Every step adds tests and keeps schema changes additive. No version bump or publication is part of this plan.

**Decision gate (from the roadmap):** no large-scale implementation until this report and the Prometheus report are
reviewed by the owner.
