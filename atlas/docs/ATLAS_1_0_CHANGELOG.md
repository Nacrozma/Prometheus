# ATLAS 1.0 change log (by milestone)

Starting point: 0.7.0 (`aac6887`). Each milestone was committed and pushed on its own to
`claude/prometheus-ai-evaluation-pxqzfr`.

| Milestone | Commit | What changed |
|---|---|---|
| Phase 0: audit and plan | `c7ee28b` | `ATLAS_1_0_AUDIT.md` (baseline: vitest 115, cargo 243 / 0 / 6), `ATLAS_1_0_IMPLEMENTATION_PLAN.md` |
| M1 + M2: project workspaces, ORBIT in projects | `04000df` | Schema 11 (`projects.brief`, `project_items`, `project_item_events`, `orbit_sessions.project_id`); records with validation, duplicate guard, credential refusal, history; overview with linked tasks and ORBIT sessions, progress, rule-based next step; continuity section in project conversations (setting, size limit, audit); tools `project.overview`, `project.record` with their own policy rule; project export v2 and full export; project workspace page; ORBIT project picker, Milestones and Decisions panels, project connections; 9 Rust and 3 vitest tests |
| M3: approval details | `c2b4a5f` | `ApprovalFacts` from the tool's permission class stored with the request; card shows reversibility and outcomes; core, engine and card tests |
| M4: Command Centre | `e084302` | Ten rail sections (no page or shortcut removed), palette by section, Home projects panel with `project_summaries`; navigation and summary tests |
| M5: release gates, version | `17bed58` | `--self-check`; `tests/release/install-gates.ps1`; `atlas-release`: tag/version check, `publish: false` dry run, no `--clobber`, per-version notes; version 1.0.0 |
| Visual QA and fixes | `874d63d` | Project harness and screenshots; ORBIT project scenes; `Select` width fix; shorter placeholders; Forge test diagnostics |
| M6: documentation | `fe8a5b6` | Architecture, testing, security, migration, release checklist, changelog, release notes, state documents |
| Gate script fix, gates-only workflow | `4cea889` | Quoted install paths; installer uploaded before the gates; `atlas-install-gates`. **Built and published as 1.0.0.** |
| Release records | (after publishing) | Links, checksums, final report, release history |
