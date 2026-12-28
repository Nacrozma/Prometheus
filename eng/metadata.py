"""Structured metadata for every registered engineering model (the registry's source of truth).

Each model has a stable id, its own version, parameters (description, unit, valid range, choices), outputs
(description, unit), assumptions, limitations, a validation classification with evidence, and deprecation fields.
The registry checks and converts inputs with it, the desktop Engineering Lab shows it, and
`docs/validation/MODEL_REGISTER.md` and the summary in `docs/VALIDATION.md` are generated from it
(`python tools/gen_model_register.py`).

Versioning: a model's version changes only when that model's equations, defaults, inputs or outputs change, so
updating one model never changes the version identity of another. Records written before per-model versions carry
only the package-wide `eng_model_version` "1.0.0"; every model was at "1.0.0" then.

Units: `unit` is the unit the model computes in (SI, unless the parameter's name says otherwise, e.g. `_deg`, `_C`).
`unit_by` gives the unit when it depends on another parameter (e.g. the control plant `kind`). Structured inputs
(nodes, loads, tables) are not converted; their description states the units of the numbers inside.
"""
from dataclasses import dataclass, field
from typing import Any, Dict, Optional, Tuple

from .experiments import STATUSES

KINDS = ("number", "integer", "number_list", "text", "flag", "structure")


@dataclass(frozen=True)
class Param:
    name: str
    description: str
    unit: Optional[str] = None
    kind: str = "number"
    required: bool = False
    default: Any = None
    range: Optional[Tuple[Optional[float], Optional[float]]] = None
    choices: Optional[Tuple[Any, ...]] = None
    unit_by: Optional[Tuple[str, Dict[str, str]]] = None
    difference: bool = False   # a temperature difference (K): affine units (degC, degF) are refused, not offset

    def unit_for(self, params: dict, defaults: Dict[str, Any]) -> Optional[str]:
        if self.unit_by:
            key, table = self.unit_by
            return table.get(str(params.get(key, defaults.get(key))))
        return self.unit


@dataclass(frozen=True)
class Output:
    name: str
    description: str
    unit: Optional[str] = None


@dataclass(frozen=True)
class ModelSpec:
    id: str
    title: str
    category: str
    version: str
    params: Tuple[Param, ...]
    outputs: Tuple[Output, ...]
    assumptions: Tuple[str, ...]
    limitations: Tuple[str, ...]
    validation: str
    evidence: Tuple[str, ...]
    validation_note: str = ""
    deprecated: bool = False
    replaced_by: Optional[str] = None
    deprecation_note: str = ""
    changes: Tuple[Tuple[str, str], ...] = (("1.0.0", "first registered version"),)
    open_params: bool = field(default=False)   # True: the function takes **params (unknown keys are ignored by it)

    def param(self, name: str) -> Optional[Param]:
        return next((p for p in self.params if p.name == name), None)

    @property
    def defaults(self) -> Dict[str, Any]:
        return {p.name: p.default for p in self.params}

    def usage(self) -> str:
        parts = []
        for p in self.params:
            u = f" [{p.unit}]" if p.unit and p.unit not in ("-", "1") else (" [unit depends on " + p.unit_by[0] + "]" if p.unit_by else "")
            parts.append(f"{p.name}{'' if p.required else '?'}{u}")
        return ", ".join(parts)


def P(name, unit, description, **kw) -> Param:
    return Param(name, description, unit, **kw)


def T(name, description, choices=None, default=None, required=False) -> Param:          # text
    return Param(name, description, None, "text", required, default, None, tuple(choices) if choices else None)


def F(name, description, default=False) -> Param:                                       # flag
    return Param(name, description, None, "flag", False, default)


def S(name, description, required=False, default=None) -> Param:                         # structure
    return Param(name, description, None, "structure", required, default)


def O(name, unit, description) -> Output:
    return Output(name, description, unit)


STRUCT_TESTS = "tests/test_eng_structures_machine.py"
AERO_TESTS = "tests/test_eng_aerospace.py"
LAB_TESTS = "tests/test_eng_lab.py"
ARM_TESTS = "tests/test_eng_arm_dynamics.py"
VAL = "docs/VALIDATION.md"

_TRUSS_PARAMS = (
    S("nodes", "node coordinates {name: [x, y]} in m", required=True),
    S("members", "members as [node, node] pairs", required=True),
    S("supports", "supports {node: 'pin' | 'roller' | 'roller_x' | 'fixed' | 'free' or a list of 'x', 'y'}", required=True),
)
_STIFF_OUT = (
    O("degree_of_indeterminacy", "-", "degree of static indeterminacy (0 = determinate)"),
    O("equilibrium_residual", None, "sum of forces (N) and moments (N m) of loads plus reactions; ~0 when solved"),
    O("condition_number", "-", "condition number of the free stiffness matrix K_ff"),
)
_GAMMA = P("gamma", "-", "ratio of specific heats", default=1.4, range=(1.0001, 1.7))
_COMP_ASSUME = ("steady, adiabatic, inviscid", "calorically perfect gas (constant gamma)")
_COMP_LIMITS = ("no real-gas effects: results in air become unreliable above about Mach 5",)
_SHAFT_SURF = ("ground", "machined", "cold_drawn", "hot_rolled", "as_forged")
_RELIABILITY = (50, 90, 95, 99, 99.9, 99.99, 99.999, 99.9999)
_OPT_PROVENANCE = (
    O("solver", None, "how the search was done: method, objective, grid, evaluator, candidate counts"),
    O("constraints", None, "each constraint: name, comparator, limit, unit"),
    O("infeasible", None, "every rejected candidate with the reasons (invalid geometry included)"),
)
_MATERIALS = ("steel_s275", "aluminium_6061_t6", "pla_printed", "petg_printed")

_VEHICLE = (
    P("mass_initial_kg", "kg", "lift-off mass", required=True, range=(0, None)),
    P("propellant_kg", "kg", "propellant mass", default=0.0, range=(0, None)),
    P("thrust_vac_N", "N", "vacuum thrust", default=0.0, range=(0, None)),
    P("isp_vac_s", "s", "vacuum specific impulse", default=250.0, range=(0, 500)),
    P("exit_area_m2", "m^2", "nozzle exit area (thrust drops with ambient pressure)", default=0.0, range=(0, None)),
    P("ref_area_m2", "m^2", "aerodynamic reference area", default=0.0, range=(0, None)),
    P("cd0", "-", "zero-lift drag coefficient", default=0.4, range=(0, 2)),
    P("k_induced", "-", "induced-drag factor (CD = CD0 + k CL^2)", default=0.0, range=(0, None)),
    P("cl", "-", "lift coefficient", default=0.0),
)
_PROGRAMME = (
    T("kind", "steering programme", ("gravity_turn", "ballistic", "constant_alpha"), "gravity_turn"),
    P("kick_time_s", "s", "time of the pitch kick", default=5.0, range=(0, None)),
    P("kick_angle_deg", "deg", "pitch kick angle", default=5.0, range=(0, 90)),
    P("gamma0_deg", "deg", "initial flight-path angle", default=90.0, range=(-90, 90)),
    P("V0_m_s", "m/s", "initial speed", default=0.0, range=(0, None)),
    P("alpha_deg", "deg", "angle of attack (constant_alpha)", default=0.0, range=(-30, 30)),
)
_TRAJ_COMMON = ("planar point mass over a spherical, non-rotating Earth (or flat with flat=true)", "U.S. Standard Atmosphere 1976 for density and pressure")
_CTRL_UNIT = ("kind", {"attitude": "rad", "altitude": "m"})


def _ctrl(name, units, description, default=None, range=None, kind="number"):
    return Param(name, description, None, kind, False, default, range, None, ("kind", units) if units else None)


SPECS: Dict[str, ModelSpec] = {s.id: s for s in (
    # ------------------------------------------------------------------ structures
    ModelSpec(
        "truss_stiffness", "2-D truss (direct stiffness)", "structures", "1.0.0",
        _TRUSS_PARAMS + (
            S("loads", "nodal loads {node: [Fx, Fy]} in N"),
            P("E", "Pa", "Young's modulus", default=200e9, range=(0, None)),
            P("A", "m^2", "member cross-section area", default=1e-4, range=(0, None)),
            S("settlements", "prescribed support displacements {node: [dx, dy]} in m"),
        ),
        (O("displacements_m", "m", "nodal displacements {node: [dx, dy]}"), O("member_forces_N", "N", "axial force per member (tension positive)"),
         O("member_stress_Pa", "Pa", "axial stress per member"), O("member_state", None, "tension / compression / zero per member"),
         O("reactions_N", "N", "support reactions {node: [Rx, Ry]}")) + _STIFF_OUT,
        ("linear elastic", "small displacements", "pin-jointed members, axial force only", "loads at nodes only"),
        ("no buckling check", "no member self-weight"),
        "analytically verified", (STRUCT_TESTS, VAL), "reproduces hand solutions of determinate and indeterminate trusses"),
    ModelSpec(
        "frame", "2-D rigid frame / continuous beam (direct stiffness)", "structures", "1.0.0",
        (S("nodes", "node coordinates {name: [x, y]} in m", required=True),
         S("members", "members: [node, node] or {nodes, E (Pa), A (m^2), I (m^4), w (N/m, local), c (m, extreme-fibre distance)}", required=True),
         S("supports", "supports {node: 'pin' | 'roller' | 'roller_x' | 'fixed' | 'free' or a list of 'x', 'y', 'r'}", required=True),
         S("loads", "nodal loads {node: [Fx (N), Fy (N), M (N m)]}"),
         P("E", "Pa", "Young's modulus (default for members)", default=200e9, range=(0, None)),
         P("A", "m^2", "cross-section area (default for members)", default=1e-3, range=(0, None)),
         P("I", "m^4", "second moment of area (default for members)", default=1e-6, range=(0, None)),
         S("settlements", "prescribed support displacements {node: [dx (m), dy (m), rotation (rad)]}")),
        (O("displacements", None, "nodal displacements {node: [dx (m), dy (m), rotation (rad)]}"),
         O("reactions", None, "support reactions {node: [Rx (N), Ry (N), M (N m)]}"),
         O("members", None, "member end forces (N, N m) and stresses (Pa)"),
         O("max_normal_stress_Pa", "Pa", "largest |axial + bending| stress")) + _STIFF_OUT,
        ("linear elastic", "small displacements", "Euler-Bernoulli bending", "uniform member loads through consistent nodal loads"),
        ("no shear deformation", "no P-delta or buckling", "no hinges inside members"),
        "analytically verified", (STRUCT_TESTS, VAL), "reproduces closed-form beam and portal-frame results"),
    # ------------------------------------------------------------------ machine design
    ModelSpec(
        "kt_elliptical_hole", "Stress concentration of an elliptical hole (Inglis)", "machine", "1.0.0",
        (P("a", "m", "semi-axis perpendicular to the load", required=True, range=(0, None)),
         P("b", "m", "semi-axis parallel to the load", required=True, range=(0, None))),
        (O("Kt", "-", "theoretical stress concentration factor 1 + 2a/b"),),
        ("infinite plate", "uniaxial tension perpendicular to a", "linear elastic"),
        ("finite-width effects are not included",),
        "analytically verified", (STRUCT_TESTS, VAL)),
    ModelSpec(
        "fatigue_kf", "Notch sensitivity and fatigue stress-concentration factor", "machine", "1.0.0",
        (P("Kt", "-", "theoretical stress concentration factor", required=True, range=(1, None)),
         P("r", "m", "notch root radius", required=True, range=(0, None)),
         P("Sut", "Pa", "ultimate tensile strength", required=True, range=(0, 2e9)),
         T("loading", "loading type", ("bending", "axial", "torsion"), "bending")),
        (O("q", "-", "notch sensitivity (Neuber)"), O("Kf", "-", "fatigue stress-concentration factor"), O("Kt", "-", "Kt used")),
        ("steel", "Neuber notch sensitivity, Shigley eq. 6-35"),
        ("the Neuber constant fit is for steels",),
        "analytically verified", (STRUCT_TESTS, VAL)),
    ModelSpec(
        "marin", "Corrected endurance limit (Marin factors)", "machine", "1.0.0",
        (P("Sut", "Pa", "ultimate tensile strength", required=True, range=(0, 2e9)),
         T("surface", "surface finish", _SHAFT_SURF, "machined"),
         P("d", "m", "diameter for the size factor (rotating round bar)", range=(0, 0.254)),
         T("loading", "loading type", ("bending", "axial", "torsion"), "bending"),
         P("temperature_C", "degC", "operating temperature", range=(-273.15, 600)),
         Param("reliability", "reliability", "%", "number", False, 50, None, _RELIABILITY),
         P("kf_misc", "-", "miscellaneous-effects factor", default=1.0, range=(0, 1))),
        (O("Se_prime_Pa", "Pa", "uncorrected endurance limit"), O("ka", "-", "surface factor"), O("kb", "-", "size factor"),
         O("kc", "-", "load factor"), O("kd", "-", "temperature factor"), O("ke", "-", "reliability factor"),
         O("Se_Pa", "Pa", "corrected endurance limit")),
        ("steel; Se' = 0.5 Sut up to 1400 MPa", "Shigley's Marin factors"),
        ("estimates; use test data for design",),
        "analytically verified", (STRUCT_TESTS, VAL)),
    ModelSpec(
        "fatigue", "Fluctuating-stress fatigue factors (Goodman, Soderberg, Gerber, Langer)", "machine", "1.0.0",
        (P("sigma_a", "Pa", "alternating stress (including Kf)", required=True, range=(0, None)),
         P("sigma_m", "Pa", "mean stress (including Kf)", required=True),
         P("Se", "Pa", "corrected endurance limit", required=True, range=(0, None)),
         P("Sut", "Pa", "ultimate tensile strength", required=True, range=(0, None)),
         P("Sy", "Pa", "yield strength", required=True, range=(0, None))),
        (O("n_goodman", "-", "Goodman safety factor"), O("n_soderberg", "-", "Soderberg safety factor"), O("n_gerber", "-", "Gerber safety factor"),
         O("n_yield_langer", "-", "first-cycle yield factor"), O("equivalent_reversed_stress_Pa", "Pa", "equivalent completely reversed stress"),
         O("cycles_to_failure", "-", "estimated life (or 'infinite')"), O("life_regime", None, "infinite / finite life")),
        ("uniaxial stress", "Shigley's criteria"),
        ("no multiaxial or variable-amplitude loading",),
        "analytically verified", (STRUCT_TESTS, VAL)),
    ModelSpec(
        "finite_life", "Cycles to failure (Basquin)", "machine", "1.0.0",
        (P("sigma_rev", "Pa", "completely reversed stress amplitude", required=True, range=(0, None)),
         P("Se", "Pa", "endurance limit", required=True, range=(0, None)),
         P("Sut", "Pa", "ultimate tensile strength", required=True, range=(0, None)),
         P("f", "-", "fatigue strength fraction at 10^3 cycles (default: SAE approximation)", range=(0, 1))),
        (O("sigma_rev_Pa", "Pa", "stress used"), O("f", "-", "fatigue strength fraction"), O("a_Pa", "Pa", "Basquin coefficient"),
         O("b", "-", "Basquin exponent"), O("cycles", "-", "cycles to failure"), O("regime", None, "low-cycle / finite / infinite")),
        ("Basquin line between 10^3 and 10^6 cycles", "steel"),
        ("outside 10^3 to 10^6 cycles the line does not apply",),
        "analytically verified", (STRUCT_TESTS, VAL)),
    ModelSpec(
        "shaft", "Shaft sizing or check (DE-Goodman)", "machine", "1.0.0",
        (P("Ma", "N m", "alternating bending moment", required=True, range=(0, None)),
         P("Mm", "N m", "mean bending moment", required=True, range=(0, None)),
         P("Ta", "N m", "alternating torque", required=True, range=(0, None)),
         P("Tm", "N m", "mean torque", required=True, range=(0, None)),
         P("Sut", "Pa", "ultimate tensile strength", required=True, range=(0, None)),
         P("Sy", "Pa", "yield strength", required=True, range=(0, None)),
         P("n", "-", "design safety factor (sizing)", default=2.0, range=(1, None)),
         P("Kf", "-", "bending fatigue stress-concentration factor", default=1.0, range=(1, None)),
         P("Kfs", "-", "torsion fatigue stress-concentration factor", default=1.0, range=(1, None)),
         T("surface", "surface finish", _SHAFT_SURF, "machined"),
         Param("reliability", "reliability", "%", "number", False, 50, None, _RELIABILITY),
         P("d", "m", "diameter to check (omit to size)", range=(0, None))),
        (O("diameter_m", "m", "required or checked diameter"), O("mode", None, "size / check"), O("Se_Pa", "Pa", "endurance limit used"),
         O("n_fatigue_DE_Goodman", "-", "fatigue safety factor"), O("n_yield", "-", "first-cycle yield factor"),
         O("von_mises_max_Pa", "Pa", "maximum von Mises stress")),
        ("solid round shaft", "DE-Goodman, Shigley eq. 7-7 and 7-8"),
        ("stress-concentration factors must be supplied",),
        "analytically verified", (STRUCT_TESTS, VAL)),
    ModelSpec(
        "bolted_joint", "Bolted tension joint", "machine", "1.0.0",
        (P("d", "m", "nominal bolt diameter", required=True, range=(0, None)),
         P("pitch", "m", "thread pitch", required=True, range=(0, None)),
         P("grip", "m", "clamped thickness", required=True, range=(0, None)),
         P("load_per_bolt", "N", "external separating load per bolt", required=True, range=(0, None)),
         T("property_class", "ISO 898-1 property class", ("4.6", "4.8", "5.8", "8.8", "9.8", "10.9", "12.9"), "8.8"),
         P("E_bolt", "Pa", "bolt Young's modulus", default=207e9, range=(0, None)),
         P("E_member", "Pa", "member Young's modulus", default=207e9, range=(0, None)),
         P("preload_fraction", "-", "preload as a fraction of proof load", default=0.75, range=(0, 1)),
         P("thread_length", "m", "threaded length in the grip", range=(0, None)),
         P("shear_per_bolt", "N", "shear load per bolt", default=0.0, range=(0, None))),
        (O("tensile_stress_area_m2", "m^2", "tensile stress area"), O("proof_strength_Pa", "Pa", "proof strength"), O("preload_N", "N", "preload"),
         O("bolt_stiffness_N_m", "N/m", "bolt stiffness"), O("member_stiffness_N_m", "N/m", "member stiffness (Wileman)"),
         O("joint_constant_C", "-", "joint constant"), O("bolt_load_N", "N", "bolt load"), O("member_load_N", "N", "member load"),
         O("n_proof_yield", "-", "yield factor"), O("n_load", "-", "load factor"), O("n_separation", "-", "separation factor"),
         O("n_fatigue_goodman", "-", "fatigue factor (Goodman)"), O("thread_endurance_Se_Pa", "Pa", "thread endurance limit")),
        ("one bolt or the share per bolt", "steel members (Wileman) unless E_member changes"),
        ("no prying, gasket or thermal loads",),
        "analytically verified", (STRUCT_TESTS, VAL)),
    # ------------------------------------------------------------------ design optimisation
    ModelSpec(
        "cantilever_optimisation", "Cantilever section sweep with Pareto front", "design", "1.1.0",
        (P("length", "m", "cantilever length", required=True, range=(0, None)),
         P("load", "N", "tip load", required=True, range=(0, None)),
         T("material", "material", _MATERIALS, "aluminium_6061_t6"),
         T("shape", "section shape", ("rectangle", "circle", "tube"), "rectangle"),
         S("sizes", "candidate dimensions {dimension: [values in m]} (default grid per shape)"),
         P("min_safety_factor", "-", "minimum safety factor against yield", default=2.0, range=(1, None)),
         P("max_deflection", "m", "maximum tip deflection", range=(0, None))),
        (O("problem", None, "problem statement"), O("inputs", None, "inputs used (SI)"),
         O("material_properties", None, "density (kg/m^3), E (Pa), yield (Pa)"), O("feasible", None, "candidates meeting the constraints"),
         O("best", None, "lightest feasible candidate"), O("pareto_front", None, "mass / safety-factor Pareto front"),
         O("assumptions", None, "assumptions of the evaluator")) + _OPT_PROVENANCE,
        ("each candidate evaluated with the cantilever beam formulas (small deflection, linear elastic)",),
        ("material properties are typical handbook values, not certificates", "only the candidates in the grid are searched"),
        "numerically verified", (STRUCT_TESTS, VAL), "non-domination of the Pareto front and monotonicity checks",
        changes=(("1.0.0", "first registered version"),
                 ("1.1.0", "results record the solver settings, the constraints and every infeasible candidate, including "
                           "invalid tube geometries that were skipped silently before (P3); numbers unchanged")),
        open_params=True),
    ModelSpec(
        "truss_sizing", "Truss member-area sweep", "design", "1.2.0",
        _TRUSS_PARAMS + (
            S("loads", "nodal loads {node: [Fx, Fy]} in N", required=True),
            P("areas", "m^2", "candidate member areas", kind="number_list", required=True, range=(0, None)),
            T("material", "material", _MATERIALS, "steel_s275"),
            P("min_safety_factor", "-", "minimum safety factor", default=2.0, range=(1, None)),
            P("max_displacement", "m", "maximum nodal displacement", range=(0, None))),
        (O("problem", None, "problem statement"), O("feasible", None, "candidates meeting the constraints"),
         O("best", None, "lightest feasible candidate"), O("pareto_front", None, "mass / safety-factor Pareto front"),
         O("material_properties", None, "density (kg/m^3), E (Pa), yield (Pa)")) + _OPT_PROVENANCE,
        ("each candidate evaluated with truss_stiffness", "Euler buckling of a solid round bar of the same area for compressed members"),
        ("one area per member group", "only the listed areas are searched"),
        "numerically verified", (STRUCT_TESTS, VAL), "non-domination of the Pareto front",
        changes=(("1.0.0", "first registered version"),
                 ("1.1.0", "results now hold the sweep (before, they were returned beside an empty results object, so "
                           "experiment records stored no outputs); numbers unchanged"),
                 ("1.2.0", "results record the solver settings, the constraints and every infeasible candidate (P3); numbers unchanged")),
        open_params=True),
    # ------------------------------------------------------------------ aerospace
    ModelSpec(
        "standard_atmosphere_1976", "U.S. Standard Atmosphere 1976 (0-86 km)", "aerospace", "1.1.0",
        (P("altitude_m", "m", "altitude; geometric unless altitude_type says geopotential", required=True, range=(0, 86000)),
         T("altitude_type", "how altitude_m is measured: geometric (height above sea level) or geopotential",
           ("geometric", "geopotential"), "geometric")),
        (O("altitude_m", "m", "altitude as given"), O("altitude_type", None, "geometric or geopotential (as interpreted)"),
         O("geometric_altitude_m", "m", "geometric altitude"), O("geopotential_altitude_m", "m", "geopotential altitude"),
         O("temperature_K", "K", "molecular-scale temperature"), O("pressure_Pa", "Pa", "pressure"), O("density_kg_m3", "kg/m^3", "density"),
         O("speed_of_sound_m_s", "m/s", "speed of sound"), O("dynamic_viscosity_Pa_s", "Pa s", "dynamic viscosity (Sutherland)"),
         O("gravity_m_s2", "m/s^2", "gravity at the geometric altitude"), O("layer", "-", "atmosphere layer index (0-6)")),
        ("dry air, constant molecular weight", "mid-latitude annual mean (a standard, not a forecast)"),
        ("0 to 86 km geometric (0 to 84,852 m geopotential) only",),
        "analytically verified", (AERO_TESTS, VAL), "published layer and table values",
        changes=(("1.0.0", "first registered version"),
                 ("1.1.0", "altitude_type (geometric | geopotential, default geometric as before) and both altitudes in the results")),
    ),
    ModelSpec(
        "isentropic", "Isentropic flow ratios", "aerospace", "1.0.0",
        (P("M", "-", "Mach number", required=True, range=(0, None)), _GAMMA),
        (O("M", "-", "Mach number"), O("T0_over_T", "-", "stagnation to static temperature"), O("p0_over_p", "-", "stagnation to static pressure"),
         O("rho0_over_rho", "-", "stagnation to static density"), O("A_over_Astar", "-", "area ratio to the sonic throat"),
         O("mach_angle_deg", "deg", "Mach angle (supersonic)")),
        _COMP_ASSUME, _COMP_LIMITS, "analytically verified", (AERO_TESTS, VAL), "NACA 1135 / textbook values"),
    ModelSpec(
        "normal_shock", "Normal shock", "aerospace", "1.0.0",
        (P("M1", "-", "upstream Mach number", required=True, range=(1, None)), _GAMMA),
        (O("M1", "-", "upstream Mach"), O("M2", "-", "downstream Mach"), O("p2_over_p1", "-", "static pressure ratio"),
         O("rho2_over_rho1", "-", "density ratio"), O("T2_over_T1", "-", "temperature ratio"), O("p02_over_p01", "-", "stagnation pressure ratio"),
         O("entropy_rise_over_R", "-", "entropy rise divided by the gas constant")),
        _COMP_ASSUME, _COMP_LIMITS, "analytically verified", (AERO_TESTS, VAL), "NACA 1135 / textbook values"),
    ModelSpec(
        "oblique_shock", "Oblique shock", "aerospace", "1.0.0",
        (P("M1", "-", "upstream Mach number", required=True, range=(1, None)),
         P("theta_deg", "deg", "flow deflection angle", required=True, range=(0, 90)),
         F("strong", "strong-shock solution instead of weak"), _GAMMA),
        (O("M1", "-", "upstream Mach"), O("theta_deg", "deg", "deflection"), O("beta_deg", "deg", "shock angle"), O("solution", None, "weak / strong"),
         O("M2", "-", "downstream Mach"), O("Mn1", "-", "upstream normal Mach"), O("p2_over_p1", "-", "pressure ratio"),
         O("rho2_over_rho1", "-", "density ratio"), O("T2_over_T1", "-", "temperature ratio"), O("p02_over_p01", "-", "stagnation pressure ratio"),
         O("theta_max_deg", "deg", "maximum deflection for an attached shock")),
        _COMP_ASSUME + ("two-dimensional planar",), _COMP_LIMITS + ("detached shock above theta_max (reported as an error)",),
        "analytically verified", (AERO_TESTS, VAL), "NACA 1135 / textbook values"),
    ModelSpec(
        "expansion_fan", "Prandtl-Meyer expansion", "aerospace", "1.0.0",
        (P("M1", "-", "upstream Mach number", required=True, range=(1, None)),
         P("turn_deg", "deg", "turning angle", required=True, range=(0, None)), _GAMMA),
        (O("M1", "-", "upstream Mach"), O("M2", "-", "downstream Mach"), O("nu1_deg", "deg", "upstream Prandtl-Meyer angle"),
         O("nu2_deg", "deg", "downstream Prandtl-Meyer angle"), O("p2_over_p1", "-", "pressure ratio"), O("T2_over_T1", "-", "temperature ratio"),
         O("rho2_over_rho1", "-", "density ratio"), O("mu1_deg", "deg", "upstream Mach angle"), O("mu2_deg", "deg", "downstream Mach angle")),
        _COMP_ASSUME + ("isentropic expansion",), _COMP_LIMITS, "analytically verified", (AERO_TESTS, VAL), "textbook values"),
    ModelSpec(
        "mach_sweep", "Normal-shock properties against Mach (plots)", "aerospace", "1.0.0",
        (P("M_max", "-", "largest upstream Mach number", default=5.0, range=(1.01, None)), _GAMMA),
        (O("gamma", "-", "ratio of specific heats"), O("points", "-", "number of Mach points")),
        _COMP_ASSUME, _COMP_LIMITS, "simulation tested", (LAB_TESTS,),
        "a sweep of normal_shock (analytically verified); the sweep itself is only run end to end", open_params=True),
    ModelSpec(
        "nozzle", "Ideal rocket nozzle", "aerospace", "1.0.0",
        (P("pc", "Pa", "chamber pressure", required=True, range=(0, None)),
         P("Tc", "K", "chamber temperature", required=True, range=(0, None)),
         P("gamma", "-", "ratio of specific heats of the exhaust", required=True, range=(1.0001, 1.7)),
         P("molar_mass", "kg/mol", "exhaust molar mass", required=True, range=(0, None)),
         P("throat_area", "m^2", "throat area", required=True, range=(0, None)),
         P("expansion_ratio", "-", "exit to throat area ratio", required=True, range=(1, None)),
         P("pa", "Pa", "ambient pressure", default=101325.0, range=(0, None)),
         P("eta_cstar", "-", "c* (combustion) efficiency", default=1.0, range=(0, 1)),
         P("eta_cf", "-", "thrust-coefficient (nozzle) efficiency", default=1.0, range=(0, 1))),
        (O("cstar_ideal_m_s", "m/s", "ideal characteristic velocity"), O("cstar_m_s", "m/s", "characteristic velocity with eta_cstar"),
         O("exit_mach", "-", "exit Mach number"), O("exit_pressure_Pa", "Pa", "exit pressure"), O("pc_over_pe", "-", "chamber to exit pressure"),
         O("exhaust_velocity_ideal_m_s", "m/s", "ideal exhaust velocity"), O("mass_flow_kg_s", "kg/s", "mass flow"),
         O("CF_ambient", "-", "thrust coefficient at pa"), O("thrust_ambient_N", "N", "thrust at pa"), O("isp_ambient_s", "s", "Isp at pa"),
         O("CF_sea_level", "-", "thrust coefficient at sea level"), O("thrust_sea_level_N", "N", "sea-level thrust"),
         O("isp_sea_level_s", "s", "sea-level Isp"), O("CF_vacuum", "-", "vacuum thrust coefficient"), O("thrust_vacuum_N", "N", "vacuum thrust"),
         O("isp_vacuum_s", "s", "vacuum Isp"), O("optimum_expansion_for_ambient", None, "true when pe matches pa")),
        ("quasi-one-dimensional isentropic flow", "frozen composition, one gamma and molar mass", "no divergence or boundary-layer loss"),
        ("not a measured engine", "flow separation (pe < 0.4 pa) makes the ideal thrust invalid (warned)"),
        "analytically verified", (AERO_TESTS, VAL), "thrust-coefficient limits and internal consistency"),
    ModelSpec(
        "nozzle_sweep", "Isp against expansion ratio (plots)", "aerospace", "1.0.0",
        (P("pc", "Pa", "chamber pressure", required=True, range=(0, None)),
         P("Tc", "K", "chamber temperature", required=True, range=(0, None)),
         P("gamma", "-", "ratio of specific heats", required=True, range=(1.0001, 1.7)),
         P("molar_mass", "kg/mol", "exhaust molar mass", required=True, range=(0, None)),
         P("throat_area", "m^2", "throat area", required=True, range=(0, None)),
         P("pa", "Pa", "ambient pressure", default=101325.0, range=(0, None)),
         P("eps_max", "-", "largest expansion ratio", default=100.0, range=(2, None))),
        (O("base", None, "the fixed nozzle inputs (SI)"),),
        ("ideal rocket (see nozzle)",), ("not a measured engine",), "simulation tested", (LAB_TESTS,),
        "a sweep of nozzle (analytically verified); the sweep itself is only run end to end", open_params=True),
    ModelSpec(
        "trajectory", "3-DOF point-mass trajectory (RK4)", "aerospace", "1.0.0",
        _VEHICLE + (S("cd0_mach", "drag table [[Mach, CD0], ...] (replaces cd0)"),) + _PROGRAMME + (
            P("dt", "s", "time step", default=0.05, range=(0, 1)),
            P("t_max", "s", "maximum simulated time", default=2000.0, range=(0, None)),
            F("flat", "flat Earth with constant gravity"), F("aero", "aerodynamic forces on", True)),
        (O("apogee_m", "m", "apogee altitude"), O("apogee_time_s", "s", "time of apogee"), O("apogee_downrange_m", "m", "downrange at apogee"),
         O("max_speed_m_s", "m/s", "maximum speed"), O("max_mach", "-", "maximum Mach number"), O("max_q_Pa", "Pa", "maximum dynamic pressure"),
         O("max_q_time_s", "s", "time of maximum dynamic pressure"), O("max_accel_m_s2", "m/s^2", "maximum tangential acceleration"),
         O("burnout_s", "s", "burnout time"), O("burnout_altitude_m", "m", "altitude at burnout"), O("burnout_speed_m_s", "m/s", "speed at burnout"),
         O("impact", None, "impact time (s), downrange (m) and speed (m/s), when reached"), O("steps", "-", "integration steps"),
         O("dt_s", "s", "time step used")),
        _TRAJ_COMMON, ("no wind, no Earth rotation, no attitude dynamics",),
        "analytically verified", (AERO_TESTS, VAL), "projectile, rocket equation, energy; 4th-order convergence (numerically verified)",
        open_params=True),
    ModelSpec(
        "trajectory_convergence", "Time-step refinement study (RK4)", "aerospace", "1.0.0",
        _VEHICLE + _PROGRAMME + (
            P("dts", "s", "time steps, largest first", kind="number_list", default=[0.4, 0.2, 0.1, 0.05], range=(0, 1)),
            T("quantity", "summary quantity to study (a trajectory output)", None, "apogee_m"),
            F("flat", "flat Earth with constant gravity"), F("aero", "aerodynamic forces on", True)),
        (O("dt", "s", "time steps"), O("apogee_m", "m", "the studied quantity per time step (the key is the `quantity` name)"),
         O("differences", None, "successive differences (unit of the quantity)"), O("observed_order", "-", "observed order of accuracy"),
         O("richardson_estimate", None, "Richardson-extrapolated value (unit of the quantity)"), O("note", None, "interpretation")),
        _TRAJ_COMMON + ("successive halving",), ("numerical error only; model error is not estimated",),
        "numerically verified", (AERO_TESTS, VAL), "RK4 shows 4th-order convergence", open_params=True),
    # ------------------------------------------------------------------ control
    ModelSpec(
        "control", "Closed-loop control sandbox (PID / state feedback)", "control", "1.0.0",
        (T("kind", "plant: attitude (rigid body, torque) or altitude (point mass, thrust)", ("attitude", "altitude"), "attitude"),
         _ctrl("inertia", {"attitude": "kg m^2", "altitude": "kg"}, "inertia J (attitude) or mass (altitude)", 0.05, (0, None)),
         _ctrl("u_max", {"attitude": "N m", "altitude": "N"}, "actuator limit: torque (attitude) or total thrust (altitude)", 0.5, (0, None)),
         _ctrl("rate_limit", {"attitude": "N m/s", "altitude": "N/s"}, "actuator rate limit", None, (0, None)),
         T("c_kind", "controller", ("pid", "state"), "pid"),
         _ctrl("c_Kp", {"attitude": "N m/rad", "altitude": "N/m"}, "proportional gain", 1.0, (0, None)),
         _ctrl("c_Ki", {"attitude": "N m/(rad s)", "altitude": "N/(m s)"}, "integral gain", 0.0, (0, None)),
         _ctrl("c_Kd", {"attitude": "N m s/rad", "altitude": "N s/m"}, "derivative (rate) gain", 0.2, (0, None)),
         P("c_Tf", "s", "derivative filter time constant", default=0.02, range=(0, None)),
         P("c_Ts", "s", "sample period", default=0.01, range=(0, 1)),
         _ctrl("reference", {"attitude": "rad", "altitude": "m"}, "step reference", 0.2),
         P("duration", "s", "simulated time", default=5.0, range=(0, None)),
         _ctrl("noise_std", {"attitude": "rad", "altitude": "m"}, "measurement noise standard deviation", 0.0, (0, None)),
         _ctrl("rate_noise_std", {"attitude": "rad/s", "altitude": "m/s"}, "rate-sensor noise standard deviation", 0.0, (0, None)),
         Param("delay_samples", "measurement delay in samples", "-", "integer", False, 0, (0, 1000)),
         _ctrl("disturbance", {"attitude": "N m", "altitude": "N"}, "step disturbance", 0.0),
         P("disturbance_time", "s", "time of the step disturbance", default=3.0, range=(0, None)),
         Param("seed", "random seed for the noise", "-", "integer", False, 1)),
        (O("metrics", None, "rise and settling time (s), overshoot (%), steady-state error, control effort, peaks"),
         O("discrete_stable", None, "every closed-loop eigenvalue inside the unit circle"),
         O("spectral_radius", "-", "largest closed-loop eigenvalue magnitude"),
         O("routh_hurwitz", None, "continuous-time Routh-Hurwitz check (PID on J s^2)")),
        ("linear plants integrated exactly per sample (zero-order hold)", "seeded Gaussian noise"),
        ("simulation only", "stability analysis ignores saturation, rate limits and noise"),
        "analytically verified", (AERO_TESTS, VAL), "second-order overshoot; discrete eigenvalues against Routh-Hurwitz (numerically verified)",
        open_params=True),
    # ------------------------------------------------------------------ arm
    ModelSpec(
        "arm_trajectory", "Robot-arm joint torques along a move", "arm", "1.0.0",
        (P("q_start_deg", "deg", "start joint angles [yaw, shoulder, elbow, wrist]", kind="number_list", required=True),
         P("q_end_deg", "deg", "end joint angles [yaw, shoulder, elbow, wrist]", kind="number_list", required=True),
         T("kind", "trajectory profile", ("trapezoid", "cubic", "quintic"), "trapezoid"),
         P("duration", "s", "move duration (default: from max_speed_dps)", range=(0, None)),
         P("max_speed_dps", "deg/s", "maximum joint speed", default=60.0, range=(0, None)),
         P("accel_fraction", "-", "fraction of the move spent accelerating (trapezoid)", default=0.25, range=(0, 0.5)),
         P("dt", "s", "time step", default=0.01, range=(0, 0.1)),
         P("payload_kg", "kg", "payload mass", default=0.0, range=(0, None)),
         T("servo", "servo model for every joint", ("SG90", "MG90S", "MG996R", "DS3218"), "MG996R"),
         S("servos", "servo model per joint {joint: model} (overrides servo)")),
        (O("joints", None, "per joint: peak and RMS torque (N m), speed (rad/s), servo margins"),
         O("feasible", None, "every joint within its servo limits"), O("flags", None, "limit violations"),
         O("duration_s", "s", "move duration"), O("assumptions", None, "assumptions of the evaluation")),
        ("recursive Newton-Euler dynamics", "rigid links with estimated masses"),
        ("physical parameters are provisional until measured", "no hardware is involved"),
        "analytically verified", (ARM_TESTS, VAL), "static case and pendulum; energy balance (numerically verified); physical validation awaiting",
        open_params=True),
    # ------------------------------------------------------------------ method
    ModelSpec(
        "uncertainty", "Uncertainty propagation (GUM and Monte Carlo)", "method", "1.0.0",
        (T("expression", "registered closed-form quantity",
           ("cantilever_tip_deflection", "bending_stress", "dynamic_pressure"), "cantilever_tip_deflection"),
         S("values", "input values {symbol: value} in SI (P N, L m, E Pa, I m^4, M N m, c m, rho kg/m^3, V m/s)", required=True),
         S("uncertainties", "standard uncertainties {symbol: u}, same units as the values"),
         Param("samples", "Monte Carlo samples", "-", "integer", False, 20000, (100, 10_000_000)),
         Param("seed", "random seed", "-", "integer", False, 0)),
        (O("linear", None, "GUM first-order result: value, combined and expanded uncertainty, sensitivities (unit of the expression)"),
         O("monte_carlo", None, "Monte Carlo mean, standard deviation and 95 % interval (unit of the expression)")),
        ("uncorrelated inputs", "normal input distributions (Monte Carlo)"),
        ("measurement and propagation uncertainty only; model-form error is not estimated",),
        "analytically verified", (LAB_TESTS, VAL), "power-law propagation; Monte Carlo against linear (numerically verified)",
        open_params=True),
)}


# ------------------------------------------------------------------ closed-form calculators (engineering.py), P3
# The engineering_calc calculators are registered here so there is one catalogue. Their numerical implementation stays
# in engineering.py (one copy); engineering_calc and the registry call the same functions. Two older calculators were
# duplicates of eng models and are now adapters over them (deprecated, replaced_by).
ENG_CALC_TESTS = "tests/test_engineering.py"
_CF_NOTE = "known-answer tests against textbook formulas worked by hand"
_CF_CHANGES = (("1.0.0", "registered in the eng catalogue (P3); the engineering_calc calculator is unchanged"),)
_BODY = T("body", "central body", ("earth", "moon", "mars"), "earth")
_CLOSED_FORM = (
    ModelSpec(
        "section_properties", "Cross-section properties", "structures", "1.0.0",
        (T("shape", "section shape", ("rectangle", "circle", "hollow_circle"), required=True),
         P("b", "m", "width (rectangle)", range=(0, None)), P("h", "m", "height (rectangle)", range=(0, None)),
         P("d", "m", "diameter (circle)", range=(0, None)), P("d_outer", "m", "outer diameter (hollow circle)", range=(0, None)),
         P("d_inner", "m", "inner diameter (hollow circle)", range=(0, None))),
        (O("area_m2", "m^2", "cross-section area"), O("I_m4", "m^4", "second moment of area about the bending axis"),
         O("J_m4", "m^4", "polar moment of area (exact for circles; Ix + Iy for a rectangle)"),
         O("c_m", "m", "distance from the neutral axis to the extreme fibre"), O("section_modulus_m3", "m^3", "elastic section modulus I / c")),
        ("homogeneous section", "bending about the horizontal centroidal axis"),
        ("J of a rectangle is Ix + Iy, not the torsion constant",),
        "analytically verified", (ENG_CALC_TESTS,), _CF_NOTE, changes=_CF_CHANGES, open_params=True),
    ModelSpec(
        "beam", "Beam reactions, moment and deflection (closed form)", "structures", "1.0.0",
        (T("support", "support case", ("simply_supported", "cantilever"), required=True),
         T("load", "load case", ("point", "udl"), required=True),
         P("length", "m", "span", required=True, range=(0, None)),
         Param("magnitude", "point load (N) or distributed load (N/m)", None, "number", True,
               unit_by=("load", {"point": "N", "udl": "N/m"})),
         P("E", "Pa", "Young's modulus", required=True, range=(0, None)),
         P("I", "m^4", "second moment of area", required=True, range=(0, None)),
         P("position", "m", "point-load position from the left support (default: midspan / free end)", range=(0, None))),
        (O("reaction_left_N", "N", "left (or fixed-end) reaction"), O("reaction_right_N", "N", "right reaction"),
         O("max_moment_Nm", "N m", "largest bending moment"), O("deflection_under_load_m", "m", "deflection at the load point"),
         O("max_deflection_m", "m", "largest deflection"), O("span_to_deflection_ratio", "-", "length / max deflection")),
        ("linear elastic", "small deflections", "Euler-Bernoulli bending", "prismatic beam"),
        ("single load case; use frame for combinations, continuous beams or other supports",),
        "analytically verified", (ENG_CALC_TESTS, STRUCT_TESTS), _CF_NOTE + "; cross-checked against frame", changes=_CF_CHANGES),
    ModelSpec(
        "bending_stress", "Bending stress", "structures", "1.0.0",
        (P("moment", "N m", "bending moment", required=True), P("I", "m^4", "second moment of area", required=True, range=(0, None)),
         P("c", "m", "distance from the neutral axis", required=True, range=(0, None))),
        (O("sigma_Pa", "Pa", "bending stress M c / I"),),
        ("linear elastic", "plane sections remain plane"), ("no stress concentration",),
        "analytically verified", (ENG_CALC_TESTS,), _CF_NOTE, changes=_CF_CHANGES),
    ModelSpec(
        "safety_factor", "Factor of safety", "machine", "1.0.0",
        (P("strength", "Pa", "allowable strength (same unit as the stress)", required=True, range=(0, None)),
         P("stress", "Pa", "working stress", required=True)),
        (O("factor_of_safety", "-", "strength / stress"),),
        ("strength and stress of the same kind (e.g. yield vs von Mises)",), ("deterministic; no scatter or reliability",),
        "analytically verified", (ENG_CALC_TESTS,), _CF_NOTE, changes=_CF_CHANGES),
    ModelSpec(
        "torsion_shear", "Shaft torsional shear stress", "machine", "1.0.0",
        (P("torque", "N m", "applied torque", required=True), P("d", "m", "outer diameter", required=True, range=(0, None)),
         P("d_inner", "m", "inner diameter (0 for a solid shaft)", default=0.0, range=(0, None))),
        (O("tau_max_Pa", "Pa", "largest shear stress T r / J"), O("J_m4", "m^4", "polar moment of area")),
        ("circular shaft", "linear elastic"), ("no stress concentration at keyways or shoulders",),
        "analytically verified", (ENG_CALC_TESTS,), _CF_NOTE, changes=_CF_CHANGES),
    ModelSpec(
        "euler_buckling", "Euler column buckling", "structures", "1.0.0",
        (P("E", "Pa", "Young's modulus", required=True, range=(0, None)), P("I", "m^4", "smallest second moment of area", required=True, range=(0, None)),
         P("length", "m", "column length", required=True, range=(0, None)),
         T("end_condition", "end conditions", ("pinned_pinned", "fixed_free", "fixed_pinned", "fixed_fixed"), "pinned_pinned")),
        (O("critical_load_N", "N", "critical load pi^2 E I / (K L)^2"), O("effective_length_factor_K", "-", "effective-length factor")),
        ("slender, initially straight column", "linear elastic", "concentric load"),
        ("no inelastic (Johnson) buckling: unsafe for short columns", "theoretical K values"),
        "analytically verified", (ENG_CALC_TESTS,), _CF_NOTE, changes=_CF_CHANGES),
    ModelSpec(
        "plane_stress", "Plane stress: principal stresses and von Mises", "machine", "1.0.0",
        (P("sigma_x", "Pa", "normal stress x", required=True), P("sigma_y", "Pa", "normal stress y", required=True),
         P("tau_xy", "Pa", "shear stress", required=True)),
        (O("sigma_1_Pa", "Pa", "largest principal stress"), O("sigma_2_Pa", "Pa", "smallest principal stress"),
         O("tau_max_Pa", "Pa", "largest in-plane shear stress"), O("principal_angle_deg", "deg", "angle to the first principal axis"),
         O("von_mises_Pa", "Pa", "von Mises equivalent stress")),
        ("plane stress (sigma_z = 0)", "linear elastic"), ("in-plane maximum shear only",),
        "analytically verified", (ENG_CALC_TESTS,), _CF_NOTE, changes=_CF_CHANGES),
    ModelSpec(
        "thermal_expansion", "Linear thermal expansion", "structures", "1.0.0",
        (P("length", "m", "original length", required=True, range=(0, None)), P("alpha", "1/K", "coefficient of thermal expansion", required=True),
         P("delta_T", "K", "temperature change (a difference: K or degR)", required=True, difference=True)),
        (O("delta_L_m", "m", "change in length alpha L dT"),),
        ("constant alpha over the range", "free expansion"), ("no thermal stress when restrained",),
        "analytically verified", (ENG_CALC_TESTS,), _CF_NOTE, changes=_CF_CHANGES),
    ModelSpec(
        "lift", "Aerodynamic lift", "aerospace", "1.0.0",
        (P("density", "kg/m^3", "air density", required=True, range=(0, None)), P("speed", "m/s", "airspeed", required=True, range=(0, None)),
         P("area", "m^2", "reference (wing) area", required=True, range=(0, None)), P("cl", "-", "lift coefficient", required=True)),
        (O("lift_N", "N", "lift q S CL"), O("dynamic_pressure_Pa", "Pa", "dynamic pressure 0.5 rho V^2")),
        ("incompressible dynamic pressure",), ("CL must come from data for the configuration and Reynolds number",),
        "analytically verified", (ENG_CALC_TESTS,), _CF_NOTE, changes=_CF_CHANGES),
    ModelSpec(
        "stall_speed", "Stall speed", "aerospace", "1.0.0",
        (P("weight_N", "N", "aircraft weight", required=True, range=(0, None)), P("density", "kg/m^3", "air density", required=True, range=(0, None)),
         P("area", "m^2", "wing area", required=True, range=(0, None)), P("cl_max", "-", "maximum lift coefficient", required=True, range=(0, None))),
        (O("stall_speed_m_s", "m/s", "level-flight stall speed sqrt(2 W / (rho S CLmax))"),),
        ("level, unaccelerated flight", "lift = weight"), ("no load factor, power or ground effect",),
        "analytically verified", (ENG_CALC_TESTS,), _CF_NOTE, changes=_CF_CHANGES),
    ModelSpec(
        "reynolds_number", "Reynolds number", "aerospace", "1.0.0",
        (P("density", "kg/m^3", "fluid density", required=True, range=(0, None)), P("speed", "m/s", "flow speed", required=True, range=(0, None)),
         P("length", "m", "characteristic length", required=True, range=(0, None)),
         P("viscosity", "Pa s", "dynamic viscosity", required=True, range=(0, None))),
        (O("reynolds", "-", "rho V L / mu"),),
        ("Newtonian fluid",), ("the characteristic length must match the correlation it is used with",),
        "analytically verified", (ENG_CALC_TESTS,), _CF_NOTE, changes=_CF_CHANGES),
    ModelSpec(
        "circular_orbit", "Circular orbit", "aerospace", "1.0.0",
        (P("altitude_m", "m", "altitude above the mean radius", required=True, range=(0, None)), _BODY),
        (O("radius_m", "m", "orbit radius"), O("speed_m_s", "m/s", "circular speed"), O("period_s", "s", "orbital period"),
         O("escape_speed_m_s", "m/s", "escape speed at that radius")),
        ("two-body, point-mass gravity",), ("no J2, drag or third bodies",),
        "analytically verified", (ENG_CALC_TESTS,), _CF_NOTE, changes=_CF_CHANGES),
    ModelSpec(
        "vis_viva", "Orbital speed (vis-viva)", "aerospace", "1.0.0",
        (P("radius_m", "m", "distance from the body's centre", required=True, range=(0, None)),
         P("semi_major_axis_m", "m", "orbit semi-major axis", required=True), _BODY),
        (O("speed_m_s", "m/s", "speed sqrt(mu (2/r - 1/a))"),),
        ("two-body, point-mass gravity",), ("no perturbations",),
        "analytically verified", (ENG_CALC_TESTS,), _CF_NOTE, changes=_CF_CHANGES),
    ModelSpec(
        "hohmann", "Hohmann transfer", "aerospace", "1.0.0",
        (P("altitude_1_m", "m", "initial circular-orbit altitude", required=True, range=(0, None)),
         P("altitude_2_m", "m", "final circular-orbit altitude", required=True, range=(0, None)), _BODY),
        (O("delta_v1_m_s", "m/s", "first burn"), O("delta_v2_m_s", "m/s", "second burn"), O("total_delta_v_m_s", "m/s", "sum of the burns"),
         O("transfer_time_s", "s", "half the transfer-orbit period"), O("transfer_semi_major_axis_m", "m", "transfer-orbit semi-major axis")),
        ("coplanar circular orbits", "impulsive burns", "two-body gravity"), ("no plane change, finite burns or losses",),
        "analytically verified", (ENG_CALC_TESTS,), _CF_NOTE, changes=_CF_CHANGES),
    ModelSpec(
        "rocket_equation", "Ideal rocket equation", "aerospace", "1.0.0",
        (P("isp_s", "s", "specific impulse", required=True, range=(0, None)), P("mass_initial_kg", "kg", "initial mass", range=(0, None)),
         P("mass_final_kg", "kg", "final (burn-out) mass", range=(0, None)), P("delta_v_m_s", "m/s", "required delta-v (instead of the masses)", range=(0, None))),
        (O("delta_v_m_s", "m/s", "ideal delta-v Isp g0 ln(m0/mf) (when masses are given)"), O("mass_ratio", "-", "m0 / mf"),
         O("propellant_fraction", "-", "1 - mf / m0"), O("exhaust_velocity_m_s", "m/s", "Isp g0")),
        ("no gravity or drag losses", "constant Isp"), ("an upper bound on real delta-v; use trajectory for losses",),
        "analytically verified", (ENG_CALC_TESTS,), _CF_NOTE, changes=_CF_CHANGES),
    # retired duplicates: kept as adapters so engineering_calc callers keep working
    ModelSpec(
        "isa_atmosphere", "International Standard Atmosphere to 20 km (adapter)", "aerospace", "1.1.0",
        (P("altitude_m", "m", "altitude (geopotential unless altitude_type says geometric)", required=True, range=(0, 20000)),
         T("altitude_type", "how altitude_m is read", ("geopotential", "geometric"), "geopotential")),
        (O("temperature_K", "K", "temperature"), O("pressure_Pa", "Pa", "pressure"), O("density_kg_m3", "kg/m^3", "density"),
         O("speed_of_sound_m_s", "m/s", "speed of sound"), O("dynamic_viscosity_Pa_s", "Pa s", "dynamic viscosity (Sutherland)"),
         O("altitude_type", None, "how altitude_m was read"), O("geopotential_altitude_m", "m", "geopotential altitude used")),
        ("standard day", "dry air"), ("0 to 20 km only",),
        "analytically verified", (ENG_CALC_TESTS, AERO_TESTS), "ISA table values; identical to standard_atmosphere_1976 below 20 km",
        deprecated=True, replaced_by="standard_atmosphere_1976",
        deprecation_note="computed by standard_atmosphere_1976 since P3; kept for engineering_calc callers",
        changes=(("1.0.0", "own ISA implementation in engineering.py"),
                 ("1.1.0", "computed by standard_atmosphere_1976 (P3); results agree with 1.0.0 to 1.2e-6 relative"))),
    ModelSpec(
        "truss", "Determinate 2-D truss (adapter)", "structures", "1.1.0",
        _TRUSS_PARAMS[:2] + (S("supports", "supports {node: 'pin' | 'roller' | 'roller_x'}", required=True),
                             S("loads", "nodal loads {node: [Fx, Fy]} in N", required=True)),
        (O("member_forces_N", "N", "axial force per member (tension positive)"), O("member_state", None, "tension / compression / zero-force"),
         O("reactions_N", "N", "support reactions {'A.Rx': ..., 'A.Ry': ...}")),
        ("pin joints", "loads at joints only", "statically determinate"),
        ("refuses indeterminate trusses; use truss_stiffness for those",),
        "analytically verified", (ENG_CALC_TESTS, STRUCT_TESTS), "hand solutions by the method of joints",
        deprecated=True, replaced_by="truss_stiffness",
        deprecation_note="solved by truss_stiffness since P3; kept for engineering_calc callers",
        changes=(("1.0.0", "method of joints in engineering.py"),
                 ("1.1.0", "solved by truss_stiffness (P3); same forces and reactions to 1e-12 relative"))),
)
SPECS.update({s.id: s for s in _CLOSED_FORM})


# ------------------------------------------------------------------ studies over any registered model (eng/studies.py), P4
# A study only runs registered models and arranges their results; the numbers it reports carry the validation class of
# the model it ran (results.model_validation). The class below is that of the study method itself.
STUDY_TESTS = "tests/test_eng_studies.py"
_STUDY_COMMON = (T("model", "the registered model to study", required=True),
                 S("base", "the model's inputs, as for a normal run ({\"value\", \"unit\"} allowed); defaults otherwise"))
_STUDY_OUT = (O("model", None, "the model that was run"), O("model_version", None, "its version"),
              O("model_validation", None, "validation class of the model that produced every number"))
_STUDY_LIMITS = ("only as good as the model it runs; its assumptions and limitations apply",
                 "inputs that are not numbers cannot be varied")
_STUDIES = (
    ModelSpec(
        "parameter_sweep", "Parameter sweep with Pareto front", "method", "1.0.0",
        _STUDY_COMMON + (
            T("parameter", "numeric input to vary", required=True),
            P("values", "-", "values to run, in the parameter's declared unit", kind="number_list"),
            P("start", "-", "first value (with stop and points), in the parameter's declared unit"),
            P("stop", "-", "last value, in the parameter's declared unit"),
            Param("points", "number of values between start and stop", "-", "integer", False, 11, (2, 200)),
            T("scale", "spacing between start and stop", ("linear", "log"), "linear"),
            S("outputs", "output names to keep (default: every numeric output, up to 12)"),
            S("pareto", "objectives for a Pareto front {output: 'min' | 'max'} (two or more)")),
        _STUDY_OUT + (
            O("parameter", None, "the varied input"), O("parameter_unit", None, "its unit"),
            O("points", "-", "values requested"), O("evaluated", "-", "values the model ran"),
            O("outputs", None, "the outputs kept, with their units"),
            O("table", None, "one row per value: the value and each chosen output (units: parameter_unit, outputs)"),
            O("failed", None, "values the model refused, with its reason"),
            O("pareto_objectives", None, "the Pareto objectives (output, min | max)"),
            O("pareto_front", None, "values on the Pareto front of the chosen objectives")),
        ("only the swept parameter changes; every other input is held",),
        _STUDY_LIMITS + ("a sweep samples the values given; it does not find an optimum between them",),
        "analytically verified", (STUDY_TESTS,), "sweep of a closed-form model against its formula; Pareto front against a hand-worked set",
        open_params=True),
    ModelSpec(
        "sensitivity", "Local sensitivity (one at a time)", "method", "1.0.0",
        _STUDY_COMMON + (
            S("parameters", "numeric inputs to perturb (default: every numeric input with a value)"),
            S("outputs", "output names (default: every numeric output, up to 12)"),
            P("rel_step", "-", "relative step for the central difference", default=1e-3, range=(1e-8, 0.1))),
        _STUDY_OUT + (
            O("sensitivities", None, "per input and output: derivative (output unit per input unit) and normalised sensitivity (-), ranked"),
            O("base_outputs", None, "the outputs at the base point"), O("rel_step", "-", "relative step used"),
            O("method", None, "how the derivatives were taken"), O("runs", "-", "model runs made")),
        ("local, linear behaviour around the base point",),
        _STUDY_LIMITS + ("interactions between inputs are not captured (one input at a time)",),
        "analytically verified", (STUDY_TESTS,), "power-law model: normalised sensitivities equal the exponents",
        open_params=True),
    ModelSpec(
        "model_uncertainty", "Uncertainty through a registered model (GUM and Monte Carlo)", "method", "1.0.0",
        _STUDY_COMMON + (
            T("output", "output whose uncertainty is wanted", required=True),
            S("uncertainties", "standard uncertainty per input {input: u}, in the input's declared unit", required=True),
            Param("samples", "Monte Carlo samples", "-", "integer", False, 2000, (100, 5000)),
            Param("seed", "random seed (same seed, same result)", "-", "integer", False, 0),
            S("distribution", "per input 'normal' (default) or 'uniform'")),
        _STUDY_OUT + (
            O("output", None, "the output studied"), O("output_unit", None, "its unit"),
            O("inputs", None, "each uncertain input: value, standard uncertainty, unit"),
            O("linear", None, "GUM first order: value, standard uncertainty, sensitivities, contributions (unit: output_unit)"),
            O("monte_carlo", None, "Monte Carlo mean, standard deviation and 95 % interval (unit: output_unit)"),
            O("agreement", "-", "relative difference between the two standard uncertainties")),
        ("uncorrelated inputs", "normal input distributions unless stated"),
        _STUDY_LIMITS + ("model-form error is not estimated; only the stated input uncertainties are propagated",),
        "analytically verified", (STUDY_TESTS,), "linear model: both methods against the closed-form standard uncertainty",
        open_params=True),
)
SPECS.update({s.id: s for s in _STUDIES})


def check(spec: ModelSpec) -> list:
    """Completeness problems of one spec (empty when complete). Used by the tests and the doc generator."""
    probs = []
    if not spec.title or not spec.category or not spec.version:
        probs.append("title, category and version are required")
    if spec.validation not in STATUSES:
        probs.append(f"validation must be one of {STATUSES}")
    if spec.validation == "hardware tested":
        probs.append("no registered model has hardware evidence")
    if not spec.evidence:
        probs.append("evidence is required")
    if not spec.assumptions or not spec.limitations:
        probs.append("assumptions and limitations are required")
    if spec.deprecated and not (spec.replaced_by or spec.deprecation_note):
        probs.append("a deprecated model needs replaced_by or a deprecation note")
    for p in spec.params:
        if p.kind not in KINDS:
            probs.append(f"{p.name}: unknown kind {p.kind}")
        if not p.description:
            probs.append(f"{p.name}: description missing")
        if p.kind in ("number", "integer", "number_list") and not (p.unit or p.unit_by):
            probs.append(f"{p.name}: a number needs a unit ('-' when dimensionless)")
    for o in spec.outputs:
        if not o.description:
            probs.append(f"output {o.name}: description missing")
    return probs
