"""Runnable engineering models with plain parameters and JSON-safe results.

One entry per model: a function taking keyword parameters (numbers, strings, lists, dicts: what a tool call or a form
supplies), returning {"results": ..., "formula"/"assumptions": ..., "series": {name: {"x": [...], "y": [...], ...}}}.
`run(name, **params)` never raises: errors come back as {"status": "error", "message": ...}. Experiments, reports, the
desktop Engineering Lab and the Prometheus `engineering_lab` tool all go through this registry, so a result is always
produced by the same code path and can be re-run.

Registry 2.0: every model has structured metadata in `eng.metadata.SPECS` (id, own version, parameter units and
ranges, outputs, assumptions, limitations, validation class and evidence). At the boundary `run`:
    * converts explicit {"value": x, "unit": "..."} inputs to the model's declared unit (eng.units), rejecting
      incompatible dimensions and unknown units;
    * reads bare numbers in the declared unit (SI unless the name says otherwise) and says so in an info diagnostic;
    * rejects non-finite inputs and flags non-finite outputs;
    * returns machine-readable `diagnostics` ({code, severity, message, ...}), the units used, the per-model
      `model_version` and the inputs as given and as passed to the model (`inputs_si`).
"""
import math
from typing import Any, Callable, Dict, Tuple

import numpy as np

from . import EngError, MODEL_VERSION
from . import metadata, units as U
from . import arm_dynamics, atmosphere, compressible, control, machine, optimize, propulsion, structures, trajectory, uncertainty


def _clean(v: Any, path: str = "", found: list = None) -> Any:
    """numpy -> plain Python, non-finite floats -> strings, recursively (so results are valid JSON).
    The paths of non-finite values are appended to `found` when given."""
    if isinstance(v, dict):
        return {str(k): _clean(x, f"{path}.{k}" if path else str(k), found) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_clean(x, f"{path}[{i}]", found) for i, x in enumerate(v)]
    if isinstance(v, np.ndarray):
        return [_clean(x, f"{path}[{i}]", found) for i, x in enumerate(v.tolist())]
    if isinstance(v, (np.floating,)):
        v = float(v)
    if isinstance(v, (np.integer,)):
        return int(v)
    if isinstance(v, (np.bool_,)):
        return bool(v)
    if isinstance(v, complex):
        return {"re": _clean(v.real, path + ".re", found), "im": _clean(v.imag, path + ".im", found)}
    if isinstance(v, float) and not math.isfinite(v):
        text = "inf" if v > 0 else ("-inf" if v < 0 else "nan")
        if found is not None:
            found.append((path, text))
        return text
    return v


def _decimate(xs, ys, n: int = 400):
    if len(xs) <= n:
        return list(map(float, xs)), list(map(float, ys))
    idx = np.linspace(0, len(xs) - 1, n).astype(int)
    return [float(xs[i]) for i in idx], [float(ys[i]) for i in idx]


# ------------------------------------------------------------------------------ wrappers that need translation
def _trajectory(**p) -> dict:
    vkeys = ("mass_initial_kg", "propellant_kg", "thrust_vac_N", "isp_vac_s", "exit_area_m2", "ref_area_m2", "cd0", "cd0_mach", "k_induced", "cl")
    pkeys = ("kind", "kick_time_s", "kick_angle_deg", "gamma0_deg", "V0_m_s", "alpha_deg")
    veh = trajectory.Vehicle(**{k: p[k] for k in vkeys if k in p})
    prog = trajectory.Programme(**{("kind" if k == "kind" else k): p[k] for k in pkeys if k in p})
    sim = trajectory.simulate(veh, prog, dt=p.get("dt", 0.05), t_max=p.get("t_max", 2000.0), flat=bool(p.get("flat", False)),
                              aero=bool(p.get("aero", True)))
    d = sim["data"]
    series = {}
    for key, label, unit in (("h", "altitude", "m"), ("V", "speed", "m/s"), ("accel", "tangential acceleration", "m/s^2"), ("q", "dynamic pressure", "Pa"),
                             ("mach", "Mach number", "-")):
        x, y = _decimate(d["t"], d[key])
        series[key] = {"x": x, "y": y, "xlabel": "time [s]", "ylabel": f"{label} [{unit}]"}
    x, y = _decimate(d["t"], np.degrees(d["gamma"]))
    series["gamma"] = {"x": x, "y": y, "xlabel": "time [s]", "ylabel": "flight-path angle [deg]"}
    x, y = _decimate(d["x"] / 1000, d["h"] / 1000)
    series["profile"] = {"x": x, "y": y, "xlabel": "downrange [km]", "ylabel": "altitude [km]"}
    return {"results": sim["summary"], "assumptions": sim["assumptions"], "series": series,
            "formula": "planar 3-DOF point mass, RK4; dV/dt = (T cos a - D)/m - g sin g; dgamma/dt = (T sin a + L)/(mV) - (g/V - V/r) cos g"}


def _trajectory_convergence(**p) -> dict:
    dts = p.pop("dts", (0.4, 0.2, 0.1, 0.05))
    quantity = p.pop("quantity", "apogee_m")
    vkeys = ("mass_initial_kg", "propellant_kg", "thrust_vac_N", "isp_vac_s", "exit_area_m2", "ref_area_m2", "cd0", "k_induced", "cl")
    veh = trajectory.Vehicle(**{k: p[k] for k in vkeys if k in p})
    prog = trajectory.Programme(**{k: p[k] for k in ("kind", "kick_time_s", "kick_angle_deg", "gamma0_deg", "V0_m_s", "alpha_deg") if k in p})
    c = trajectory.convergence(veh, prog, dts, quantity, flat=bool(p.get("flat", False)), aero=bool(p.get("aero", True)))
    diffs = c["differences"]
    return {"results": c, "series": {"convergence": {"x": c["dt"][1:], "y": diffs, "xlabel": "time step dt [s]",
                                                     "ylabel": f"|{quantity}(dt) - {quantity}(2dt)| [m]", "log": True}},
            "assumptions": ["successive halving; observed order = log2 of the ratio of successive differences"]}


def _control(**p) -> dict:
    plant = control.Plant(**{k: p[k] for k in ("kind", "inertia", "u_max", "rate_limit") if k in p and not k.startswith("c_")})
    ck = {k[2:]: p[k] for k in p if k.startswith("c_")}
    ctrl = control.Controller(**ck)
    sc = control.Scenario(**{k: p[k] for k in ("reference", "duration", "noise_std", "rate_noise_std", "delay_samples", "disturbance",
                                                "disturbance_time", "seed") if k in p})
    r = control.simulate(plant, ctrl, sc)
    x, y = _decimate(r["t"], r["y"])
    _, u = _decimate(r["t"], r["u"])
    _, e = _decimate(r["t"], r["error"])
    unit = "rad" if plant.kind == "attitude" else "m"
    uunit = "N m" if plant.kind == "attitude" else "N"
    st = r["stability"]
    return {"results": {"metrics": r["metrics"], "discrete_stable": st["discrete_stable"], "spectral_radius": st["spectral_radius"],
                        "routh_hurwitz": st.get("routh_hurwitz_continuous")},
            "series": {"response": {"x": x, "y": y, "ref": [sc.reference] * len(x), "xlabel": "time [s]", "ylabel": f"output [{unit}]"},
                       "control": {"x": x, "y": u, "xlabel": "time [s]", "ylabel": f"actuator command [{uunit}]"},
                       "error": {"x": x, "y": e, "xlabel": "time [s]", "ylabel": f"error [{unit}]"}},
            "assumptions": r["assumptions"]}


def _arm_trajectory(**p) -> dict:
    model = arm_dynamics.ArmModel().with_payload(float(p.get("payload_kg", 0.0)))
    tr = arm_dynamics.plan(p["q_start_deg"], p["q_end_deg"], p.get("kind", "trapezoid"), p.get("duration"), p.get("max_speed_dps", 60.0),
                           p.get("accel_fraction", 0.25), p.get("dt", 0.01))
    servo = p.get("servos") or {j: p.get("servo", "MG996R") for j in arm_dynamics.JOINTS}
    ev = arm_dynamics.evaluate(model, tr, servo)
    series = {}
    for j, name in enumerate(arm_dynamics.JOINTS):
        x, y = _decimate(tr.t, ev["tau"][:, j])
        series[f"torque_{name}"] = {"x": x, "y": y, "xlabel": "time [s]", "ylabel": f"{name} torque [N m]"}
        x, y = _decimate(tr.t, tr.qd[:, j])
        series[f"speed_{name}"] = {"x": x, "y": y, "xlabel": "time [s]", "ylabel": f"{name} speed [rad/s]"}
    res = {k: v for k, v in ev.items() if k != "tau"}
    return {"results": res, "series": series, "assumptions": ev["assumptions"],
            "formula": "recursive Newton-Euler: tau = M(q) q'' + C(q,q') q' + G(q) + tau_f"}


def _cantilever_opt(**p) -> dict:
    r = optimize.cantilever_section(**p)
    c = r["candidates"]
    front = r["pareto_front"]
    return {"results": {k: v for k, v in r.items() if k != "candidates"}, "candidates": c,
            "series": {"mass_vs_sf": {"x": [x["mass_kg"] for x in c], "y": [x["safety_factor"] for x in c], "style": "points",
                                      "front_x": [x["mass_kg"] for x in front], "front_y": [x["safety_factor"] for x in front],
                                      "xlabel": "mass [kg]", "ylabel": "safety factor against yield [-]"},
                       "mass_vs_deflection": {"x": [x["mass_kg"] for x in c], "y": [x["tip_deflection_m"] * 1000 for x in c], "style": "points",
                                              "xlabel": "mass [kg]", "ylabel": "tip deflection [mm]"}},
            "assumptions": r["assumptions"]}


def _truss_sizing(**p) -> dict:
    r = optimize.truss_sizing(**p)
    return {"results": {k: v for k, v in r.items() if k not in ("candidates", "assumptions")}, "candidates": r.get("candidates", []),
            "assumptions": r.get("assumptions", [])}


def _mach_sweep(**p) -> dict:
    g = float(p.get("gamma", 1.4))
    Ms = np.linspace(1.01, float(p.get("M_max", 5.0)), 120)
    ns = [compressible.normal_shock(m, g)["results"] for m in Ms]
    return {"results": {"gamma": g, "points": len(Ms)},
            "series": {"p_ratio": {"x": list(Ms), "y": [n["p2_over_p1"] for n in ns], "xlabel": "upstream Mach M1 [-]", "ylabel": "p2/p1 [-]"},
                       "M2": {"x": list(Ms), "y": [n["M2"] for n in ns], "xlabel": "upstream Mach M1 [-]", "ylabel": "downstream Mach M2 [-]"},
                       "p0_loss": {"x": list(Ms), "y": [n["p02_over_p01"] for n in ns], "xlabel": "upstream Mach M1 [-]", "ylabel": "p02/p01 [-]"}},
            "assumptions": compressible.ASSUME}


def _nozzle_sweep(**p) -> dict:
    base = {k: p[k] for k in ("pc", "Tc", "gamma", "molar_mass", "throat_area", "pa") if k in p}
    eps = np.geomspace(2, float(p.get("eps_max", 100)), 60)
    rs = [propulsion.nozzle(**base, expansion_ratio=float(e))["results"] for e in eps]
    return {"results": {"base": base},
            "series": {"isp_sl": {"x": list(eps), "y": [r["isp_sea_level_s"] for r in rs], "xlabel": "expansion ratio Ae/At [-]", "ylabel": "Isp [s]"},
                       "isp_vac": {"x": list(eps), "y": [r["isp_vacuum_s"] for r in rs], "xlabel": "expansion ratio Ae/At [-]", "ylabel": "Isp [s]"}},
            "assumptions": ["ideal rocket"]}


def _gum(**p) -> dict:
    """Uncertainty of a registered closed-form quantity: 'cantilever_tip_deflection' = P L^3 / (3 E I)."""
    expr = p.get("expression", "cantilever_tip_deflection")
    funcs = {"cantilever_tip_deflection": lambda P, L, E, I: P * L ** 3 / (3 * E * I),
             "bending_stress": lambda M, c, I: M * c / I,
             "dynamic_pressure": lambda rho, V: 0.5 * rho * V * V}
    if expr not in funcs:
        raise EngError(f"expression must be one of {', '.join(funcs)}")
    x, u = p["values"], p.get("uncertainties", {})
    lin = uncertainty.propagate_linear(funcs[expr], x, u)
    mc = uncertainty.monte_carlo(funcs[expr], x, u, n=int(p.get("samples", 20000)), seed=int(p.get("seed", 0)))
    return {"results": {"linear": lin, "monte_carlo": mc}, "assumptions": ["uncorrelated inputs", "normal input distributions (Monte Carlo)"]}


MODELS: Dict[str, Tuple[Callable[..., dict], str, str]] = {
    "truss_stiffness": (structures.truss_stiffness, "structures", "2-D truss by direct stiffness (indeterminate OK): nodes, members, supports, loads, E, A"),
    "frame": (structures.frame, "structures", "2-D rigid frame / continuous beam by direct stiffness: nodes, members (E, A, I, w, c), supports, loads [Fx,Fy,M]"),
    "kt_elliptical_hole": (machine.kt_elliptical_hole, "machine", "Kt of an elliptical hole (Inglis): a, b"),
    "fatigue_kf": (machine.fatigue_kf, "machine", "notch sensitivity q and fatigue factor Kf: Kt, r, Sut, loading"),
    "marin": (machine.marin, "machine", "corrected endurance limit Se: Sut, surface, d, loading, temperature_C, reliability"),
    "fatigue": (machine.fatigue, "machine", "Goodman/Soderberg/Gerber/yield factors and life: sigma_a, sigma_m, Se, Sut, Sy"),
    "finite_life": (machine.finite_life, "machine", "cycles to failure (Basquin): sigma_rev, Se, Sut"),
    "shaft": (machine.shaft, "machine", "DE-Goodman shaft sizing/check: Ma, Mm, Ta, Tm, Sut, Sy, n, Kf, Kfs, d?"),
    "bolted_joint": (machine.bolted_joint, "machine", "bolted tension joint: d, pitch, grip, load_per_bolt, property_class"),
    "cantilever_optimisation": (_cantilever_opt, "design", "mass vs safety factor sweep with Pareto front: length, load, material, shape, sizes"),
    "truss_sizing": (_truss_sizing, "design", "truss member-area sweep: nodes, members, supports, loads, areas, material"),
    "standard_atmosphere_1976": (atmosphere.standard_atmosphere_1976, "aerospace", "U.S. Standard Atmosphere 1976, 0-86 km: altitude_m"),
    "isentropic": (compressible.isentropic, "aerospace", "isentropic ratios: M, gamma"),
    "normal_shock": (compressible.normal_shock, "aerospace", "normal shock: M1, gamma"),
    "oblique_shock": (compressible.oblique_shock, "aerospace", "oblique shock: M1, theta_deg, strong, gamma"),
    "expansion_fan": (compressible.expansion_fan, "aerospace", "Prandtl-Meyer expansion: M1, turn_deg, gamma"),
    "mach_sweep": (_mach_sweep, "aerospace", "normal-shock properties against Mach (plots): M_max, gamma"),
    "nozzle": (propulsion.nozzle, "aerospace", "ideal rocket nozzle: pc, Tc, gamma, molar_mass, throat_area, expansion_ratio, pa"),
    "nozzle_sweep": (_nozzle_sweep, "aerospace", "Isp against expansion ratio (plots): pc, Tc, gamma, molar_mass, throat_area"),
    "trajectory": (_trajectory, "aerospace", "3-DOF point-mass RK4 trajectory: mass_initial_kg, propellant_kg, thrust_vac_N, isp_vac_s, ref_area_m2, cd0, kind, kick_time_s, kick_angle_deg, dt"),
    "trajectory_convergence": (_trajectory_convergence, "aerospace", "RK4 timestep refinement study (same parameters + dts)"),
    "control": (_control, "control", "closed-loop sandbox: kind, inertia, u_max, rate_limit, c_kind, c_Kp, c_Ki, c_Kd, c_Tf, c_Ts, reference, duration, noise_std, delay_samples, disturbance"),
    "arm_trajectory": (_arm_trajectory, "arm", "arm dynamic torques along a move: q_start_deg, q_end_deg, kind, duration, max_speed_dps, payload_kg, servo"),
    "uncertainty": (_gum, "method", "GUM + Monte Carlo for an expression: expression, values, uncertainties"),
}


_TRUSS = dict(nodes={"A": [0, 0], "B": [2, 0], "C": [4, 0], "D": [1, 1.5], "E": [3, 1.5]},
              members=[["A", "B"], ["B", "C"], ["A", "D"], ["D", "B"], ["B", "E"], ["E", "C"], ["D", "E"], ["A", "E"]],
              supports={"A": "pin", "C": "pin"}, loads={"D": [0, -10000], "E": [2000, -5000]}, E=200e9, A=5e-4)
EXAMPLES: Dict[str, dict] = {        # a valid, meaningful starting input for every model (used by the desktop lab and tests)
    "truss_stiffness": _TRUSS,
    "frame": dict(nodes={"A": [0, 0], "B": [0, 3], "C": [4, 3], "D": [4, 0]},
                  members=[{"nodes": ["A", "B"]}, {"nodes": ["B", "C"], "w": -5000, "c": 0.1}, {"nodes": ["C", "D"]}],
                  supports={"A": "fixed", "D": "fixed"}, loads={"B": [2000, 0, 0]}, E=200e9, A=5e-3, I=8e-5),
    "kt_elliptical_hole": dict(a=0.004, b=0.002),
    "fatigue_kf": dict(Kt=2.1, r=0.002, Sut=690e6, loading="bending"),
    "marin": dict(Sut=690e6, surface="machined", d=0.025, loading="bending", reliability=99),
    "fatigue": dict(sigma_a=120e6, sigma_m=80e6, Se=210e6, Sut=690e6, Sy=490e6),
    "finite_life": dict(sigma_rev=300e6, Se=245e6, Sut=490e6),
    "shaft": dict(Ma=70, Mm=0, Ta=0, Tm=45, Sut=700e6, Sy=560e6, n=1.5, Kf=1.58, Kfs=1.39),
    "bolted_joint": dict(d=0.012, pitch=0.00175, grip=0.03, load_per_bolt=5000, property_class="8.8"),
    "cantilever_optimisation": dict(length=0.5, load=200, material="aluminium_6061_t6", shape="rectangle", min_safety_factor=3, max_deflection=0.002),
    "truss_sizing": dict(nodes={"A": [0, 0], "B": [1, 1], "C": [2, 0]}, members=[["A", "B"], ["B", "C"], ["A", "C"]],
                         supports={"A": "pin", "C": "roller"}, loads={"B": [0, -5000]}, areas=[2e-5, 5e-5, 1e-4, 2e-4, 4e-4], material="steel_s275"),
    "standard_atmosphere_1976": dict(altitude_m=30000),
    "isentropic": dict(M=2.0), "normal_shock": dict(M1=2.0), "oblique_shock": dict(M1=2.0, theta_deg=10.0), "expansion_fan": dict(M1=2.0, turn_deg=10.0),
    "mach_sweep": dict(M_max=5.0),
    "nozzle": dict(pc=7e6, Tc=3300, gamma=1.2, molar_mass=0.022, throat_area=1e-3, expansion_ratio=20),
    "nozzle_sweep": dict(pc=7e6, Tc=3300, gamma=1.2, molar_mass=0.022, throat_area=1e-3, eps_max=150),
    "trajectory": dict(mass_initial_kg=50, propellant_kg=25, thrust_vac_N=4000, isp_vac_s=220, exit_area_m2=0.0, ref_area_m2=0.0177, cd0=0.45,
                       kind="gravity_turn", kick_time_s=3, kick_angle_deg=4, dt=0.05),
    "trajectory_convergence": dict(mass_initial_kg=50, propellant_kg=25, thrust_vac_N=4000, isp_vac_s=220, kick_time_s=3, kick_angle_deg=4,
                                   dts=[0.4, 0.2, 0.1, 0.05], flat=True, aero=False),
    "control": dict(kind="attitude", inertia=0.05, u_max=0.5, rate_limit=10.0, c_kind="pid", c_Kp=0.8, c_Ki=0.4, c_Kd=0.15, c_Tf=0.01, c_Ts=0.01,
                    reference=0.2, duration=8, noise_std=0.001, delay_samples=1, disturbance=0.02, disturbance_time=5.0),
    "arm_trajectory": dict(q_start_deg=[0, 30, -30, 0], q_end_deg=[0, 100, -60, 0], kind="cubic", duration=0.5, payload_kg=0.05, servo="MG996R"),
    "uncertainty": dict(expression="cantilever_tip_deflection", values={"P": 100, "L": 0.5, "E": 69e9, "I": 2e-9},
                        uncertainties={"P": 2, "L": 0.001, "E": 2e9, "I": 1e-10}, samples=20000),
}


def _closed_form(name: str) -> Callable[..., dict]:
    """A calculator of engineering.py (engineering_calc), run by the registry: the same function, one implementation."""
    def run(**p) -> dict:
        import engineering

        return engineering.CALCULATIONS[name][0](**p)
    run.__name__ = name
    return run


_CLOSED_FORM_CATEGORY = {s.id: s.category for s in metadata._CLOSED_FORM}
MODELS.update({n: (_closed_form(n), c, "") for n, c in _CLOSED_FORM_CATEGORY.items()})
EXAMPLES.update({
    "section_properties": dict(shape="rectangle", b=0.05, h=0.10),
    "beam": dict(support="simply_supported", load="point", length=2.0, magnitude=10000, E=200e9, I=4.1667e-6),
    "bending_stress": dict(moment=5000, I=4.1667e-6, c=0.05),
    "safety_factor": dict(strength=250e6, stress=100e6),
    "torsion_shear": dict(torque=100, d=0.02),
    "euler_buckling": dict(E=200e9, I=1e-8, length=1.0, end_condition="pinned_pinned"),
    "plane_stress": dict(sigma_x=80e6, sigma_y=-40e6, tau_xy=30e6),
    "thermal_expansion": dict(length=1.0, alpha=12e-6, delta_T=50),
    "lift": dict(density=1.225, speed=30, area=10, cl=1.0),
    "stall_speed": dict(weight_N=5000, density=1.225, area=10, cl_max=1.4),
    "reynolds_number": dict(density=1.225, speed=30, length=1.0, viscosity=1.81e-5),
    "circular_orbit": dict(altitude_m=400e3, body="earth"),
    "vis_viva": dict(radius_m=7e6, semi_major_axis_m=8e6, body="earth"),
    "hohmann": dict(altitude_1_m=300e3, altitude_2_m=35786e3, body="earth"),
    "rocket_equation": dict(isp_s=300, mass_initial_kg=1000, mass_final_kg=400),
    "isa_atmosphere": dict(altitude_m=5000),
    "truss": dict(nodes={"A": [0, 0], "B": [4, 0], "C": [2, 3]}, members=[["A", "B"], ["A", "C"], ["B", "C"]],
                  supports={"A": "pin", "B": "roller"}, loads={"C": [0, -10000]}),
})

def _study(name: str) -> Callable[..., dict]:
    def run(**p) -> dict:
        from . import studies

        return getattr(studies, name)(**p)
    run.__name__ = name
    return run


MODELS.update({n: (_study(n), "method", "") for n in ("parameter_sweep", "sensitivity", "model_uncertainty")})
EXAMPLES.update({
    "parameter_sweep": dict(model="isentropic", parameter="M", start=0.5, stop=3.0, points=11,
                            outputs=["p0_over_p", "T0_over_T", "A_over_Astar"]),
    "sensitivity": dict(model="beam", base=dict(support="cantilever", load="point", length=1.0, magnitude=1000,
                                                E=200e9, I=8e-9), parameters=["length", "magnitude", "E", "I"]),
    "model_uncertainty": dict(model="beam", output="max_deflection_m",
                              base=dict(support="cantilever", load="point", length=1.0, magnitude=1000, E=200e9, I=8e-9),
                              uncertainties={"length": 0.002, "magnitude": 20, "E": 4e9, "I": 2e-10}, samples=2000),
})

SPECS = metadata.SPECS
assert set(SPECS) == set(MODELS), "every registered model needs metadata (eng/metadata.py)"
# MODELS keeps its historical shape (function, category, usage text); the text now comes from the metadata.
MODELS = {n: (fn, SPECS[n].category, f"{SPECS[n].title}: {SPECS[n].usage()}") for n, (fn, _c, _d) in MODELS.items()}

_NUMBER_KINDS = ("number", "integer", "number_list")


def catalog() -> str:
    lines = []
    for n in sorted(SPECS):
        s = SPECS[n]
        dep = f" DEPRECATED, use {s.replaced_by}" if s.deprecated and s.replaced_by else (" DEPRECATED" if s.deprecated else "")
        lines.append(f"- {n} v{s.version} [{s.category}, {s.validation}]{dep}: {s.title}. Params: {s.usage()}")
    return "\n".join(lines) + ("\nGive a quantity as a number in the unit shown, or as {\"value\": x, \"unit\": \"...\"} "
                               "(e.g. {\"value\": 30, \"unit\": \"km\"}); it is converted and checked.")


def describe(name: str) -> dict:
    """JSON-safe metadata of one model (for the UI, the tool and documentation)."""
    s = SPECS[name]
    return {"id": s.id, "title": s.title, "category": s.category, "version": s.version, "validation": s.validation,
            "validation_note": s.validation_note, "evidence": list(s.evidence), "assumptions": list(s.assumptions),
            "limitations": list(s.limitations), "deprecated": s.deprecated, "replaced_by": s.replaced_by,
            "params": [{"name": p.name, "description": p.description, "unit": p.unit, "unit_by": list(p.unit_by) if p.unit_by else None,
                        "kind": p.kind, "required": p.required, "default": _clean(p.default), "range": list(p.range) if p.range else None,
                        "choices": list(p.choices) if p.choices else None} for p in s.params],
            "outputs": [{"name": o.name, "description": o.description, "unit": o.unit} for o in s.outputs],
            "changes": [list(c) for c in s.changes]}


def _diag(code: str, severity: str, message: str, **extra) -> dict:
    return {"code": code, "severity": severity, "message": message, **extra}


def _is_quantity(v: Any) -> bool:
    return isinstance(v, dict) and set(v) == {"value", "unit"}


def _finite_number(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _normalise(spec: "metadata.ModelSpec", params: dict, diags: list):
    """Inputs as the model needs them (declared units), the units used, and diagnostics. Raises UnitError."""
    si, used, given, legacy, unknown = {}, {}, {}, [], []
    defaults = spec.defaults
    for k, v in params.items():
        p = spec.param(k)
        if p is None:
            unknown.append(k)
            si[k] = v
            continue
        unit = p.unit_for(params, defaults)
        if _is_quantity(v):
            if p.kind not in _NUMBER_KINDS:
                raise U.UnitError("unsupported_conversion", f"'{k}' is not a single quantity ({p.kind}); give it as described: {p.description}")
            if not unit:
                raise U.UnitError("unsupported_conversion", f"'{k}' has no unit for these settings")
            val = v["value"]
            if p.difference and U.is_affine(str(v["unit"])):
                raise U.UnitError("temperature_difference", f"'{k}' is a temperature difference: give it in K or degR "
                                  f"(a difference of 1 degC is 1 K); {v['unit']} would be read as an absolute temperature")
            try:
                if p.kind == "number_list":
                    if not isinstance(val, (list, tuple)):
                        raise U.UnitError("not_a_number", "needs a list of numbers")
                    conv = [U.convert(x, v["unit"], unit) for x in val]
                else:
                    conv = U.convert(val, v["unit"], unit)
            except U.UnitError as e:
                raise U.UnitError(e.code, f"'{k}' (in {unit}): {e}") from None
                if p.kind == "integer" and abs(conv - round(conv)) < 1e-9:
                    conv = int(round(conv))
            si[k], given[k] = conv, v["unit"]
        else:
            if p.kind in _NUMBER_KINDS:
                items = v if (p.kind == "number_list" and isinstance(v, (list, tuple))) else [v]
                for x in items:
                    if isinstance(x, float) and not math.isfinite(x):
                        raise U.UnitError("non_finite_input", f"'{k}' must be finite (got {x})")
                if unit and unit not in ("-", "1") and any(_finite_number(x) for x in items):
                    legacy.append(k)
            si[k] = v
        if p.kind in _NUMBER_KINDS and unit:
            used[k] = unit
            if p.range:
                lo, hi = p.range
                vals = si[k] if isinstance(si[k], (list, tuple)) else [si[k]]
                bad = [x for x in vals if _finite_number(x) and ((lo is not None and x < lo) or (hi is not None and x > hi))]
                if bad:
                    rng = f"{'-inf' if lo is None else lo} to {'inf' if hi is None else hi} {unit}"
                    diags.append(_diag("outside_valid_range", "warning", f"'{k}' = {bad[0]} {unit} is outside the model's valid range ({rng})",
                                       param=k, value=bad[0], range=[lo, hi], unit=unit))
    if legacy:
        diags.append(_diag("legacy_si_assumed", "info", "bare numbers were read in the declared units: "
                           + ", ".join(f"{k} [{used[k]}]" for k in legacy) + "; give {value, unit} to be explicit", params=legacy))
    if unknown:
        diags.append(_diag("unknown_parameter", "warning", f"not a parameter of {spec.id}: {', '.join(unknown)}"
                           + (" (ignored by this model)" if spec.open_params else ""), params=unknown))
    if spec.deprecated:
        diags.append(_diag("deprecated_model", "warning", f"{spec.id} is deprecated" + (f"; use {spec.replaced_by}" if spec.replaced_by else "")
                           + (f" ({spec.deprecation_note})" if spec.deprecation_note else ""), replaced_by=spec.replaced_by))
    return si, {"inputs": used, "given": given, "outputs": {o.name: o.unit for o in spec.outputs if o.unit}}


def _error(name, code, message, diags=None) -> dict:
    out = {"status": "error", "model": name, "code": code, "message": message}
    if diags:
        out["diagnostics"] = diags
    return out


def run(name: str, **params) -> dict:
    spec, entry = SPECS.get(str(name)), MODELS.get(str(name))
    if entry is None or spec is None:
        return {"status": "error", "code": "unknown_model", "message": f"unknown model '{name}'. Available:\n{catalog()}"}
    diags: list = []
    try:
        si, units = _normalise(spec, params, diags)
    except U.UnitError as e:
        return _error(name, e.code, f"{e}. Usage: {entry[2]}", diags)
    try:
        out = entry[0](**si)
    except U.UnitError as e:
        return _error(name, e.code, str(e), diags)
    except EngError as e:
        return _error(name, "invalid_input", str(e), diags)
    except (TypeError, KeyError) as e:
        return _error(name, "wrong_parameters", f"wrong or missing parameters ({e}). Usage: {entry[2]}", diags)
    except (ValueError, ZeroDivisionError, OverflowError, np.linalg.LinAlgError) as e:
        return _error(name, "numerical_problem", f"numerical problem: {e}", diags)
    nonfinite: list = []
    out = _clean(out, "", nonfinite)
    warnings = list(out.get("warnings") or [])
    diags = [_diag("model_warning", "warning", str(w)) for w in warnings] + diags
    nan = [p for p, t in nonfinite if t == "nan"]
    inf = [p for p, t in nonfinite if t != "nan"]
    if nan:   # an undefined number: something the model could not compute
        diags.append(_diag("non_finite_output", "warning", "undefined (NaN) values in the output, reported as \"nan\": "
                           + ", ".join(nan[:10]) + (" …" if len(nan) > 10 else ""), paths=nan))
    if inf:   # usually meaningful (infinite life, no load so infinite margin), but not a number in JSON
        diags.append(_diag("infinite_output", "info", "infinite values in the output, reported as \"inf\" / \"-inf\": "
                           + ", ".join(inf[:10]) + (" …" if len(inf) > 10 else ""), paths=inf))
    warnings += [d["message"] for d in diags if d["severity"] == "warning" and d["code"] != "model_warning"]
    out.update({"status": "success", "model": name, "category": spec.category, "model_version": spec.version, "eng_version": MODEL_VERSION,
                "validation": spec.validation, "inputs": _clean(params), "inputs_si": _clean(si), "units": units,
                "warnings": warnings, "diagnostics": diags})
    return out


# ------------------------------------------------------------------------------ generated validation documentation
REGISTER_PATH = "docs/validation/MODEL_REGISTER.md"
SUMMARY_BEGIN = "<!-- model-register:begin (generated by tools/gen_model_register.py from eng/metadata.py; do not edit) -->"
SUMMARY_END = "<!-- model-register:end -->"


def _md(text: Any) -> str:
    return str(text).replace("|", "\\|").replace("\n", " ")


def summary_markdown() -> str:
    """The per-model table placed in docs/VALIDATION.md between the model-register markers."""
    rows = ["| Model | Version | Category | Validation | Evidence |", "|---|---|---|---|---|"]
    for n in sorted(SPECS, key=lambda k: (SPECS[k].category, k)):
        s = SPECS[n]
        ev = ", ".join(f"`{e}`" for e in s.evidence)
        val = s.validation + (f" ({_md(s.validation_note)})" if s.validation_note else "")
        rows.append(f"| `{n}`{' (deprecated)' if s.deprecated else ''} | {s.version} | {s.category} | {val} | {ev} |")
    return "\n".join(rows)


def register_markdown() -> str:
    """docs/validation/MODEL_REGISTER.md: every model's full metadata."""
    out = ["# Engineering model register", "",
           "Generated from `eng/metadata.py` by `python tools/gen_model_register.py`; do not edit by hand. "
           "The registry (`eng/registry.py`) checks every input against this metadata at run time.", "",
           "Inputs: a number is read in the unit shown (SI unless the name says otherwise); `{\"value\": x, \"unit\": \"...\"}` is "
           "converted and checked (incompatible dimensions and unknown units are refused). Ranges are the model's stated "
           "validity: a value outside gives an `outside_valid_range` warning. Validation classes are defined in "
           "[`docs/VALIDATION.md`](../VALIDATION.md); no model is hardware tested.", "",
           f"{len(SPECS)} models.", ""]
    for n in sorted(SPECS, key=lambda k: (SPECS[k].category, k)):
        s = SPECS[n]
        out += [f"## `{n}` — {_md(s.title)}", "",
                f"* Version **{s.version}** · category {s.category} · validation **{s.validation}**"
                + (f" ({_md(s.validation_note)})" if s.validation_note else ""),
                f"* Evidence: {', '.join(f'`{e}`' for e in s.evidence)}"]
        if s.deprecated:
            out.append("* **Deprecated**" + (f": use `{s.replaced_by}`" if s.replaced_by else "") + (f". {_md(s.deprecation_note)}" if s.deprecation_note else ""))
        out += ["", "| Parameter | Unit | Required | Default | Valid range / choices | Description |", "|---|---|---|---|---|---|"]
        for p in s.params:
            unit = p.unit or ("; ".join(f"{k}: {v}" for k, v in p.unit_by[1].items()) + f" (by {p.unit_by[0]})" if p.unit_by else "")
            rng = ", ".join(map(str, p.choices)) if p.choices else (f"{'' if p.range[0] is None else p.range[0]} … {'' if p.range[1] is None else p.range[1]}" if p.range else "")
            dflt = "" if p.default is None else json_default(p.default)
            out.append(f"| `{p.name}` | {_md(unit or '—')} | {'yes' if p.required else ''} | {_md(dflt)} | {_md(rng)} | {_md(p.description)} ({p.kind}) |")
        out += ["", "| Output | Unit | Description |", "|---|---|---|"]
        out += [f"| `{o.name}` | {_md(o.unit or '—')} | {_md(o.description)} |" for o in s.outputs]
        out += ["", "Assumptions: " + "; ".join(_md(a) for a in s.assumptions) + ".",
                "", "Limitations: " + "; ".join(_md(a) for a in s.limitations) + ".",
                "", "Versions: " + "; ".join(f"{v} {_md(t)}" for v, t in s.changes) + ".", ""]
    return "\n".join(out)


def json_default(v: Any) -> str:
    import json
    return json.dumps(_clean(v))
