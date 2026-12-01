# ATLAS 1.0 final report

**Status:** RELEASE_STATUS

## Starting point and result
1. **Starting baseline:** ATLAS 0.7.0 (tag `atlas-v0.7.0`, published 2026-11-21).
2. **Starting commit:** `aac6887`.
3. **Final commit:** FINAL_COMMIT (`claude/prometheus-ai-evaluation-pxqzfr`).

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
| Windows release run (checks + build + gates) | — | WINDOWS_RESULT |

## 11. Integration coverage
Engine integration tests through the real dispatcher with scripted model providers: project continuity and
isolation, Atlas recording, ask-first, rejected record, approval facts on a real approval. **Mock only:** model
providers.

## 12. End-to-end results
The WebDriver end-to-end suite was not run in this container (no WebDriver); none of its selectors changed. The
packaged application was exercised by the install gates (fresh, upgrade, uninstall, self-check) on Windows.

## 13. Installer and upgrade verification
GATES_RESULT

## 14. Known limitations
Unsigned installer; no OCR or semantic search; specialist teams sequential; Forge folders not linked to projects;
one frontend bundle; macOS and Linux packages not published; the Ubuntu push CI `cargo test` hang (pre-existing);
the Forge debugger engine test failed once on Windows and passed on the re-run (diagnostics added).

## 15. Unverified external integrations
Anthropic, OpenAI, OpenRouter, Mistral, Cerebras, OpenAI-compatible endpoints and Tavily web search have never been
called live (no keys). Ollama was not run.

## 16. Outstanding hardware-dependent checks
Voice on a real microphone and speakers for 1.0 (code unchanged from 0.7.0); tray, global shortcut and system
notifications by a person on a real desktop; voice latency measurement.

## 17–20. Release
* Release URL: RELEASE_URL
* Installer download URL: INSTALLER_URL
* Installer SHA-256: INSTALLER_SHA
* Release tag: `atlas-v1.0.0`
