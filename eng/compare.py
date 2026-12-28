"""Reproducible comparisons of stored engineering runs (P3).

A comparison is computed only from experiment records already on disk: no model is run and nothing is estimated. It
puts the runs side by side and says, for each one, which model and model version produced it, the units of every input
and output, and the assumptions it made, and it says plainly when runs are not like for like (different models,
different model versions, different assumptions, units that cannot be converted).

    compare_records(records, baseline=0)          a comparison of experiment records (dicts)
    compare_experiments(store, ids, baseline=0)   the same, reading the records from an ExperimentStore
    compare_revisions(project, store, revisions)  one run per project revision (the latest linked run of each)
    verify(comparison, store)                     recompute it from the stored runs and confirm it is identical
    markdown(comparison)                          the comparison as a readable table

Reproducibility: `basis` lists every record used with its input hash and a hash of its stored outputs, and
`comparison_id` is a hash of the basis and the options. The same stored runs always give the same comparison; if a
record changes, `verify` says which.
"""
import hashlib
import json
import math
from typing import Any, Dict, Iterable, List, Optional

from . import EngError
from .experiments import LEGACY_MODEL_VERSION

SCHEMA = "prometheus.comparison/1"
MAX_RUNS = 12
MAX_ROWS = 400


def _hash(obj: Any) -> str:
    return hashlib.sha256(json.dumps(obj, sort_keys=True, default=str, allow_nan=True).encode("utf-8")).hexdigest()


def _is_num(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _scalars(d: Any, prefix: str = "") -> Dict[str, Any]:
    """Flatten nested dicts to path -> scalar (numbers and short text); lists are left out (series, candidate tables)."""
    out: Dict[str, Any] = {}
    if isinstance(d, dict):
        for k, v in d.items():
            path = f"{prefix}{k}"
            if isinstance(v, dict):
                out.update(_scalars(v, path + "."))
            elif isinstance(v, bool) or isinstance(v, (int, float)) or (isinstance(v, str) and len(v) <= 80):
                out[path] = v
    return out


def _model_version(rec: dict) -> Optional[str]:
    if rec.get("model_version"):
        return rec["model_version"]
    if (rec.get("software") or {}).get("eng_model_version") == "1.0.0" and rec.get("model"):
        return LEGACY_MODEL_VERSION
    return None


def _unit_of(rec: dict, section: str, path: str) -> Optional[str]:
    top = path.split(".")[0]
    return ((rec.get("units") or {}).get(section) or {}).get(top)


def _metadata_unit(model: str, section: str, path: str) -> Optional[str]:
    try:
        from .metadata import SPECS
    except ImportError:          # pragma: no cover
        return None
    spec = SPECS.get(model or "")
    if not spec:
        return None
    top = path.split(".")[0]
    if section == "outputs":
        o = next((o for o in spec.outputs if o.name == top), None)
        return o.unit if o else None
    p = spec.param(top)
    return p.unit if p else None


def _row(name: str, section: str, recs: List[dict], values: List[Any], base: int, notes: List[str]) -> dict:
    """One compared quantity: each run's value in the baseline run's unit, with the difference from the baseline."""
    from . import units as U

    units = []
    for rec in recs:
        u = _unit_of(rec, section, name)
        src = "record"
        if u is None and _is_num(values[recs.index(rec)]):
            u = _metadata_unit(rec.get("model"), section, name)
            src = "model metadata" if u else None
        units.append((u, src))
    base_unit = units[base][0]
    cells = []
    for i, (v, (u, src)) in enumerate(zip(values, units)):
        cell: Dict[str, Any] = {"value": v, "unit": u}
        if src and src != "record":
            cell["unit_source"] = src
        if _is_num(v) and u and base_unit and u != base_unit and u not in ("-", "1"):
            try:
                cell["value_in_baseline_unit"] = U.convert(float(v), u, base_unit)
            except U.UnitError as e:
                cell["unit_problem"] = str(e)
                notes.append(f"{name}: run {i + 1} is in {u}, which cannot be compared with {base_unit} ({e.code})")
        cells.append(cell)
    bv = cells[base].get("value")
    for i, c in enumerate(cells):
        v = c.get("value_in_baseline_unit", c.get("value"))
        if i == base or "unit_problem" in c:
            continue
        if _is_num(v) and _is_num(bv):
            c["difference"] = v - bv
            if bv != 0:
                c["relative_difference"] = (v - bv) / abs(bv)
        elif v != bv:
            c["differs"] = True
    same = all(c.get("difference", 0) == 0 and not c.get("differs") and "unit_problem" not in c for i, c in enumerate(cells) if i != base)
    return {"name": name, "unit": base_unit, "runs": cells, "same": same}


def compare_records(records: List[dict], baseline: int = 0, include_same: bool = True) -> Dict[str, Any]:
    """Compare experiment records (as stored). `baseline` is the index of the run the others are measured against."""
    recs = [r for r in records if isinstance(r, dict)]
    if len(recs) < 2:
        raise EngError("a comparison needs at least two runs")
    if len(recs) > MAX_RUNS:
        raise EngError(f"compare at most {MAX_RUNS} runs at once")
    if not isinstance(baseline, int) or isinstance(baseline, bool) or not 0 <= baseline < len(recs):
        raise EngError(f"baseline must be a run number from 0 to {len(recs) - 1}")
    notes: List[str] = []
    runs = []
    for r in recs:
        runs.append({"id": r.get("id"), "title": r.get("title"), "model": r.get("model") or None, "model_version": _model_version(r),
                     "schema": r.get("schema"), "created_at": r.get("created_at"), "validation_status": r.get("validation_status"),
                     "project": r.get("project"), "revision": r.get("revision"), "input_hash": r.get("input_hash"),
                     "assumptions": list(r.get("assumptions") or []), "units": r.get("units") or {},
                     "software": r.get("software") or {}})
    models = {x["model"] for x in runs}
    versions = {(x["model"], x["model_version"]) for x in runs}
    if len(models) > 1:
        notes.append("the runs use different models (" + ", ".join(sorted(str(m) for m in models)) + "): values with the same name "
                     "may not mean the same thing")
    elif len(versions) > 1:
        notes.append("the runs were made with different versions of " + str(next(iter(models))) + " ("
                     + ", ".join(sorted(str(v) for _m, v in versions)) + "): differences may come from the model, not the inputs")
    for x in runs:
        if not x["units"]:
            notes.append(f"{x['id']} has no unit record (written before schema 2): units are taken from the model metadata")
        if x["model_version"] is None and x["model"]:
            notes.append(f"{x['id']} does not say which model version produced it")
    common = set(runs[0]["assumptions"]).intersection(*[set(x["assumptions"]) for x in runs[1:]])
    differing = [{"id": x["id"], "only_here": [a for a in x["assumptions"] if a not in common]} for x in runs]
    if any(d["only_here"] for d in differing):
        notes.append("the runs do not share all their assumptions")

    def table(section: str, getter) -> List[dict]:
        per = [getter(r) for r in recs]
        names = list(dict.fromkeys(k for p in per for k in p))[:MAX_ROWS]
        rows = []
        for n in names:
            row = _row(n, section, recs, [p.get(n) for p in per], baseline, notes)
            if include_same or not row["same"]:
                rows.append(row)
        return rows

    inputs = table("inputs", lambda r: _scalars(r.get("inputs_si") or r.get("inputs") or {}))
    outputs = table("outputs", lambda r: _scalars(r.get("outputs") or {}))
    basis = [{"id": r.get("id"), "input_hash": r.get("input_hash"), "outputs_sha256": _hash(r.get("outputs") or {}),
              "model": r.get("model") or None, "model_version": _model_version(r)} for r in recs]
    cmp = {"schema": SCHEMA, "source": "stored experiment records; no model was run for this comparison",
           "baseline": baseline, "runs": runs, "basis": basis,
           "comparable": len(models) == 1 and len(versions) == 1 and not any(d["only_here"] for d in differing)
           and not any("unit_problem" in c for row in outputs for c in row["runs"]),
           "assumptions": {"common": sorted(common), "per_run": differing},
           "inputs": inputs, "outputs": outputs, "notes": list(dict.fromkeys(notes)),
           "changed_inputs": [r["name"] for r in inputs if not r["same"]],
           "changed_outputs": [r["name"] for r in outputs if not r["same"]]}
    cmp["comparison_id"] = _hash({"basis": basis, "baseline": baseline, "include_same": include_same, "schema": SCHEMA})
    return cmp


def compare_experiments(store, ids: Iterable[str], baseline: int = 0, include_same: bool = True) -> Dict[str, Any]:
    ids = [str(i) for i in (ids or [])]
    if len(set(ids)) != len(ids):
        raise EngError("each run can appear once in a comparison")
    return compare_records([store.get(i) for i in ids], baseline, include_same)


def revision_runs(project: dict, store, revisions: Optional[List[str]] = None) -> List[dict]:
    """For each revision (all, in order, by default): its parameters and the latest run linked to it."""
    revs = project.get("revisions") or []
    wanted = list(revisions) if revisions else [r["id"] for r in revs]
    out = []
    for rid in wanted:
        rev = next((r for r in revs if r["id"] == rid), None)
        if rev is None:
            raise EngError(f"no revision {rid} in project {project.get('id')}")
        links = [x for x in project.get("experiments") or [] if x.get("revision") == rid]
        recs = []
        for link in links:
            try:
                recs.append(store.get(link["id"]))
            except EngError:
                continue
        recs.sort(key=lambda r: str(r.get("created_at") or ""))
        out.append({"revision": rid, "name": rev.get("name"), "parameters": rev.get("parameters") or {},
                    "runs": [r.get("id") for r in recs], "latest": recs[-1] if recs else None})
    return out


def compare_revisions(project: dict, store, revisions: Optional[List[str]] = None, baseline: int = 0, include_same: bool = True) -> Dict[str, Any]:
    """Compare project revisions through the runs linked to them (the latest run of each revision)."""
    rr = revision_runs(project, store, revisions)
    missing = [r["revision"] for r in rr if r["latest"] is None]
    if missing:
        raise EngError("these revisions have no linked run to compare: " + ", ".join(missing)
                       + ". Run the model for each revision in the Engineering lab (with the revision selected) first.")
    cmp = compare_records([r["latest"] for r in rr], baseline, include_same)
    names = list(dict.fromkeys(k for r in rr for k in _scalars(r["parameters"])))
    params = [{"name": n, "values": [_scalars(r["parameters"]).get(n) for r in rr]} for n in names]
    cmp["project"] = {"id": project.get("id"), "title": project.get("title")}
    cmp["revisions"] = [{"id": r["revision"], "name": r["name"], "run": r["latest"].get("id"), "other_runs": r["runs"][:-1]} for r in rr]
    cmp["revision_parameters"] = params
    cmp["comparison_id"] = _hash({"id": cmp["comparison_id"], "revisions": cmp["revisions"], "parameters": params})
    return cmp


def verify(comparison: dict, store) -> Dict[str, Any]:
    """Recompute a comparison from the stored runs it names and report whether it is identical."""
    changed = []
    recs = []
    for b in comparison.get("basis") or []:
        try:
            rec = store.get(b["id"])
        except EngError as e:
            return {"reproduced": False, "message": str(e)}
        recs.append(rec)
        if rec.get("input_hash") != b.get("input_hash") or _hash(rec.get("outputs") or {}) != b.get("outputs_sha256"):
            changed.append(b["id"])
    again = compare_records(recs, comparison.get("baseline", 0))
    same_id = again["basis"] == comparison.get("basis")
    return {"reproduced": not changed and same_id, "changed_records": changed,
            "message": "the comparison is reproduced exactly from the stored runs" if not changed and same_id
            else "stored runs changed since the comparison was made: " + ", ".join(changed)}


def _fmt(v: Any) -> str:
    if isinstance(v, float):
        return f"{v:.6g}"
    return "" if v is None else str(v)


def markdown(cmp: dict) -> str:
    """The comparison as Markdown: runs (model, version, validation), notes, then inputs and outputs that differ."""
    e = lambda s: str(s if s is not None else "").replace("|", "\\|").replace("\n", " ")  # noqa: E731
    runs = cmp["runs"]
    lines = [f"Comparison `{cmp['comparison_id'][:12]}` — {cmp['source']}.", ""]
    lines += ["| Run | Experiment | Model | Version | Validation |", "|---|---|---|---|---|"]
    labels = [r.get("name") for r in cmp.get("revisions", [])] or [None] * len(runs)
    for i, r in enumerate(runs):
        tag = " (baseline)" if i == cmp["baseline"] else ""
        lines.append(f"| {i + 1}{tag} {e(labels[i] or '')} | {e(r['id'])} | {e(r['model'])} | {e(r['model_version'])} | {e(r['validation_status'])} |")
    if cmp["notes"]:
        lines += ["", "**Not like for like:**" if not cmp["comparable"] else "**Notes:**"] + [f"* {e(n)}" for n in cmp["notes"]]
    for title, rows in (("Inputs that differ", [r for r in cmp["inputs"] if not r["same"]]),
                        ("Outputs", [r for r in cmp["outputs"] if _is_num(r["runs"][cmp["baseline"]].get("value"))])):
        if not rows:
            continue
        lines += ["", f"### {title}", "", "| Quantity | Unit | " + " | ".join(f"Run {i + 1}" for i in range(len(runs))) + " |",
                  "|---|---|" + "---|" * len(runs)]
        for row in rows[:60]:
            cells = []
            for i, c in enumerate(row["runs"]):
                v = c.get("value_in_baseline_unit", c.get("value"))
                s = _fmt(v)
                if "relative_difference" in c:
                    s += f" ({c['relative_difference'] * 100:+.2f} %)"
                elif "unit_problem" in c:
                    s += " (unit not comparable)"
                cells.append(e(s))
            lines.append(f"| {e(row['name'])} | {e(row['unit'] or '')} | " + " | ".join(cells) + " |")
    common = cmp["assumptions"]["common"]
    if common:
        lines += ["", "Assumptions shared by every run: " + "; ".join(e(a) for a in common[:10]) + "."]
    for d in cmp["assumptions"]["per_run"]:
        if d["only_here"]:
            lines.append(f"* Only in {e(d['id'])}: " + "; ".join(e(a) for a in d["only_here"][:8]))
    return "\n".join(lines) + "\n"
