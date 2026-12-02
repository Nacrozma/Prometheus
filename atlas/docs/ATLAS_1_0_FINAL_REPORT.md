# ATLAS 1.0 final report

**Status:** ATLAS 1.0.0 published on 2026-12-01 after every release gate passed. Installer unsigned (disclosed).

## Starting point and result
1. **Starting baseline:** ATLAS 0.7.0 (tag `atlas-v0.7.0`, published 2026-11-21).
2. **Starting commit:** `aac6887`.
3. **Final commit:** `4cea889` (the commit built and published); documentation updates follow it on the same branch (`claude/prometheus-ai-evaluation-pxqzfr`).

## What is genuinely new compared with 0.7.0
Projects are persistent workspaces (brief, goals, requirements, milestones, decisions, notes, blockers, references
with history, a project page and a rule-based next step) that Atlas resumes from in every project conversation,
and that ORBIT shows as live panels. Atlas can save project decisions and notes itself (switchable to ask-first).
Approval cards say whether an action is reversible and what approving or declining does. The app is organised in
ten sections with active projects on Home. Every release is now proven to install fresh, upgrade from the previous
version with data intact, and uninstall cleanly, on a clean Windows machine, before it is published.

## 4. Architecture changes
See `ATLAS_1_0_ARCHITECTURE.md`. Summary: schema 11 (additive), `projects.rs` workspace module, one context source
added to the engine, a `project` policy rule, approval facts stored with each request, sectioned navigation,
`--self-check` in the shell, install gates in the release workflow.

## 5. Implemented features
Listed with tests in `ATLAS_1_0_TESTING.md` §2 and per commit in `ATLAS_1_0_CHANGELOG.md`.

## 6. Preserved 0.7.0 features
All of them: conversations, routing (Auto/Budget/Balanced/Quality/Manual over Fast/Standard/Heavy, fallback),
budgets, memory (provenance, review, supersede, conflicts), Vault, Forge (four disciplines, change log, revert,
git), ORBIT (plans, versions, workflows with ten validated step states, recovery that never replays), tasks with
recurrence and reminders, scheduler with de-duplication, focus, recap, briefing, specialists, siblings, Trust
Center, voice (local engines, continuous mode, barge-in, ring from real audio), tray, global shortcut,
notifications. All 243 baseline Rust tests and 115 baseline frontend tests still pass. No page, label or shortcut
was removed.

## 7. Database migrations
Schema 10 → 11, additive (`ATLAS_1_0_MIGRATION.md`); a backup is written before the upgrade. Proven by a unit test on
a real schema-10 database and by the Windows upgrade gate from the published 0.7.0 installer.

## 8. Security improvements
`ATLAS_1_0_SECURITY.md`: credentials refused in project records; project isolation in context; audit of record use;
autonomy rule that cannot relax stronger classes; approval facts from declared classes; the release workflow can no
longer overwrite a published release; the old installer is checksum-verified before the upgrade gate. No open
critical or high findings.

## 9. Performance measurements
* Project overview + continuity section at the record limit (2,000 records, 500 tasks): **13.3 ms per turn**
  (debug build, this container; release builds are faster). Section size 3,332 characters within a 3,500 limit.
* Frontend production bundle: 1,361.8 kB JS (403.8 kB gzip) + 74.0 kB CSS. One bundle, as in 0.7.0 (known issue).
* ORBIT rendering: unchanged engine and budgets from 0.7.0; two extra panels in three of the four modes.

## 10. Test totals
| Suite | Baseline 0.7.0 | 1.0 |
|---|---|---|
| `cargo test --workspace` (Linux) | 243 passed, 0 failed, 6 ignored | **257 passed, 0 failed, 6 ignored** |
| vitest | 115 passed | **122 passed** |
| typecheck / lint | pass / 0 errors, 8 warnings | pass / 0 errors, 8 warnings (unchanged) |
| Windows release run (checks + build + gates) | — | **pass**: typecheck, vitest, `cargo test --workspace`, production build, test-hook check, all install gates ([publishing run](https://github.com/Nacrozma/Prometheus/actions/runs/46672388186); [dry run](https://github.com/Nacrozma/Prometheus/actions/runs/46668798785)) |

## 11. Integration coverage
Engine integration tests through the real dispatcher with scripted model providers: project continuity and
isolation, Atlas recording, ask-first, rejected record, approval facts on a real approval. **Mock only:** model
providers.

## 12. End-to-end results
The WebDriver end-to-end suite was not run in this container (no WebDriver); none of its selectors changed. The
packaged application was exercised by the install gates (fresh, upgrade, uninstall, self-check) on Windows.

## 13. Installer and upgrade verification
All on `windows-latest`, against the published installer, in the [publishing run](https://github.com/Nacrozma/Prometheus/actions/runs/46672388186) (and identically in the [dry run](https://github.com/Nacrozma/Prometheus/actions/runs/46668798785)):
* **Fresh install:** 1.0.0 installed to `%LOCALAPPDATA%\ATLAS Co-Pilot`; self-check: schema 11, integrity ok, settings ok.
* **Uninstall:** program and uninstall entry removed; data folder kept.
* **Upgrade from 0.7.0:** the published 0.7.0 installer (checksum verified) installed, started once to create its
  database (schema 10), known project, memory, task and conversation added; 1.0.0 installed over it; self-check:
  schema 10 → 11, backup `atlas.pre-v11.bak` written, every known record present.
* **Final uninstall:** clean.
* **Checksum:** computed in the release job from the final installer; afterwards the published installer and MSI were
  downloaded and both matched `SHA256SUMS.txt` (they were hashed, not run).

Physical PC: the owner reported (2026-12-02) that 1.0 was checked on a real Windows PC and works very well (owner report, no measurements recorded). Not done: MSI install (built, not install-tested).

Earlier gate attempts: the first dry run failed in the pre-release tests (the Forge debugger test, intermittent; it
passed on the next two runs and now prints diagnostics); the second built and checked 1.0.0, then the gate script
stopped on a quoted install path (script bug, fixed). Nothing was published from either.

## 14. Known limitations
Unsigned installer; no OCR or semantic search; specialist teams sequential; Forge folders not linked to projects;
one frontend bundle; macOS and Linux packages not published; the Ubuntu push CI `cargo test` hang (pre-existing);
the Forge debugger engine test failed once on Windows and passed on the re-run (diagnostics added).

## 15. Unverified external integrations
Anthropic, OpenAI, OpenRouter, Mistral, Cerebras, OpenAI-compatible endpoints and Tavily web search have never been
called live (no keys). Ollama was not run.

## 16. Outstanding hardware-dependent checks
Update 2026-12-02: the owner reported (2026-12-02) that 1.0 was checked on a real Windows PC and works very well (owner report, no measurements recorded). Still unmeasured:
Voice on a real microphone and speakers for 1.0 (code unchanged from 0.7.0); tray, global shortcut and system
notifications by a person on a real desktop; voice latency measurement.

## 17–20. Release
* Release URL: https://github.com/Nacrozma/Prometheus/releases/tag/atlas-v1.0.0
* Installer download URL: https://github.com/Nacrozma/Prometheus/releases/download/atlas-v1.0.0/ATLAS-Co-Pilot-Setup-x64.exe
* Installer SHA-256: `4b4119e7e7e3480d3adcef071b4e96dc9c8b71daef3fb53fe368b81535ad44d3` (MSI: `93d3c2337daaa3107cd5124ae02acaea7e8c353d939fc1957a9e85e2008c6d89`)
* Release tag: `atlas-v1.0.0`
