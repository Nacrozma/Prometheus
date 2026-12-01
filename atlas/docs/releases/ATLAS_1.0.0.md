## ATLAS 1.0 — projects that Atlas can pick up where you left them

ATLAS 0.7.0 already had the machinery of a co-pilot (memory, Forge, ORBIT workflows, approvals, tasks and reminders, local voice). 1.0 connects it around **projects as persistent workspaces**, makes approvals say plainly what will happen, organises the app into ten sections, and adds automated install, upgrade and uninstall checks to every release.

### New in 1.0
- **Project workspaces.** A project now has a brief, goals, requirements, milestones (with due dates), decisions, notes, blockers and references, each with its own history, next to its tasks, conversations and ORBIT sessions. A new project page shows progress, overdue items, recent activity and a **suggested next step**. That step comes from fixed rules over your records (blockers first, then overdue tasks, near milestones and so on), not from a model.
- **Atlas resumes projects from the records.** In a project conversation, Atlas receives a bounded summary of that project's records: the brief, open decisions, goals, milestones, blockers, open tasks and the next step. Records from other projects are never sent. You can turn this off or set its size in Settings, and the activity log records each time it is sent and whether it left your computer.
- **Atlas can record decisions and notes.** Two new tools: *Project overview* reads the records; *Save a project record* adds a decision, milestone, note, blocker or other record, marked "saved by Atlas", or closes one. These records are internal and reversible, so under balanced autonomy Atlas saves them without asking. One setting makes it ask first. The same open record is never stored twice.
- **ORBIT in projects.** Start an ORBIT session from a project, or put an existing session into one. Its **Milestones** and **Decisions** panels, its brief and its next step then come from the project's real records, and new connections show decisions constraining the plan and a blocker or milestone driving the next step.
- **Approval cards** now say whether an action is reversible and what approving or declining will do. The core works this out from the tool's declared permission class, never from the model's words. Approval is still bound to one step, one tool and one exact action, used once.
- **Command Centre.** The navigation is grouped into Home, Intelligence, ORBIT, Projects, Tasks, Forge, Research, Memory, Activity and Settings. Every 0.7.0 page and keyboard shortcut is still there. Home lists your active projects with their next step.
- **Self-check:** `ATLAS Co-Pilot.exe --self-check report.json` verifies your data folder (integrity, schema, record counts) without opening a window or reading any keys.

### Improved
- ORBIT's header fits on one row again (a width bug in a shared control made the session picker fill the whole row in 0.7.0).
- The project and full-data exports include project records (project export format 2).

### Installation and upgrade
- Upgrading from 0.7.0 keeps everything. The database moves from schema 10 to 11 by adding columns and tables only; nothing existing is rewritten. A backup of the old database (`atlas.pre-v11.bak`) is written first.
- Every release now passes, on a clean Windows runner, before it is published: a fresh install with a self-check; a silent uninstall that removes the program and keeps your data; an upgrade from the previous release (whose installer is checked against its published checksum) with known records proven to survive; and a final uninstall.

### What was tested, and how
- **Software tests:** 257 Rust tests and 122 frontend unit tests pass (6 Rust tests that need live keys, a running Prometheus or the real voice engines are skipped), plus typecheck and lint. Model providers are simulated in these tests (scripted, no live calls).
- **Release gates:** the installer below passed the install, upgrade-from-0.7.0 and uninstall gates on a GitHub-hosted Windows runner.
- **Not tested live:** paid AI providers (no keys in the test environment), and voice on physical hardware for this release. Voice code and defaults are unchanged from 0.7.0, which the owner reported working with a slight delay.

### Known limitations
- The installer is not code-signed, so Windows SmartScreen will warn.
- The Vault has no OCR or semantic search. Specialist teams run one after another. Forge folders are not yet linked to Atlas projects.
- macOS and Linux builds are not published. Linux has no speech recognition.
