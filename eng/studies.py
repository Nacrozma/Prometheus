"""Studies over any registered model (P4): parameter sweeps with a Pareto front, sensitivity, and uncertainty.

Every number a study reports comes from executing the registered model (`registry.run`) with the stated inputs; a
study only arranges, differences and samples those runs. The studies are registered models themselves
(`parameter_sweep`, `sensitivity`, `model_uncertainty`), so a study can be recorded as an experiment, re-run and compared
like any other run.

    parameter_sweep    one input varied over listed values (or a linear/log range); chosen outputs per value; optional
                       Pareto front over two or more outputs (each minimised or maximised)
    sensitivity        one-at-a-time central differences around a base point: dy/dx and the normalised sensitivity
                       (elasticity) (dy/y)/(dx/x) for each chosen input and output, ranked
    model_uncertainty  GUM first-order propagation and a Monte Carlo through the model, for one output, with each
                       input's standard uncertainty; the two methods are reported side by side

Inputs that the model reads in other units can be given as {"value", "unit"} in `base`, like a normal run; varied
values, steps and uncertainties are in the unit the model declares for that parameter (shown in its metadata).
"""
import math
from typing import Any, Dict, List, Optional, Sequence, Tuple

from . import EngError

MAX_POINTS = 200
MAX_SAMPLES = 5000
TIME_BUDGET_S = 120.0   # a study refuses up front when its estimated run time is longer (it blocks the caller)


def _registry():
    from . import registry   # imported lazily: the registry registers these studies
    return registry


def _model(model: Any) -> str:
    reg = _registry()
    name = str(model or "")
    if name not in reg.MODELS:
        raise EngError(f"unknown model '{name}'")
    if name in ("parameter_sweep", "sensitivity", "model_uncertainty"):
        raise EngError("a study runs a model, not another study")
    return name


def _base(base: Any) -> dict:
    if base is None:
        return {}
    if not isinstance(base, dict):
        raise EngError("base must be an object of the model's inputs")
    return dict(base)


def _number_at(results: Any, path: str) -> Optional[float]:
    cur = results
    for part in path.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return None
        cur = cur[part]
    return float(cur) if isinstance(cur, (int, float)) and not isinstance(cur, bool) and math.isfinite(cur) else None


def _run(model: str, params: dict) -> dict:
    out = _registry().run(model, **params)
    if out.get("status") != "success":
        raise EngError(out.get("message", "the model failed"))
    return out


def _budget(name: str, centre_seconds: float, runs: int) -> None:
    est = centre_seconds * runs
    if est > TIME_BUDGET_S:
        raise EngError(f"this study needs {runs} runs of {name} (about {est:.0f} s at {centre_seconds:.2f} s each), more than the "
                       f"{TIME_BUDGET_S:.0f} s budget: use fewer points or samples")


def _timed_run(model: str, params: dict) -> Tuple[dict, float]:
    import time
    t = time.perf_counter()
    out = _run(model, params)
    return out, time.perf_counter() - t


def _outputs(model: str, outputs: Any, results: dict) -> List[str]:
    if outputs:
        if not isinstance(outputs, (list, tuple)) or not all(isinstance(o, str) for o in outputs):
            raise EngError("outputs must be a list of output names")
        missing = [o for o in outputs if _number_at(results, o) is None]
        if missing:
            raise EngError(f"not a numeric output of {model}: {', '.join(missing)}")
        return list(outputs)
    return [k for k, v in results.items() if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)][:12]


def _units(model: str, base: Optional[dict] = None) -> Tuple[Dict[str, Optional[str]], Dict[str, Optional[str]]]:
    spec = _registry().SPECS[model]
    return {p.name: p.unit_for(base or {}, spec.defaults) for p in spec.params}, {o.name: o.unit for o in spec.outputs}


def _values(values: Any, start: Any, stop: Any, points: Any, scale: str) -> List[float]:
    if values is not None:
        if not isinstance(values, (list, tuple)) or not values:
            raise EngError("values must be a non-empty list of numbers")
        vals = []
        for v in values:
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
                raise EngError("values must be finite numbers")
            vals.append(float(v))
    else:
        if start is None or stop is None:
            raise EngError("give values, or start, stop and points")
        n = int(points or 11)
        if n < 2:
            raise EngError("points must be at least 2")
        a, b = float(start), float(stop)
        if scale == "log":
            if a <= 0 or b <= 0:
                raise EngError("a log sweep needs positive start and stop")
            vals = [a * (b / a) ** (i / (n - 1)) for i in range(n)]
        elif scale == "linear":
            vals = [a + (b - a) * i / (n - 1) for i in range(n)]
        else:
            raise EngError("scale must be linear or log")
    if len(vals) > MAX_POINTS:
        raise EngError(f"at most {MAX_POINTS} points per sweep")
    return vals


def pareto_nd(rows: List[dict], objectives: Sequence[Tuple[str, str]]) -> List[dict]:
    """Rows not dominated on every objective ((name, 'min' | 'max')); rows missing a value are left out."""
    sign = {"min": 1.0, "max": -1.0}
    keyed = []
    for r in rows:
        vals = []
        for name, sense in objectives:
            v = r.get("outputs", {}).get(name)
            if v is None:
                break
            vals.append(sign[sense] * v)
        else:
            keyed.append((r, vals))
    front = []
    for r, v in keyed:
        dominated = any(all(o <= s for o, s in zip(w, v)) and any(o < s for o, s in zip(w, v)) for _r, w in keyed if _r is not r)
        if not dominated:
            front.append(r)
    return front


def parameter_sweep(model: str, parameter: str, values: Optional[Sequence[float]] = None, start: Optional[float] = None,
                    stop: Optional[float] = None, points: int = 11, scale: str = "linear", base: Optional[dict] = None,
                    outputs: Optional[Sequence[str]] = None, pareto: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    name, base = _model(model), _base(base)
    spec = _registry().SPECS[name]
    p = spec.param(str(parameter))
    if p is None or p.kind not in ("number", "integer"):
        raise EngError(f"'{parameter}' is not a numeric parameter of {name}")
    vals = _values(values, start, stop, points, str(scale))
    in_units, out_units = _units(name, base)
    rows, failures, outs, version = [], [], None, spec.version
    import time
    for i, v in enumerate(vals):
        t0 = time.perf_counter()
        params = dict(base)
        params[p.name] = int(round(v)) if p.kind == "integer" else v
        out = _registry().run(name, **params)
        if out.get("status") != "success":
            failures.append({"value": v, "code": out.get("code"), "message": str(out.get("message", ""))[:300]})
            continue
        if outs is None:
            outs = _outputs(name, outputs, out["results"])
        rows.append({"value": v, "outputs": {o: _number_at(out["results"], o) for o in outs},
                     "warnings": len(out.get("warnings") or [])})
        if i == 0:
            _budget(name, time.perf_counter() - t0, len(vals))
    if not rows:
        raise EngError(f"no point of the sweep ran: {failures[0]['message'] if failures else 'no values'}")
    front, objectives = None, None
    if pareto:
        if not isinstance(pareto, dict) or len(pareto) < 2 or any(s not in ("min", "max") for s in pareto.values()):
            raise EngError("pareto must name two or more outputs, each 'min' or 'max'")
        bad = [o for o in pareto if o not in outs]
        if bad:
            raise EngError(f"pareto outputs must be among the swept outputs: {', '.join(bad)}")
        objectives = list(pareto.items())
        front = [r["value"] for r in pareto_nd(rows, objectives)]
    unit = in_units.get(p.name)
    series = {o: {"x": [r["value"] for r in rows if r["outputs"][o] is not None], "y": [r["outputs"][o] for r in rows if r["outputs"][o] is not None],
                  "xlabel": f"{p.name} [{unit}]" if unit and unit not in ("-", "1") else p.name,
                  "ylabel": f"{o} [{out_units.get(o.split('.')[0])}]" if out_units.get(o.split(".")[0]) not in (None, "-", "1") else o}
              for o in outs}
    return {"results": {"model": name, "model_version": version, "model_validation": spec.validation, "parameter": p.name, "parameter_unit": unit,
                        "points": len(vals), "evaluated": len(rows), "failed": failures,
                        "outputs": {o: out_units.get(o.split(".")[0]) for o in outs},
                        "table": rows, "pareto_objectives": objectives, "pareto_front": front},
            "series": series,
            "assumptions": [f"every point is a run of {name} v{version}; its own assumptions apply",
                            f"only {p.name} varies; every other input is held at the base value"]}


def sensitivity(model: str, base: Optional[dict] = None, parameters: Optional[Sequence[str]] = None,
                outputs: Optional[Sequence[str]] = None, rel_step: float = 1e-3) -> Dict[str, Any]:
    name, base = _model(model), _base(base)
    spec = _registry().SPECS[name]
    h_rel = float(rel_step)
    if not 1e-8 <= h_rel <= 0.1:
        raise EngError("rel_step must be between 1e-8 and 0.1")
    centre, secs = _timed_run(name, base)
    si = centre.get("inputs_si") or {}
    outs = _outputs(name, outputs, centre["results"])
    numeric = [q.name for q in spec.params if q.kind == "number" and isinstance(si.get(q.name, q.default), (int, float))
               and not isinstance(si.get(q.name, q.default), bool)]
    params = list(parameters) if parameters else numeric
    bad = [q for q in params if q not in numeric]
    if bad:
        raise EngError(f"not a numeric parameter of {name} with a value: {', '.join(bad)}")
    _budget(name, secs, 1 + 2 * len(params))
    in_units, out_units = _units(name, base)
    y0 = {o: _number_at(centre["results"], o) for o in outs}
    rows = []
    for q in params:
        x0 = float(si.get(q, spec.param(q).default))
        h = h_rel * abs(x0) if x0 != 0 else h_rel
        hi = _run(name, {**base, q: x0 + h})
        lo = _run(name, {**base, q: x0 - h})
        for o in outs:
            a, b = _number_at(hi["results"], o), _number_at(lo["results"], o)
            if a is None or b is None or y0[o] is None:
                continue
            d = (a - b) / (2 * h)
            rows.append({"parameter": q, "output": o, "x": x0, "parameter_unit": in_units.get(q), "y": y0[o],
                         "output_unit": out_units.get(o.split(".")[0]), "derivative": d,
                         "normalised": d * x0 / y0[o] if y0[o] not in (0, None) and x0 != 0 else None})
    rows.sort(key=lambda r: -abs(r["normalised"]) if r["normalised"] is not None else 0.0)
    return {"results": {"model": name, "model_version": spec.version, "model_validation": spec.validation, "base_outputs": y0, "rel_step": h_rel,
                        "method": "central differences, one input at a time", "sensitivities": rows,
                        "runs": 1 + 2 * len(params)},
            "assumptions": ["local (linear) sensitivity at the base point; not valid far from it",
                            f"every value is a run of {name} v{spec.version}"]}


def model_uncertainty(model: str, output: str, uncertainties: Dict[str, float], base: Optional[dict] = None,
                      samples: int = 2000, seed: int = 0, distribution: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    from . import uncertainty as unc

    name, base = _model(model), _base(base)
    spec = _registry().SPECS[name]
    if not isinstance(uncertainties, dict) or not uncertainties:
        raise EngError("uncertainties must give a standard uncertainty for at least one input")
    n = int(samples)
    if not 100 <= n <= MAX_SAMPLES:
        raise EngError(f"samples must be between 100 and {MAX_SAMPLES}")
    centre, secs = _timed_run(name, base)
    _budget(name, secs, n + 1 + 2 * len(uncertainties))
    if _number_at(centre["results"], str(output)) is None:
        raise EngError(f"'{output}' is not a numeric output of {name}")
    si = centre.get("inputs_si") or {}
    x = {}
    for q, u in uncertainties.items():
        p = spec.param(q)
        if p is None or p.kind != "number":
            raise EngError(f"'{q}' is not a numeric parameter of {name}")
        if isinstance(u, bool) or not isinstance(u, (int, float)) or not math.isfinite(u) or u < 0:
            raise EngError(f"the uncertainty of '{q}' must be a finite number ≥ 0")
        v = si.get(q, p.default)
        if not isinstance(v, (int, float)) or isinstance(v, bool):
            raise EngError(f"'{q}' needs a value in base to vary around")
        x[q] = float(v)

    def f(**vals) -> float:
        y = _number_at(_run(name, {**base, **vals})["results"], str(output))
        if y is None:
            raise EngError("the output was not a finite number")
        return y
    lin = unc.propagate_linear(f, x, {k: float(v) for k, v in uncertainties.items()})
    mc = unc.monte_carlo(f, x, {k: float(v) for k, v in uncertainties.items()}, n=n, seed=int(seed), distribution=distribution)
    in_units, out_units = _units(name, base)
    return {"results": {"model": name, "model_version": spec.version, "model_validation": spec.validation, "output": str(output), "output_unit": out_units.get(str(output).split(".")[0]),
                        "inputs": {k: {"value": x[k], "standard_uncertainty": float(uncertainties[k]), "unit": in_units.get(k)} for k in x},
                        "linear": lin, "monte_carlo": mc,
                        "agreement": abs(mc["std"] - lin["u_y"]) / lin["u_y"] if lin["u_y"] else None},
            "assumptions": ["uncorrelated inputs", "normal input distributions unless stated", "the model's own assumptions apply",
                            "first-order (linear) propagation is reliable only when the Monte Carlo agrees with it"]}
