# Engineering intelligence (P4)

**Status (2026-12-28):** implemented and tested on Linux; no version bump and nothing published. It builds on P1 (model
registry with metadata and units), P2 (engineering projects) and P3 (one unit registry, one catalogue, reproducible
comparisons).

The rule throughout: **every number shown comes from executing a registered model** (`eng.registry.run`), and
**nothing the assistant suggests becomes a project fact until a person accepts it**.

## What it adds

| Capability | Where | Implementation |
|---|---|---|
| Parameter sweeps with a Pareto front | Lab → *Parameter sweep* model; tool `run` with `model: "parameter_sweep"` | `eng/studies.py` `parameter_sweep` |
| Sensitivity (one at a time, ranked) | Lab → *Sensitivity* | `eng/studies.py` `sensitivity` |
| Uncertainty through any model (GUM + Monte Carlo) | Lab → *Model uncertainty* | `eng/studies.py` `model_uncertainty` (uses `eng/uncertainty.py`) |
| Requirements-to-model suggestions | Projects → Requirements → *Suggest models*; tool `suggest` | `eng/advisor.py` `suggest_models` |
| Guided calculation workflows | The suggestion's *Open guided calculation in the Lab*; tool `guide` | `eng/advisor.py` `guide`, `app/ui/eng_lab.py` `open_for` |
| Assistant proposals that need confirmation | Projects → *Proposals* (Accept / Reject); tool `propose` | `eng/projects.py` `propose`, `accept_proposal`, `reject_proposal` |
| Decision records citing evidence | Decisions cite requirements, experiments **and saved comparisons** | `eng/projects.py` `save_comparison`, decision field `comparisons` |
| Evidence-backed technical report | Projects → *Export* (Markdown + JSON) | `eng/projects.py` `export`, `markdown`, `verify_comparisons` |

## Studies

The three studies are registered models (category *method*, version 1.0.0), so they are recorded as experiments,
re-run with `rerun` and compared with `eng.compare` like any other run (tested: a recorded sweep reproduces and two
sweeps compare, naming the changed nested input `base.I`).

* **Sweep:** one numeric input over listed values or a linear/log range (at most 200 points); chosen outputs per
  value; values the model refuses are listed with its reason, never dropped silently; an optional Pareto front over two
  or more outputs, each minimised or maximised.
* **Sensitivity:** central differences around the base point; the derivative (output unit per input unit) and the
  normalised sensitivity (% change of the output per 1 % change of the input), ranked.
* **Uncertainty:** standard uncertainty per input (in its declared unit) propagated to one output by first-order GUM
  and by Monte Carlo (100 to 5 000 samples, seeded, so the same seed gives the same numbers); the two standard
  uncertainties are reported side by side with their relative difference, and the desktop says to trust the Monte Carlo
  when they disagree by more than 10 %.
* Every study names the model, its version and its validation class (`model_validation`) beside the numbers, and states
  that the model's own assumptions apply. A study refuses another study as its model.
* A **time budget** (120 s, estimated from the first run) refuses an over-long study up front instead of freezing the
  caller.

## Suggestions and guided workflows

`suggest_models` is a deterministic look-up over the model metadata; no language model is involved and nothing is run.

* An output whose name is the requirement's acceptance output is the strongest match.
* An output whose unit has the acceptance unit's **physical dimension** is a match (a requirement in kPa can be judged
  by an output in Pa); a model with no output of the required dimension is not suggested.
* Shared words between the requirement and the model's title, outputs and inputs rank the rest.
* Deprecated models and studies are never suggested (studies appear as follow-up steps instead).
* Each suggestion says why it was made, with the model's version and validation class.

`guide(model, requirement)` lists the inputs with units, ranges and the catalogue's example values, then the steps:
set the inputs, run and record into the project revision, judge the requirement (when it has a measurable criterion,
saying when the model has no output of that name), sensitivity, uncertainty, trade study with a sweep, and record the
decision. In the desktop, *Open guided calculation in the Lab* selects the model with its example inputs, aims *Run &
record* at the project and its current revision, names the experiment after the requirement and shows the steps.

## Proposals: AI suggestions need a person

* The assistant's `engineering_lab` tool can **propose** a requirement, constraint, assumption, decision or risk. The
  proposal is validated exactly like the real item (so it can be accepted as is) but stored apart, in `proposals`, as
  *pending*. It is not assessed, not counted and not listed with the project's facts.
* A proposed decision is always stored as *proposed*, whatever status the proposal asked for.
* Only a person can accept or reject: the store refuses `accept_proposal` and `reject_proposal` from the source
  `assistant`, and refuses `add` from that source too (the tool has no accept action at all).
* Accepting creates the item with an `origin` record (proposal id, who proposed, who accepted, whether it was edited
  first) and marks the proposal *accepted* with the new item's id. Rejecting keeps the proposal and the reason. Both are
  in the project history.
* The desktop shows proposals on their own tab (with the pending count), each under an **ASSISTANT SUGGESTION** banner,
  with the assistant's reasoning labelled *AI text, not verified*.

## Decision records and saved comparisons

A comparison of revisions (P3) can be saved into the project (*Saved comparisons → Save last comparison*). What is
saved is what is needed to recompute it — the basis (each run's id, input hash and output hash) and the baseline — plus a
summary; the numbers stay in the experiment records. Only runs linked to the project can be saved. A decision can cite
saved comparisons (`comparisons: ["Q1"]`); a cited comparison cannot be removed. Each time a comparison is shown or
exported it is **verified** against the stored runs, and a changed run is named.

## The technical report

*Export* writes the JSON bundle and a Markdown report. P4 adds:

* a reading guide at the top: numbers come from model runs, with units, versions, validation classes and assumptions;
  assistant text appears only in its own section;
* **Results by experiment**: each linked run's model and version, validation class, revision, numeric outputs with the
  unit recorded for each, assumptions and warnings;
* **Saved comparisons** with their runs, like-for-like status, what changed and whether they still reproduce;
* decisions list the comparisons they cite with the verification result;
* **Assistant proposals (not project facts)**: pending, accepted (with the item they became) and rejected proposals; items
  accepted from a proposal are marked *(from proposal P…)* where they appear.

## Data and compatibility

* Project records stay schema `prometheus.eng_project/1`: `proposals` and `comparisons` are optional lists added only
  when used, and decisions gain an optional `comparisons` list. A P2/P3 record opens unchanged; old code reading a P4
  record ignores the new keys. No migration, no backup needed.
* The upgrade gate (on a copy of the seeded project) checks that a project written by the previous code accepts a
  proposal and exports the new report; the self-test runs a study, a suggestion and the proposal guard.

## Validation evidence

* `tests/test_eng_studies.py`: sweeps against closed-form isentropic relations; log and listed values; inputs given in
  other units; refused points listed; a Pareto set worked by hand; sensitivity against the exponents of
  P L³/(3 E I); uncertainty against first-order propagation for a product worked by hand (and Monte Carlo within 5 %);
  same seed, same result; refusals; the time budget; record, re-run and compare.
* `tests/test_eng_intelligence.py`: suggestions (acceptance output first, dimension filter, words alone, no deprecated
  models or studies, pinned model); the guide; proposals (pending is not a fact, the assistant cannot confirm or add,
  reject with reason, edit before accepting, a proposed decision stays proposed, old records); saved comparisons (save,
  cite, protect, verify, a changed run is caught, only linked runs); the report (sections, markers, pending proposals kept
  out of the risks, numbers equal to the stored outputs); the tool actions; the desktop proposals tab, suggestions and the
  guided Lab link, saved comparisons; the Lab's study and guide rendering.
* Screenshots: `docs/screenshots/engineering/20-27` (1440×900 and 1280×800, real window under Xvfb; every number is a
  real model output).

## Limits

* Suggestions are catalogue matching, not understanding: a requirement whose words and units match no model output
  gets weak or no suggestions. They are offered as options, never applied.
* Sensitivity is local and one input at a time; interactions are not captured.
* Uncertainty propagates only the stated input uncertainties; model-form error is not estimated.
* A sweep samples the given values; it does not search for an optimum between them (the optimisation models do that).
* Nothing here is a physical measurement or powers hardware; no result is hardware-validated (P5 is hardware safety and
  has not started).
