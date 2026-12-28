# Engineering projects (P2)

Status: implemented 2026-12-28, programme phase P2 ("Engineering project store"). No version bump, nothing published.

## What it is and why

Before P2 an experiment had nowhere to live except a flat list: requirements, constraints, assumptions, decisions and
design revisions had no home (audit `NEXT_GENERATION_AUDIT.md`, gap 1 and finding P-6). "Projects" in the desktop app
were, and still are, **workspace folders** for Forge (`app/services/project_intel.py`, shown as *Project
intelligence*). An engineering project is something else: the design record of a piece of engineering work.

| Part | Where |
|---|---|
| Domain logic, persistence, assessment, export | `eng/projects.py` (no Qt, no network) |
| Tool actions (audited) | `prometheus.py` → `engineering_lab` (`project_list`, `project_get`, `project_assess`, `project_export`, `project_link`; `run`/`report` take `project_id`) |
| Desktop view | `app/ui/eng_projects.py`, Engineering → *Engineering projects* |
| Lab integration | `app/ui/eng_lab.py`: project and revision pickers used by *Run & record*; *Link* for the selected experiment |
| Tests | `tests/test_eng_projects.py`, `tests/test_desktop_app.py` (smoke), self-test, upgrade gate |

**Experiments remain the authoritative numerical records.** A project only references experiment ids; every number it
shows is read from a stored experiment record. Nothing in a project is computed by a language model.

## What a project holds

Schema `prometheus.eng_project/1`, one file per project: `<data>/engineering/projects/PRJ-YYYYmmdd-HHMMSS-xxxx.json`.

| Field | Content |
|---|---|
| `title`, `brief`, `objectives[]`, `status` | active, on hold, complete, archived |
| `requirements[]` (`R1`…) | text, priority (must/should/could), status (open/waived/withdrawn), rationale, and an acceptance criterion: **measurable** `{output, comparator, target, unit, tolerance, model}` and/or written `acceptance_text`. One of the two is required. |
| `constraints[]` (`C1`…) | text, hard/soft |
| `assumptions[]` (`A1`…) | text, source |
| `decisions[]` (`D1`…) | title, decision, **rationale (required)**, alternatives, status (proposed/accepted/rejected/superseded), `supersedes`, linked requirement and experiment ids. Accepting a decision that supersedes another marks the old one superseded. |
| `revisions[]` (`V1`…), `current_revision` | named design states: description, parameter snapshot (plain JSON), parent revision |
| `experiments[]` | links: experiment id, revision, requirement ids it is evidence for, note, time, and a **snapshot** of the record at link time (title, model, model version, input hash, validation status, SHA-256 of the record file) |
| `reports[]` | report files inside the engineering data folder (path relative to it, SHA-256 at link time) |
| `risks[]` (`K1`…) | text, likelihood, impact, mitigation, status |
| `evidence[]` (`E1`…) | text, kind (experiment/test/document/review/hardware), reference, supported requirement ids. Hardware evidence must reference measured data. |
| `history[]` | append-only: time, action, source (`desktop`, `engineering_lab tool`, …) and the detail, including the **full content of anything edited or removed** |
| `rev`, `counters` | save counter (optimistic concurrency); per-kind id counters so ids are never reused |

Comparators: `<=`, `<`, `>=`, `>`, `==` (relative 1e-9), `within` (|value − target| ≤ tolerance). Units are any unit
`eng/units.py` parses; `-` means dimensionless. Output paths are an output name or a dotted path
(`joints.shoulder.peak_torque_Nm`).

## Persistence and recovery rules (enforced in `eng/projects.py`, not the UI)

* Every change is read → change → append history → atomic write (`state_io.atomic_write_json`) under a per-folder
  lock. Each save raises `rev`. A caller that passes `expected_rev` (the desktop always does) gets *"changed since it was
  opened"* instead of overwriting a change it has not seen; the view then reloads and says so.
* An unreadable file is moved aside to `<name>.corrupt.<time>` by `state_io.read_json_state`; it is never overwritten,
  and the project list reports it.
* A JSON file in the folder that is not a project record is left untouched and listed as unreadable.
* A file with a newer schema (`prometheus.eng_project/2` or later) opens **read-only**; every change is refused.
* Before a record is saved under a newer schema than the one on disk, the old file is copied to
  `<id>.v<old>.bak.json`. No migration exists yet (there is only schema 1); the rule and its test are in place for the
  first one, so **no project migration can silently overwrite user data**.
* Projects cannot be deleted, only archived. Items referenced by others (a requirement cited by a decision, a revision
  with children or linked runs, an experiment cited by a decision) cannot be removed until the reference is.
* Reading and listing never write: the folder is created on the first save.
* Backups (`app/services/export.py`) include the projects folder automatically (it zips the data folder).

## Experiments and projects

* **Linking an existing experiment never edits its file** (tested byte for byte). The link lives in the project.
* Runs recorded *into* a project (Lab *Run & record* with a project selected, or the tool's `run` with `project_id`)
  carry two optional fields, `project` and `revision`, in their own record. This is additive within
  `prometheus.experiment/2`; older readers ignore unknown fields. Records written before P2 (including
  `prometheus.experiment/1`) are linkable and unchanged.
* The tool checks the project and revision *before* running, so a bad id leaves no orphan experiment.

## Requirement assessment

`assess(project, experiments)` is computed on request and never stored as a fact. For each requirement:

* **met / not met**: from the stored output of every linked experiment, converted from the record's output unit
  (`units.outputs`) to the criterion's unit with `eng.units`. Records without output units (older ones) use the model
  metadata's unit, and the evidence says so.
* **inconclusive**: the output is missing, not a finite number (e.g. `"inf"` fatigue life), the units are not
  comparable, the criterion names another model, or a linked record is missing.
* **no evidence** / **written evidence only** / **waived** / **withdrawn**.
* Each piece of evidence shows its validation class. A met verdict names the strongest class and, unless that is
  *hardware tested*, notes that it was met by model results, not a physical measurement.
* Evidence from a revision other than `current_revision`, and records whose file changed after linking, are flagged.

## Export

`project_export` (desktop *Export*) writes `<data>/engineering/project_exports/<id>-<time>/`:

* `<id>-export.json` (schema `prometheus.eng_project_export/1`): the full project (requirements, constraints,
  assumptions, decisions, revisions, risks, evidence, history), the assessment, the **full linked experiment records**
  (inputs, units, outputs, diagnostics, software block) with each file's SHA-256, linked reports with their current
  hashes and existence, missing experiments listed (not hidden), and the exporting software versions.
* `<id>-export.md`: a readable record of the same, including a provenance table (model and version, revision,
  validation class, input hash, Prometheus version and git commit, warning count).
* `<id>-data/`: copies of the experiments' attached data tables.

## Comparing revisions (P3)

Revisions tab → **Compare**: the selected revision against the one it came from (or, with no parent, every revision
that has a run). The `engineering_lab` tool does the same (`action: "compare"` with `project_id` and optional
`revisions`, or with `experiment_ids`). Implementation: `eng/compare.py`.

* Computed from stored experiment records only: **no model is run**. Each revision is represented by its latest linked
  run; older runs of the same revision are listed.
* Every run is named with its model, model version, validation class and assumptions; inputs (in SI, with the units
  the model used) and outputs (with their units from the record, or from the model metadata when an old record has
  none, said so) are shown side by side with the difference from the baseline.
* Not like for like is said plainly: different models, different model versions, different assumptions, or units that
  cannot be converted (`unit_problem`).
* Reproducible: `basis` lists each record's input hash and a hash of its stored outputs; `comparison_id` hashes the
  basis; `verify(comparison, store)` recomputes it and names any record that changed.
* Screenshots: `docs/screenshots/engineering/18-19`.

## Boundaries (deliberately not in P2)

* The assistant can read, assess, export and link through `engineering_lab`, but does **not** create requirements,
  decisions or other project facts. Since P4 it can *propose* them; a proposal stays pending until a person accepts it
  (`ENGINEERING_INTELLIGENCE.md`). Every history entry records its source.
* Revision comparison and catalogue unification were added in P3 (above, and `validation/CATALOGUE.md`).
* Nothing here powers or moves hardware, and no verdict here is a physical validation.

## Validation evidence

* `tests/test_eng_projects.py` (34 tests): persistence across a restart, stale-writer refusal, 12 concurrent writers,
  corrupt-file quarantine, foreign JSON left alone, newer schema read-only, backup before a schema change, ids never
  reused, removal kept in history, reference protection, superseding decisions, revisions, hardware-evidence rule,
  link leaves the experiment byte-identical, `/1` records linkable, project/revision on new runs, report containment,
  assessment against **independent references** (isentropic p₀/p at M = 2 = 1.8^3.5 in closed form; U.S. Standard
  Atmosphere 1976 table pressure at 11 km geopotential, 22 632 Pa, compared in kPa and psi, temperature in °C),
  incompatible units, non-finite and missing outputs, earlier-revision and changed-record flags, export contents and
  hashes, the tool actions (no orphan records on bad ids), the desktop view's dialogs and conflict reload, and that the
  Windows build bundles every `eng` module.
* `tests/test_desktop_app.py`: the real window opens the mode, records a run into a project from the Lab, and shows
  the assessment.
* Desktop self-test (`python -m app --self-test=…`): reports `eng_projects` (lists the user's projects read-only, then
  a full round trip in a temporary folder).
* Upgrade gate (`packaging/upgrade_gate.py`): seeds a project when the seeding release has `eng.projects` and verifies
  it after the upgrade (content, links, assessment); when an older release seeded the data, verifies the new code opens
  the store without creating or reporting anything.
* Screenshots: `docs/screenshots/engineering/10-14` (1440×900 and 1280×800, real window under Xvfb; the numbers are
  real model outputs).
