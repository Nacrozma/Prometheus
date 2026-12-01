# ATLAS 1.0 architecture

1.0 keeps 0.7.0's architecture (see `ARCHITECTURE.md`): every rule lives in the Rust core (`core/`, crate
`atlas-core`); the Tauri shell (`src-tauri/`) is a thin command layer; the React frontend (`src/`) validates every
response with zod. This document covers what 1.0 adds and the decisions behind it.

## 1. Projects as workspaces (`core/src/projects.rs`)

```
projects (+ brief)                 ← schema 11 column
  ├─ project_items                 ← goal | requirement | milestone | decision | note | blocker | reference
  │     status open | done | dropped, due_date, source user | atlas
  ├─ project_item_events           ← history: added / edited / status / deleted / brief, with the actor
  ├─ todos.project_id              ← tasks stay in the one task system (no second task list)
  ├─ conversations.project_id      ← as before
  ├─ memories.project_id           ← as before
  ├─ vault_documents.project_id    ← as before
  └─ orbit_sessions.project_id     ← schema 11 column, ON DELETE SET NULL
```

* **Single source of truth.** The overview reads records by reference (tasks from `todos`, sessions from
  `orbit_sessions`). Nothing is copied between memory, chat and the project, which matches spec §6.1 ("avoid
  duplicating project information").
* **Validation in the core:** title 1–200 characters, details ≤ 4,000, due date `YYYY-MM-DD`, at most 2,000 records
  per project. Credentials are refused, using the same detector as memory. The same *open* record (kind + title,
  ignoring case and spacing) is refused with a conflict, so repeated model calls cannot flood a project.
* **Next step (`next_action`)** is deterministic, in priority order: open blocker → overdue task → nearest dated
  milestone within 14 days (or overdue) → most urgent open task → next milestone → missing brief → missing goal.
  The rule is shown with the suggestion and it is never presented as model output.
* **ORBIT link.** `orbit_sessions.project_id` is the source of truth. `orbit::get` reads it over the JSON copy, so
  deleting a project detaches its sessions. A session started from a project creates its conversation inside the
  project.

## 2. Context engine addition (`core/src/engine.rs`)

0.7.0 already assembled context from relevant memories, pinned memories, Vault passages (with local-only
enforcement) and history fitted to the model's window, with source attribution and audit. 1.0 adds one source.
When the conversation belongs to a project and `settings.projects.use_records_in_chat` is on, the system prompt
gets `projects::continuity_section`:

* bounded by `settings.projects.max_record_chars` (500–12,000, default 3,500); sections are dropped whole, in
  priority order (blockers, decisions, goals, requirements, milestones, notes, open tasks, next step);
* each record is labelled with who entered it (`(user)` or `(atlas)`), and the next step is labelled
  "rule-based, from the records";
* an audit event `project.records_used` records counts, the provider and whether the request left the device (no
  text);
* only the conversation's own project is read, so other projects never contribute.

## 3. Tools and autonomy

* `project.overview`: ReadOnly, category `project`.
* `project.record`: LocalWrite, category `project`. `policy::decide_tool` has a dedicated rule:
  `settings.projects.atlas_may_record` (default on) → Allow, off → Ask. The rule applies only to LocalWrite with no
  network; a stronger class is never relaxed by the category. Records it creates carry `source = atlas` and appear in
  the project's activity.

## 4. Approval facts (`core/src/approvals.rs`)

`approvals::facts_for(class, network, timeout)` → `{class, reversibility, network, if_approved, if_rejected}`.
These are created by the dispatcher at the moment it asks, from the tool's *declared* permission class, and stored
inside the approval's `preview` JSON under `facts`. That needs no migration, and older rows read with empty facts,
which the card hides. The binding (step + tool id + action hash, consumed once) is unchanged.

## 5. Navigation (`src/app/Rail.tsx`)

`SECTIONS` (10) and a `section` on each `NAV` entry; the rail renders each section as an accessible `role="group"`.
Pages, labels and shortcuts are unchanged, because the end-to-end suite and people depend on them.

## 6. Self-check and release gates

* `src-tauri/src/selfcheck.rs`: handled in `run()` before Tauri is built, so no window, tray, single-instance
  forwarding or background work happens. It resolves the same data folder as Tauri's `app_data_dir()`, and a unit
  test pins the identifier to `tauri.conf.json`. It opens the database through `Db::open` (the real upgrade path,
  backup included), then checks `integrity_check`, `foreign_key_check`, schema and settings, and writes ids and
  counts only.
* `tests/release/install-gates.ps1` and the `atlas-release` workflow: see `ATLAS_1_0_TESTING.md` §3.

## Trade-offs

* **Rule-based next step instead of a model suggestion:** cheaper, explainable and the same every time; a model can
  still advise in conversation, with the records in context.
* **Facts inside the preview JSON instead of a new column:** no migration for presentation data. The cost is that the
  facts cannot be queried in SQL, which nothing needs.
* **Grouped rail instead of collapsed sub-navigation:** keeps every page one click away and keeps automated tests
  stable. The cost is a tall rail (it scrolls on short windows).
