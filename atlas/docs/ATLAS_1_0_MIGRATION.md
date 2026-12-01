# Upgrading to ATLAS 1.0

## For people using ATLAS

Install 1.0 over 0.7.0 (or any earlier version) with the normal installer. Conversations, projects, memories,
tasks, reminders, Vault documents, ORBIT sessions, settings and API keys are kept. Keys stay in Windows Credential
Manager and are not touched.

On first start, Atlas copies your database to `%APPDATA%\app.atlascopilot.desktop\atlas.pre-v11.bak` and then
upgrades it. If anything ever looks wrong, close Atlas and keep that file: it is the complete 0.7.0 database.

To check your data folder at any time without opening the app, run the program with `--self-check report.json`.
The report says whether the database is intact and on the current schema, and how many records it holds.

## What changes in the database (schema 10 → 11)

Additive only; nothing existing is rewritten or deleted:

```sql
ALTER TABLE projects ADD COLUMN brief TEXT NOT NULL DEFAULT '';
CREATE TABLE project_items (...);          -- goals, requirements, milestones, decisions, notes, blockers, references
CREATE TABLE project_item_events (...);    -- their history
ALTER TABLE orbit_sessions ADD COLUMN project_id TEXT REFERENCES projects(id) ON DELETE SET NULL;
```

Mechanics, unchanged from 0.7.0: each migration runs in its own transaction and bumps `user_version` inside it,
so a failure leaves the database at the last complete version. Before any upgrade of an existing database, a
`VACUUM INTO` copy is written. A database from a newer version is refused, never downgraded.

New settings use defaults when absent: `projects.use_records_in_chat = true`, `projects.max_record_chars = 3500`,
`projects.atlas_may_record = true`, `home.show_projects = true`.

## Export formats

* Project export: `format_version` 2 adds `records` and `record_history`. Version 1 files are still readable as
  plain JSON (ATLAS has no project import).
* Full export: adds `project_records`.

## Verified

* Unit test: a real schema-10 database (built with the 0.7.0 migrations) with a project, memory and task upgrades
  to 11; records kept; backup written (`selfcheck::tests::fresh_folder_and_upgrade_from_v10_keep_data_and_leave_a_backup`).
* Release gate on Windows: the published 0.7.0 installer, its own database, known records, then the 1.0
  installer over it; the self-check proves the upgrade, the backup and every record (`tests/release/install-gates.ps1`).

## Going back

Downgrading is not supported: 0.7.0 refuses a schema-11 database. To return to 0.7.0, uninstall 1.0, restore
`atlas.pre-v11.bak` as `atlas.db`, then install 0.7.0. Records created in 1.0 are lost.
