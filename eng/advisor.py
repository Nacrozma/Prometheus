"""Requirements-to-model suggestions and guided calculation workflows (P4). Deterministic: no language model.

`suggest_models` reads a requirement (its text and, when it has one, its measurable acceptance criterion) and ranks the
registered models that could produce the quantity it constrains:

* an output whose name is the acceptance output is the strongest match;
* an output whose unit has the acceptance unit's physical dimension is a match (a requirement in kN can be judged by
  any output in N); an incompatible dimension excludes the output;
* shared words between the requirement and the model's title, outputs and parameters rank the rest.

Every suggestion says why it was made and is only a suggestion: nothing is run or recorded. `guide` turns a model (and
optionally a requirement) into the steps of a calculation: the inputs it needs with their units and ranges, an example
input set from the catalogue, how to record the run into a project revision, how the requirement will be judged, and the
studies that can follow (sensitivity, uncertainty, sweep).
"""
import re
from typing import Any, Dict, List, Optional

from . import EngError

_STOP = set("""a an and are as at be by can for from has have in is it its must not of on or should shall that the this to
under with without within than less more least most when where which will would each per any all into over use used using
value values system design model max min maximum minimum peak total""".split())
_SKIP_CATEGORIES = ("method",)   # studies and propagation run other models; they are offered as follow-up steps instead


def _words(text: str) -> set:
    out = set()
    for w in re.findall(r"[a-z][a-z0-9]+", str(text or "").lower().replace("_", " ")):
        if len(w) >= 3 and w not in _STOP:
            out.add(w[:-1] if w.endswith("s") and len(w) > 4 else w)
    return out


def _registry():
    from . import registry
    return registry


def _dimension(unit: Optional[str]):
    from . import units as U
    if not unit or unit in ("-", "1"):
        return None
    try:
        return U.parse(unit).dim
    except U.UnitError:
        return None


def suggest_models(text: str = "", acceptance: Optional[dict] = None, limit: int = 5) -> List[Dict[str, Any]]:
    """Ranked model suggestions for a requirement. Each: model, title, category, version, validation, score, reasons,
    outputs (the matching outputs with units)."""
    from . import units as U

    reg = _registry()
    acc = acceptance or {}
    want_out = str(acc.get("output") or "").split(".")[0].split("[")[0]
    want_unit = acc.get("unit")
    want_dim = _dimension(want_unit)
    pinned = acc.get("model")
    words = _words(text) | _words(want_out)
    if not words and not want_out and not pinned:
        raise EngError("describe the requirement, or give it a measurable acceptance criterion, to get suggestions")
    found = []
    for name, spec in reg.SPECS.items():
        if spec.deprecated or spec.category in _SKIP_CATEGORIES:
            continue
        score, reasons, outs = 0.0, [], []
        for o in spec.outputs:
            name_match = bool(want_out) and o.name == want_out
            dim_match = want_dim is not None and _dimension(o.unit) == want_dim
            dim_clash = want_dim is not None and _dimension(o.unit) is not None and not dim_match
            if name_match and not dim_clash:
                score += 10
                reasons.append(f"output {o.name} is the quantity the acceptance criterion names")
                outs.append(o)
            elif dim_match:
                ow = _words(o.name) | _words(o.description)
                shared = words & ow
                score += 2 + len(shared)
                outs.append(o)
                if shared:
                    reasons.append(f"output {o.name} [{o.unit}] has the requirement's dimension ({U.dimension_name(want_dim)}) "
                                   f"and matches '{', '.join(sorted(shared))}'")
        if want_dim is not None and not outs and not (pinned == name):
            continue   # cannot produce a quantity of the required dimension
        mw = _words(spec.title) | _words(name) | {w for o in spec.outputs for w in _words(o.name) | _words(o.description)}
        pw = {w for p in spec.params for w in _words(p.name) | _words(p.description)}
        shared_m, shared_p = words & mw, (words & pw) - mw
        if shared_m:
            score += 1.5 * len(shared_m)
            reasons.append(f"the model covers '{', '.join(sorted(shared_m))}'")
        if shared_p:
            score += 0.5 * len(shared_p)
            reasons.append(f"its inputs include '{', '.join(sorted(shared_p))}'")
        if pinned == name:
            score += 20
            reasons.insert(0, "the requirement names this model")
        if outs and want_dim is not None and not any("dimension" in r or "names" in r for r in reasons):
            reasons.append(f"it has outputs of the requirement's dimension, {U.dimension_name(want_dim)}: "
                           f"{', '.join(o.name for o in outs[:3])}")
        if score <= 0:
            continue
        found.append({"model": name, "title": spec.title, "category": spec.category, "version": spec.version,
                      "validation": spec.validation, "score": round(score, 2), "reasons": list(dict.fromkeys(reasons)),
                      "outputs": [{"name": o.name, "unit": o.unit, "description": o.description} for o in outs[:6]]})
    found.sort(key=lambda s: (-s["score"], s["model"]))
    return found[:max(1, int(limit))]


def guide(model: str, requirement: Optional[dict] = None) -> Dict[str, Any]:
    """The steps of a guided calculation with `model`, optionally aimed at one project requirement."""
    reg = _registry()
    spec = reg.SPECS.get(str(model))
    if spec is None:
        raise EngError(f"unknown model '{model}'")
    example = reg.EXAMPLES.get(spec.id, {})
    inputs = []
    for p in spec.params:
        inputs.append({"name": p.name, "description": p.description, "unit": p.unit, "kind": p.kind, "required": p.required,
                       "default": p.default, "range": list(p.range) if p.range else None,
                       "choices": list(p.choices) if p.choices else None, "example": example.get(p.name)})
    acc = (requirement or {}).get("acceptance") or None
    target = None
    if acc:
        out = next((o for o in spec.outputs if o.name == str(acc["output"]).split(".")[0].split("[")[0]), None)
        target = {"output": acc["output"], "comparator": acc["comparator"], "target": acc["target"], "unit": acc["unit"],
                  "model_output_unit": out.unit if out else None, "produced_by_model": out is not None}
    steps = [
        {"step": "inputs", "title": "Set the inputs",
         "text": f"{len([i for i in inputs if i['required']])} required, {len(inputs)} in all. Numbers are read in the units "
                 "listed; write {\"value\": 30, \"unit\": \"km\"} to give another unit. The example is a valid starting point."},
        {"step": "run", "title": "Run and record",
         "text": "Run the model in the Engineering Lab with 'Run & record', choosing the project and its revision, so the run "
                 "is stored with its inputs, units, model version and validation class."},
    ]
    if target:
        steps.append({"step": "assess", "title": "Judge the requirement",
                      "text": (f"The requirement is judged on {target['output']} {target['comparator']} {target['target']:g} "
                               f"{target['unit']} from the stored run" + ("" if target["produced_by_model"] else
                               " — this model has no output of that name, so link the run as evidence instead") + ".")})
    steps += [
        {"step": "sensitivity", "title": "Find what matters",
         "text": "Run 'sensitivity' on this model to rank which inputs move the result most around your design point."},
        {"step": "uncertainty", "title": "Bound the result",
         "text": "Run 'model_uncertainty' with the standard uncertainty of each input you are unsure of; it reports a "
                 "first-order and a Monte Carlo spread side by side."},
        {"step": "trade", "title": "Explore alternatives",
         "text": "Run 'parameter_sweep' on the input you can choose, with a Pareto front if two outputs pull against each other; "
                 "record each alternative as a revision and compare them."},
        {"step": "decide", "title": "Record the decision",
         "text": "Record the decision with its rationale, citing the runs and the saved comparison it rests on."},
    ]
    return {"model": spec.id, "title": spec.title, "version": spec.version, "validation": spec.validation,
            "assumptions": list(spec.assumptions), "limitations": list(spec.limitations), "inputs": inputs,
            "example": example, "outputs": [{"name": o.name, "unit": o.unit, "description": o.description} for o in spec.outputs],
            "target": target, "steps": steps}
