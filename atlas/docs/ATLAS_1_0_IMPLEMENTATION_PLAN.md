# ATLAS 1.0 implementation plan

**Basis:** `ATLAS_1_0_AUDIT.md` (0.7.0 at `aac6887`). **Principle:** 0.7.0 already implements most of the
specification's machinery (context assembly, memory, missions/workflows, Forge, approvals, scheduler, voice, ORBIT).
1.0 therefore spends its effort on the real gaps rather than rewriting working systems: **projects as persistent
workspaces** and everything that connects to them, honest **approval details**, a **unified navigation**, and
**automated install / upgrade / uninstall release gates**. Each milestone is committed and pushed on its own, with
its tests.

## Milestones

| # | Milestone | Spec phases | Contents | Exit evidence |
|---|---|---|---|---|
| M1 | Project workspaces | 1, 2, 3 | Schema v11 (additive): `projects.brief`, `project_items` (goal, requirement, milestone, decision, note, blocker, reference; open/done/dropped; due date; source user/atlas), `project_item_events`, `orbit_sessions.project_id`. Core: validation, duplicate guard, credential refusal, history, overview (records + linked tasks + ORBIT sessions + progress + activity), rule-based next step, bounded continuity section in every project conversation (setting + audit), tools `project.overview` / `project.record` (own permission rule), project export v2 and full export. UI: project workspace page. | Core unit tests, engine integration tests (records reach only their own project's requests; Atlas records as itself; ask-first when turned off; rejected record not saved), vitest, typecheck |
| M2 | ORBIT in projects | 4 | Start an ORBIT session from a project (its conversation lives in the project); choose / change a session's project in ORBIT; Milestones, Decisions and Blockers panels from the project's real records. | vitest for panel derivation, screenshots |
| M3 | Approval details | 6 | `ActionPreview` gains `reversible` and the outcome of approving / rejecting, derived from the tool's permission class (never claimed by the model); the approval card shows them. | core tests per class, vitest |
| M4 | Command Centre | 7 | Navigation grouped into the spec's sections (Home, Intelligence, ORBIT, Projects, Tasks, Forge, Research, Memory, Activity, Settings) without removing any page; Home shows active projects with their next step. | vitest, e2e selectors updated, screenshots |
| M5 | Release gates | 8, 9 | `atlas-desktop --self-check <report.json>`: opens (and migrates) the real data folder, checks integrity, schema and row counts, never prints secrets, exits without a window. Release workflow: fresh install → self-check; install 0.7.0 → create its database → seed data → upgrade to 1.0 → self-check proves the data survived; silent uninstall → binary gone, data kept. | the Windows workflow log |
| M6 | Documentation | 9 | ARCHITECTURE, TESTING, SECURITY, MIGRATION, RELEASE_CHECKLIST, CHANGELOG, FINAL_REPORT; README, INSTALL, CHANGELOG, `docs/project/CURRENT_STATE.md`; screenshots. | review against the code |
| M7 | Publish 1.0.0 | 10 | Version 1.0.0 in every manifest; release workflow with tag `atlas-v1.0.0`; checksums from the final installer; earlier releases untouched. | published release, final report |

## Deliberately not changed in 1.0

* **Voice recognition defaults and latency tuning:** standing owner rule: not without a Voice check report from real
  hardware. Voice 2.0 work in 1.0 is verification that the existing continuous mode, barge-in, ring and device
  handling still pass, not new defaults.
* **Provider list:** Anthropic, OpenAI, OpenRouter, Mistral, Cerebras, OpenAI-compatible and Ollama are already
  supported; no new paid service is added.
* **Rendering stack of ORBIT:** canvas/WebGL as in 0.7.0; no new engine.

## Deferred beyond 1.0 (documented, not hidden)

OCR and semantic search for the Vault; research reports as a first-class exportable type with cross-source
comparison; linking Forge folders to Atlas projects; parallel specialist teams; a fix for the Ubuntu CI `cargo test`
hang (Linux release builds are not published, Windows is the release gate).
