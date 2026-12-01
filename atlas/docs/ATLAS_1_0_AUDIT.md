# ATLAS 1.0 audit: the 0.7.0 baseline

**Date:** 2026-12-01 · **Baseline:** ATLAS 0.7.0 (tag `atlas-v0.7.0`, published 2026-11-21) · **Audited commit:**
`aac6887` on `claude/prometheus-ai-evaluation-pxqzfr` (the repository's default branch; there is no `main`) ·
**Working tree:** clean at the start.

This audit compares the real 0.7.0 code with the ATLAS 1.0 specification. It records what already works (and must
be preserved), what is partial and what is missing. Every claim below was checked against the source, not taken
from older documents. `docs/project/CURRENT_STATE.md` was found to be out of date (it still described 0.5.0 as
unreleased) and is corrected as part of 1.0.

## 1. Baseline test results (before any 1.0 change)

Run on Linux in this container. The Rust suite ran on a clean worktree of `aac6887`, so no 1.0 edit could affect it.

| Check | Result |
|---|---|
| `pnpm typecheck` (tsc -b) | pass |
| `pnpm lint` | pass: 0 errors, 8 warnings (all `react-hooks/exhaustive-deps`, pre-existing) |
| `npx vitest run` | 21 files, **115 passed**, 0 failed |
| `cargo test --workspace` | **243 passed, 0 failed, 6 ignored** (139 core unit tests + 13 integration files + shell tests) |

The 6 ignored tests need things this environment does not have: live provider keys (`live_providers.rs`), a running
Prometheus (`real_prometheus_runtime.rs`) and the real voice engines and models (`voice_real_engines.rs`). They are
ignored by design, not failing.

**Pre-existing problems (not caused by 1.0 work):**
* The push workflow `atlas.yml` on Ubuntu: `cargo test --workspace` hangs until the one-hour job limit (seen since
  0.7.0; the same suite passes locally in about a minute, and on the Windows release runner). Suspected cause: a test
  touching the OS credential store (Secret Service) on a headless runner. Tracked in §6.
* `docs/project/CURRENT_STATE.md` stale (see above).

## 2. Architecture as found

* **Core** (`core/`, crate `atlas-core`, 21.8 k lines of Rust): every rule lives here: engine (turn loop, routing,
  budgets, tools, approvals), storage (SQLite, schema v10, migrations in one transaction each, `VACUUM INTO` backup
  before any upgrade), memory, todos, scheduler, briefing, focus, recap, Vault, specialists, siblings, Forge, ORBIT,
  voice, trust and audit, credentials (OS keyring; never in SQLite or settings).
* **Shell** (`src-tauri/`): thin Tauri 2 commands over the core, tray, global shortcut, single instance, presence.
  Test-only hooks are compiled only with the `e2e` feature; `tests/release/no-test-hooks.sh` checks the shipped binary.
* **Frontend** (`src/`): React 19 + TypeScript + Vite + Tailwind; every backend response is validated with zod
  (`src/lib/schemas.ts`); 16 rail entries.
* **Release:** `.github/workflows/atlas-release.yml` (Windows): typecheck, unit tests, `cargo test`, `tauri build`,
  the test-hook check, setup EXE + MSI + `SHA256SUMS.txt`, GitHub Release. **It does not install, upgrade or uninstall
  the built installer.** That is a release-gate gap for 1.0 (§5).

## 3. Feature matrix against the 1.0 specification

Legend: **Works** = implemented and tested in 0.7.0 · **Partial** = present but missing parts of the spec ·
**Missing** = not present.

| Spec area | 0.7.0 status | Evidence / gap |
|---|---|---|
| 3.1 Context engine | **Works (mostly)** | `engine.rs`: relevant + pinned memories bounded by count and characters, no text twice; Vault passages with local-only enforcement; history fitted to the model's context window; memory/Vault sources reported to the UI and audited (ids, never text). **Gap:** project records do not exist, so the active project contributes only its instructions. |
| 3.2 Long-term memory | **Works** | Kinds, stable ids, provenance, confirm / outdated / supersede, review dates, similarity and conflict detection, history, delete, credentials refused. |
| 3.3 Reasoning | **Works (by design)** | Reasoning summaries only where the model supports them; no hidden chain of thought. |
| 3.4 Research | **Partial** | Web search (Tavily, user key) with sources; Research specialist. No dedicated research report type; sources are not compared across searches. |
| 3.5 Self-verification | **Works** | Tasks record each step's real outcome; `verification` counts succeeded/failed steps; Forge runs report real exit codes. |
| 4 Missions | **Works (two forms)** | ORBIT workflows: 10 node states, validated transitions, approvals per step, recovery pauses interrupted steps and never re-runs them. Sibling missions with their own state machine. Specialist missions. |
| 5 Forge | **Works** | Architect / Builder / Debugger / Reconstructor with scoped permissions, change log with diffs and revert, git status/diff/log/commit, test runs. **Gap:** Forge projects (folders) are not connected to Atlas projects. |
| 6 Projects as workspaces | **Missing (largest gap)** | A project is name + description + instructions only. No brief, goals, requirements, milestones, decisions, notes, blockers, references, activity, progress or next step; no project page beyond a card; ORBIT sessions cannot belong to a project. |
| 7 ORBIT | **Works** | Core with torus, shell, rings, particles; environments; 12 panels from real records; stage track from real progress; entry sequence; visual settings; reduced motion. **Gap:** no project link, so no milestone / decision / task panels from a project. |
| 8 Voice | **Works** | Local whisper.cpp + sherpa-onnx, push-to-talk and continuous mode, barge-in, ring driven by real audio level, device choice. Real-hardware report: works with a slight delay (owner, 2026-11-12). |
| 9 Autonomy / approvals | **Works** | Permission classes; Destructive always denied; an approval is bound to one step, one tool id and one action hash and is consumed once; pending approvals expire at start-up; per-mission autonomy. **Gap:** the approval preview has no explicit "reversible" field. |
| 10 Tasks / scheduler | **Works** | Subtasks, priorities, due dates, recurrence, reminders, quick add, project link, history, overdue; scheduler survives restarts with a UNIQUE job key and notification de-duplication. |
| 11 Providers / routing | **Works** | Anthropic, OpenAI, OpenRouter, Mistral, Cerebras, OpenAI-compatible, Ollama; Auto/Budget/Balanced/Quality/Manual over Fast/Standard/Heavy tiers; fallback named in the reply; budgets per request/day/month/mission. Live calls never run (no keys here). |
| 12 Files / knowledge | **Works** | Vault (PDF/DOCX/text extraction, chunks, keyword search, citations), file grants, workspace containment. No OCR, no semantic search. |
| 13 Command Centre | **Partial** | Home (briefing, missions, status). The rail has 16 flat entries. |
| 14 Activity / trust | **Works** | Audit with categories and actors, Trust Center, Mission Control. |
| 15 Security | **Works** | Keyring credentials; redaction; CSP; path containment; test hooks excluded from release builds. |
| 16 Persistence / recovery | **Works** | Migrations per transaction; backup before upgrade; validated backup restore; ORBIT and task recovery never replay actions. |
| Release gates (§23) | **Partial** | Build, tests, checksums: yes. Fresh install, upgrade from 0.7.0 with data preserved, uninstall: **not automated**. |

## 4. What must be preserved

Everything marked Works above, in particular: the approval binding (step + tool + hash, single use), Destructive
always denied, credentials only in the OS keyring, local-only Vault rule, recovery that pauses instead of replaying,
the voice ring driven only by real audio, ORBIT rules in the core, the backup before every schema upgrade, and the
first-launch line "Created with love.".

## 5. Risks

* **Schema change.** 1.0 adds schema v11. Additive only (new columns with defaults, new tables); the existing
  pre-upgrade backup covers it; an automated upgrade test from a real 0.7.0 database is added to the release workflow.
* **Context growth.** Project records add to every project request: bounded by a setting (default 3,500 characters),
  can be turned off, and audited with counts.
* **Autonomy.** Atlas recording project decisions by itself is new. It is a LocalWrite in its own category, reversible,
  labelled "saved by Atlas", in the activity history, and can be switched to ask-first.
* **CI.** The Ubuntu `cargo test` hang may hide failures on Linux; the Windows release workflow remains the gate.

## 6. Carried-over open items

Ubuntu CI hang (above); no OCR or semantic search; specialist teams sequential only; macOS never launched by a
person; installer unsigned; paid providers never run live; voice latency never measured on hardware.
