# Current state

**Updated:** 2026-12-03 · **Branch:** `claude/prometheus-ai-evaluation-pxqzfr` (the repository's default branch;
there is no `main`) · **Latest published:** [atlas-v1.0.0](https://github.com/Nacrozma/Prometheus/releases/tag/atlas-v1.0.0)
(2026-12-01, setup SHA-256 `4b4119e7e7e3480d3adcef071b4e96dc9c8b71daef3fb53fe368b81535ad44d3`). Previous: 0.7.0 (2026-11-21). 0.6.0 was never published.

## Neural Genesis (2026-12-03, unreleased, 1.1.0 candidate)
New introduction (16.4 s story: synapses → neural core → ATLAS → "Created with love." → welcome), a 2.7 s everyday
start-up (Settings → Desktop → Start-up animation, default on; never with reduced motion or when started hidden) and a
reduced-motion still version. Doc: `docs/ATLAS_FIRST_LAUNCH_EXPERIENCE.md`. Also fixed: Forge `kill_tree` used
`kill -KILL -<pgid>`, which procps-ng 4.0.4 turns into `kill(-1)` for ids starting with 1. That was the cause of the Ubuntu CI
job being killed since November, and a real risk on Linux desktops; it now uses `killpg`. Not released yet (release
sequence agreed with the owner: Prometheus sun review first). Root handover: `../../docs/SESSION_HANDOVER.md`.

## ATLAS 1.0 (complete)

Specification: the owner's "ATLAS 1.0 — The Complete AI Co-Pilot Evolution". Audit, plan and every 1.0
document live in `docs/ATLAS_1_0_*.md`; release notes in `docs/releases/ATLAS_1.0.0.md`.

| Milestone | Status |
|---|---|
| Phase 0 audit and plan | Done |
| M1 project workspaces (schema 11, records, overview, next step, continuity context, tools, page) | Done, tested |
| M2 ORBIT in projects | Done, tested, screenshots |
| M3 approval facts | Done, tested |
| M4 Command Centre (ten sections, Home projects) | Done, tested |
| M5 self-check, install/upgrade/uninstall gates, version 1.0.0 | Done; gates run on Windows in `atlas-release` |
| M6 documentation | Done |
| M7 publish 1.0.0 | **Published** 2026-12-01 ([run](https://github.com/Nacrozma/Prometheus/actions/runs/46672388186)); final report: `docs/ATLAS_1_0_FINAL_REPORT.md` |

## Standing rules from the owner
* Every new feature gets a screenshot in `docs/screenshots/` and `docs/WHATS_NEW_SCREENSHOTS.md`.
* Standing authorisation to publish new versions when every release check passes (root `CLAUDE.md` §20). Never
  replace a published release (the release workflow now refuses an existing tag).
* Do not change voice recognition defaults or tune latency without a Voice check report.
* Atlas and Prometheus stay separate projects; `prometheus.py` is not modified for ATLAS work.
* The welcome line never uses the owner's name. The dedication is exactly "Created with love."

## Open items (not blockers)
Ubuntu push CI `cargo test` hang (pre-existing); no OCR or semantic search; specialist teams sequential; Forge
folders not linked to projects; installer unsigned; paid providers never run live; voice latency not measured.
See `KNOWN_ISSUES.md`.

## Next
After 1.0: deferred items in `docs/ATLAS_1_0_IMPLEMENTATION_PLAN.md` (OCR and semantic search, research reports, Forge folders linked to projects, parallel specialists), the Ubuntu CI hang. A real-PC check of 1.0 was done by the owner on 2026-12-02 (reported working very well).
