# ATLAS 1.0 testing

Kinds of evidence are kept apart: **software tests** (automated, scripted model providers), **packaged-app gates**
(the real installer on a clean Windows runner), **live integrations** (real provider keys: none in 1.0) and
**physical hardware** (microphone, speakers: none in 1.0).

## 1. Baseline (0.7.0, before any change)

Clean worktree of `aac6887`: typecheck and lint pass (8 warnings); vitest 115/115; `cargo test --workspace` 243
passed, 0 failed, 6 ignored. Details: `ATLAS_1_0_AUDIT.md` §1.

## 2. Automated tests added in 1.0

| Layer | Test | Proves |
|---|---|---|
| Core unit | `projects::tests::records_validate_dedupe_and_refuse_secrets` | validation, duplicate guard, credential refusal, unknown project |
| Core unit | `projects::tests::status_changes_are_recorded_and_closed_items_free_the_title` | history, superseded decisions, delete |
| Core unit | `projects::tests::next_action_follows_the_documented_priority` | every rule of the next step, overdue flag, progress |
| Core unit | `projects::tests::overview_reads_linked_tasks_and_continuity_is_bounded_and_labelled` | one task system, labels, budget |
| Core unit | `projects::tests::summaries_list_active_projects_with_their_next_step` | Home summary, archived excluded |
| Core unit | `projects::tests::deleting_a_project_removes_its_records_and_detaches_orbit` | cascade, ORBIT link cleared |
| Core unit | `policy::tests::project_records_follow_their_own_setting_and_nothing_else` | autonomy rule cannot relax stronger classes |
| Core unit | `approvals::facts_tests::facts_follow_the_permission_class_and_are_stored_with_the_request` | facts per class, storage, pre-1.0 rows |
| Engine integration | `project_records_reach_the_model_only_for_their_own_project` | continuity in the request, isolation, setting off, audit |
| Engine integration | `atlas_saves_project_records_as_itself_and_never_duplicates_them` | tool through the real dispatcher, no approval by default, duplicate refused |
| Engine integration | `project_record_asks_first_when_the_owner_turns_off_atlas_recording` | approval requested; rejected record not saved |
| Engine integration | `local_write_requires_approval_and_runs_once_approved` (extended) | real approval carries facts |
| Shell unit | `selfcheck::tests::identifier_matches_the_tauri_config`, `argument_parsing` | self-check finds the same folder as the app |
| Shell unit | `selfcheck::tests::fresh_folder_and_upgrade_from_v10_keep_data_and_leave_a_backup` | fresh database; real schema-10 database upgraded with records kept and backup written; no content in report |
| Frontend | `orbit-space.test.ts` (3 new) | Milestones/Decisions panels, next step, brief, project connections only for real relationships |
| Frontend | `approval-card.test.tsx` (extended + 1 new) | reversibility and outcomes shown; risky wording; pre-1.0 approvals quiet |
| Frontend | `navigation.test.ts` (new, 3) | ten sections; every 0.7.0 page, label and shortcut kept |

## 3. Release gates (packaged application)

`tests/release/install-gates.ps1`, run by `.github/workflows/atlas-release.yml` on `windows-latest` against the
exact installer that is published:

1. **Fresh install** (`/S`), uninstall entry and version checked, then `--self-check`: new database, current
   schema, integrity ok.
2. **Uninstall** (`/S`): program and uninstall entry removed, data folder kept.
3. **Upgrade from the previous release:** the previous installer is downloaded and checked against its published
   `SHA256SUMS.txt`, installed, and started once so it creates its own database. Known records (project, memory,
   task, conversation) are added with that schema, then the new installer runs over it. `--self-check` must show
   `schema_before` = the old schema, `schema_after` = current, a pre-upgrade backup, and every known record id.
4. **Final uninstall.**

Before the gates, the same workflow runs typecheck, vitest, `cargo test --workspace`, the production build and
`no-test-hooks.sh` on the release binary. A `publish: false` dry run runs everything except publishing.

## 4. Visual QA

The real pages in Chromium with the IPC answered from sample records (parsed by the real schemas):
`tests/visual/project-shots.mjs` (project list, workspace at 1440×900 and 1280×800, full page, empty state) and
`tests/visual/orbit-shots.mjs` (two new scenes with a project-linked session). Files are in `docs/screenshots/`.
These show layout and rendering, not behaviour against the real backend.

## 5. Not covered (stated honestly)

* **Live providers:** no API keys in this environment; all model behaviour is scripted. Live tests
  (`live_providers.rs`) stay ignored.
* **Voice on hardware:** no microphone or speakers; voice code and defaults are unchanged from 0.7.0, and
  `voice_real_engines.rs` stays ignored here.
* **End-to-end suite** (`tests/e2e/app.e2e.mjs`): runs in the push CI with a WebDriver; not run in this container.
  No selector it uses was changed.
* **macOS and Linux packages:** not published, not install-tested.
* **Ubuntu push CI:** `cargo test --workspace` has hung to the job limit since 0.7.0 (pre-existing). The Windows
  release workflow runs the full suite and is the release gate.

## 6. Final results

Recorded in `ATLAS_1_0_FINAL_REPORT.md` with the run links.
