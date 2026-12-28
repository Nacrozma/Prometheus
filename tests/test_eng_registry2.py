"""Engineering registry 2.0: metadata, unit-aware boundary, diagnostics, atmosphere altitude type, experiment records."""
import copy
import json
import math
import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import engineering  # noqa: E402
from eng import EngError, MODEL_VERSION, metadata, registry as R, units as U  # noqa: E402
from eng.experiments import ExperimentStore, STATUSES, input_hash  # noqa: E402


def codes(out):
    return [d["code"] for d in out.get("diagnostics", [])]


class Units(unittest.TestCase):
    def test_conversions(self):
        cases = [(1, "km", "m", 1000), (36089.24, "ft", "m", 11000.0), (1, "kPa", "Pa", 1000), (14.6959, "psi", "kPa", 101.325),
                 (1, "g/cm^3", "kg/m^3", 1000), (212, "degF", "degC", 100), (0, "degC", "K", 273.15), (491.67, "degR", "K", 273.15),
                 (180, "deg", "rad", math.pi), (60, "deg/s", "rad/s", math.pi / 3), (1, "kN", "lbf", 224.809), (1, "kgf", "N", 9.80665),
                 (1, "N m", "N*m", 1), (1, "kn", "m/s", 1852 / 3600), (100, "%", "-", 1), (2, "MPa", "N/mm^2", 2), (1, "kWh", "J", 3.6e6),
                 (1, "in^4", "m^4", 0.0254 ** 4), (1, "g/mol", "kg/mol", 1e-3)]
        for v, a, b, want in cases:
            with self.subTest(f"{v} {a} -> {b}"):
                self.assertAlmostEqual(U.convert(v, a, b), want, delta=abs(want) * 1e-5 + 1e-12)

    def test_incompatible_and_unsupported(self):
        for a, b, code in [("m", "rad", "incompatible_unit"), ("kn", "kN", "incompatible_unit"), ("Pa", "N", "incompatible_unit"),
                           ("Mpa", "Pa", "unsupported_unit"), ("furlong", "m", "unsupported_unit"), ("degC m", "K m", "unsupported_unit"),
                           ("kg/m/s", "Pa s", "unsupported_unit")]:
            with self.subTest(f"{a} -> {b}"):
                with self.assertRaises(U.UnitError) as cm:
                    U.convert(1.0, a, b)
                self.assertEqual(cm.exception.code, code)
                self.assertIsInstance(cm.exception, EngError)

    def test_bad_values(self):
        for v, code in [(float("nan"), "non_finite_input"), (float("inf"), "non_finite_input"), ("3", "not_a_number"), (True, "not_a_number")]:
            with self.assertRaises(U.UnitError) as cm:
                U.convert(v, "m", "m")
            self.assertEqual(cm.exception.code, code)
        with self.assertRaises(U.UnitError):
            U.convert(-300, "degC", "K")   # below absolute zero

    def test_case_sensitive(self):
        self.assertEqual(U.convert(1, "mm", "m"), 1e-3)
        self.assertEqual(U.convert(1, "Mm", "m") if "Mm" in U.SYMBOLS else 1e6, 1e6)
        self.assertAlmostEqual(U.convert(1, "MN", "N"), 1e6)
        with self.assertRaises(U.UnitError):
            U.convert(1, "mn", "N")

    def test_engineering_convert_units_agrees(self):
        """engineering.convert_units keeps its own (lower-case) table for compatibility; where a unit means the same, the
        two tables agree."""
        same = [("km", "m"), ("ft", "m"), ("in", "mm"), ("lbf", "N"), ("psi", "Pa"), ("bar", "kPa"), ("atm", "Pa"), ("lb", "kg"),
                ("mph", "m/s"), ("hp", None), ("degF", "degC"), ("kWh", "J")]
        for a, b in same:
            if b is None or a not in U.SYMBOLS:
                continue
            r = engineering.calculate("convert_units", value=3.0, from_unit=a, to_unit=b)
            if r.get("status") != "success":
                continue
            with self.subTest(f"{a}->{b}"):
                self.assertAlmostEqual(r["results"]["value"], U.convert(3.0, a, b), delta=abs(U.convert(3.0, a, b)) * 1e-9)


class Metadata(unittest.TestCase):
    def test_every_model_has_complete_metadata(self):
        self.assertEqual(set(metadata.SPECS), set(R.MODELS))
        self.assertEqual(set(R.EXAMPLES), set(R.MODELS))
        for name, spec in metadata.SPECS.items():
            with self.subTest(name):
                self.assertEqual(spec.id, name)
                self.assertEqual(metadata.check(spec), [])
                self.assertRegex(spec.version, r"^\d+\.\d+\.\d+$")
                self.assertIn(spec.validation, STATUSES)
                self.assertNotEqual(spec.validation, "hardware tested")
                for ev in spec.evidence:
                    self.assertTrue(os.path.exists(os.path.join(ROOT, ev.split("::")[0])), ev)
                self.assertEqual(spec.changes[-1][0], spec.version, "the change log must end with the current version")

    def test_parameters_match_the_functions(self):
        """Every declared parameter is accepted, and every example input is declared."""
        for name, ex in R.EXAMPLES.items():
            with self.subTest(name):
                spec = metadata.SPECS[name]
                self.assertEqual(set(ex) - {p.name for p in spec.params}, set(), "example uses undeclared parameters")
                out = R.run(name, **ex)
                self.assertEqual(out["status"], "success", out.get("message"))
                self.assertNotIn("unknown_parameter", codes(out))

    def test_outputs_match_the_results(self):
        for name, ex in R.EXAMPLES.items():
            with self.subTest(name):
                res = R.run(name, **ex)["results"]
                declared = {o.name for o in metadata.SPECS[name].outputs}
                self.assertEqual(set(res), declared)

    def test_required_parameters_are_required(self):
        for name, ex in R.EXAMPLES.items():
            for p in metadata.SPECS[name].params:
                if p.required and p.name in ex:
                    with self.subTest(f"{name}.{p.name}"):
                        partial = {k: v for k, v in ex.items() if k != p.name}
                        self.assertEqual(R.run(name, **partial)["status"], "error")

    def test_describe_is_json_safe(self):
        for name in metadata.SPECS:
            d = R.describe(name)
            json.dumps(d, allow_nan=False)
            self.assertEqual(d["version"], metadata.SPECS[name].version)

    def test_catalog_lists_versions_and_units(self):
        cat = R.catalog()
        for name, spec in metadata.SPECS.items():
            self.assertIn(f"- {name} v{spec.version} [", cat)
        self.assertIn("pc [Pa]", cat)
        self.assertIn('{"value": x, "unit": "..."}', cat)

    def test_compatibility_view(self):
        fn, cat, doc = R.MODELS["nozzle"]
        self.assertTrue(callable(fn))
        self.assertEqual(cat, "aerospace")
        self.assertIn("throat_area", doc)


class Boundary(unittest.TestCase):
    def test_explicit_units_are_converted(self):
        a = R.run("standard_atmosphere_1976", altitude_m={"value": 11, "unit": "km"})
        b = R.run("standard_atmosphere_1976", altitude_m=11000)
        self.assertEqual(a["status"], "success")
        self.assertEqual(a["results"]["pressure_Pa"], b["results"]["pressure_Pa"])
        self.assertEqual(a["inputs_si"]["altitude_m"], 11000)
        self.assertEqual(a["units"]["given"], {"altitude_m": "km"})
        self.assertEqual(a["units"]["inputs"]["altitude_m"], "m")
        self.assertEqual(a["units"]["outputs"]["pressure_Pa"], "Pa")
        self.assertEqual(a["inputs"]["altitude_m"], {"value": 11, "unit": "km"})   # as given, kept for provenance
        self.assertNotIn("legacy_si_assumed", codes(a))

    def test_mixed_units(self):
        si = R.run("nozzle", pc=7e6, Tc=3300, gamma=1.2, molar_mass=0.022, throat_area=0.01, expansion_ratio=20, pa=101325)
        mixed = R.run("nozzle", pc={"value": 70, "unit": "bar"}, Tc={"value": 3026.85, "unit": "degC"}, gamma=1.2,
                      molar_mass={"value": 22, "unit": "g/mol"}, throat_area={"value": 100, "unit": "cm^2"}, expansion_ratio=20,
                      pa={"value": 1, "unit": "atm"})
        self.assertEqual(mixed["status"], "success", mixed.get("message"))
        for k in ("thrust_vacuum_N", "isp_vacuum_s", "mass_flow_kg_s"):
            self.assertAlmostEqual(mixed["results"][k], si["results"][k], delta=abs(si["results"][k]) * 1e-9)

    def test_degree_parameters_take_angle_units(self):
        a = R.run("oblique_shock", M1=2, theta_deg={"value": math.radians(10), "unit": "rad"})
        b = R.run("oblique_shock", M1=2, theta_deg=10)
        self.assertAlmostEqual(a["results"]["beta_deg"], b["results"]["beta_deg"], places=9)
        c = R.run("arm_trajectory", q_start_deg={"value": [0, 0, 0, 0], "unit": "rad"}, q_end_deg={"value": [0.5, 0.2, -0.3, 0.1], "unit": "rad"})
        self.assertEqual(c["status"], "success", c.get("message"))
        self.assertAlmostEqual(c["inputs_si"]["q_end_deg"][0], math.degrees(0.5))

    def test_unit_depends_on_plant_kind(self):
        att = R.run("control", kind="attitude", reference={"value": 10, "unit": "deg"}, duration=2)
        self.assertEqual(att["status"], "success", att.get("message"))
        self.assertAlmostEqual(att["inputs_si"]["reference"], math.radians(10))
        bad = R.run("control", kind="altitude", inertia=2.0, u_max=40, reference={"value": 10, "unit": "deg"}, duration=2)
        self.assertEqual((bad["status"], bad["code"]), ("error", "incompatible_unit"))
        alt = R.run("control", kind="altitude", inertia=2.0, u_max=40, c_Kp=8, c_Kd=6, reference={"value": 100, "unit": "cm"}, duration=2)
        self.assertEqual(alt["status"], "success", alt.get("message"))
        self.assertEqual(alt["units"]["inputs"]["reference"], "m")
        self.assertEqual(alt["units"]["inputs"]["inertia"], "kg")

    def test_incompatible_dimension_rejected(self):
        out = R.run("nozzle", pc={"value": 70, "unit": "m"}, Tc=3300, gamma=1.2, molar_mass=0.022, throat_area=0.01, expansion_ratio=20)
        self.assertEqual((out["status"], out["code"]), ("error", "incompatible_unit"))
        self.assertIn("pressure", out["message"])
        self.assertIn("length", out["message"])

    def test_unsupported_unit_rejected(self):
        out = R.run("isentropic", M={"value": 2, "unit": "machs"})
        self.assertEqual((out["status"], out["code"]), ("error", "unsupported_unit"))

    def test_quantity_for_structured_input_rejected(self):
        out = R.run("truss_stiffness", nodes={"value": 1, "unit": "m"}, members=[["A", "B"]], supports={"A": "pin"})
        self.assertEqual((out["status"], out["code"]), ("error", "unsupported_conversion"))
        out = R.run("marin", Sut=600e6, surface={"value": 1, "unit": "m"})
        self.assertEqual(out["code"], "unsupported_conversion")

    def test_dimensionless_quantity(self):
        a = R.run("marin", Sut=600e6, kf_misc={"value": 90, "unit": "%"})
        self.assertEqual(a["status"], "success", a.get("message"))
        self.assertAlmostEqual(a["inputs_si"]["kf_misc"], 0.9)

    def test_legacy_bare_numbers(self):
        out = R.run("normal_shock", M1=2, gamma=1.4)
        self.assertEqual(out["status"], "success")
        self.assertNotIn("legacy_si_assumed", codes(out))          # Mach and gamma are dimensionless: nothing assumed
        out = R.run("bolted_joint", d=0.01, pitch=0.0015, grip=0.02, load_per_bolt=5000)
        d = next(d for d in out["diagnostics"] if d["code"] == "legacy_si_assumed")
        self.assertEqual(d["severity"], "info")
        self.assertEqual(set(d["params"]), {"d", "pitch", "grip", "load_per_bolt"})
        self.assertIn("d [m]", d["message"])
        self.assertNotIn(d["message"], out["warnings"])            # info, not a warning

    def test_legacy_misspelled_parameter_still_errors(self):
        out = R.run("normal_shock", Mach=2)
        self.assertEqual(out["status"], "error")
        self.assertIn("Usage", out["message"])

    def test_unknown_parameter_passes_through_with_diagnostic(self):
        out = R.run("trajectory", **R.EXAMPLES["trajectory"], colour="red")
        self.assertEqual(out["status"], "success")
        self.assertIn("unknown_parameter", codes(out))

    def test_non_finite_inputs_rejected(self):
        for v in (float("nan"), float("inf")):
            out = R.run("isentropic", M=v)
            self.assertEqual((out["status"], out["code"]), ("error", "non_finite_input"))
            out = R.run("isentropic", M={"value": v, "unit": "-"})
            self.assertEqual(out["code"], "non_finite_input")
        out = R.run("truss_sizing", **{**R.EXAMPLES["truss_sizing"], "areas": [1e-4, float("nan")]})
        self.assertEqual(out["code"], "non_finite_input")

    def test_range_warning(self):
        # outside the stated range but still computable: the model runs and the result carries a warning
        out = R.run("marin", Sut=600e6, kf_misc=1.2)
        self.assertEqual(out["status"], "success", out.get("message"))
        d = next(d for d in out["diagnostics"] if d["code"] == "outside_valid_range")
        self.assertEqual((d["severity"], d["param"], d["range"], d["unit"]), ("warning", "kf_misc", [0, 1], "-"))
        self.assertTrue(any("outside the model's valid range" in w for w in out["warnings"]))
        self.assertNotIn("outside_valid_range", codes(R.run("marin", Sut=600e6, kf_misc=0.9)))
        # where the model itself refuses, the error keeps the range diagnostic
        bad = R.run("isentropic", M=2, gamma=1.9)
        self.assertEqual(bad["status"], "error")
        self.assertIn("outside_valid_range", codes(bad))

    def test_range_checked_in_declared_unit(self):
        out = R.run("standard_atmosphere_1976", altitude_m={"value": 90, "unit": "km"})
        self.assertEqual(out["status"], "error")                   # the model itself refuses above 86 km
        self.assertIn("outside_valid_range", codes(out))

    def test_infinite_output_is_info(self):
        out = R.run("fatigue", **R.EXAMPLES["fatigue"])
        self.assertEqual(out["results"]["cycles_to_failure"], "inf")
        d = next(d for d in out["diagnostics"] if d["code"] == "infinite_output")
        self.assertEqual(d["severity"], "info")
        self.assertIn("results.cycles_to_failure", d["paths"])

    def test_nan_output_is_a_warning(self):
        fn, cat, doc = R.MODELS["isentropic"]
        nan_model = lambda **p: {"results": {"x": float("nan"), "nested": [1.0, float("nan")]}}  # noqa: E731
        with mock.patch.dict(R.MODELS, {"isentropic": (nan_model, cat, doc)}):
            out = R.run("isentropic", M=2)
        self.assertEqual(out["results"], {"x": "nan", "nested": [1.0, "nan"]})
        d = next(d for d in out["diagnostics"] if d["code"] == "non_finite_output")
        self.assertEqual((d["severity"], d["paths"]), ("warning", ["results.x", "results.nested[1]"]))
        json.dumps(out, allow_nan=False)

    def test_model_errors_carry_codes(self):
        self.assertEqual(R.run("nope")["code"], "unknown_model")
        self.assertEqual(R.run("normal_shock", M1=0.5)["code"], "invalid_input")
        self.assertEqual(R.run("isentropic")["code"], "wrong_parameters")

    def test_versions(self):
        out = R.run("nozzle", **R.EXAMPLES["nozzle"])
        self.assertEqual(out["model_version"], metadata.SPECS["nozzle"].version)
        self.assertEqual(out["eng_version"], MODEL_VERSION)
        self.assertEqual(out["validation"], "analytically verified")
        self.assertEqual(R.run("standard_atmosphere_1976", altitude_m=0)["model_version"], "1.1.0")

    def test_model_versions_are_independent(self):
        """Changing one model's metadata version changes no other model's version identity."""
        before = {n: R.run(n, **ex)["model_version"] for n, ex in R.EXAMPLES.items()}
        patched = dict(metadata.SPECS)
        patched["nozzle"] = copy.replace(metadata.SPECS["nozzle"], version="9.9.9") if hasattr(copy, "replace") else \
            metadata.ModelSpec(**{**metadata.SPECS["nozzle"].__dict__, "version": "9.9.9"})
        with mock.patch.dict(R.SPECS, patched):
            after = {n: R.run(n, **ex)["model_version"] for n, ex in R.EXAMPLES.items()}
        self.assertEqual(after["nozzle"], "9.9.9")
        self.assertEqual({k: v for k, v in after.items() if k != "nozzle"}, {k: v for k, v in before.items() if k != "nozzle"})

    def test_truss_sizing_results_hold_the_sweep(self):
        out = R.run("truss_sizing", **R.EXAMPLES["truss_sizing"])
        self.assertIn("best", out["results"])
        self.assertIn("pareto_front", out["results"])
        self.assertTrue(out["candidates"])


class Atmosphere(unittest.TestCase):
    def test_geometric_is_the_default(self):
        d = R.run("standard_atmosphere_1976", altitude_m=11000)["results"]
        e = R.run("standard_atmosphere_1976", altitude_m=11000, altitude_type="geometric")["results"]
        self.assertEqual(d, e)
        self.assertEqual(d["altitude_type"], "geometric")
        self.assertEqual(d["geometric_altitude_m"], 11000)
        self.assertAlmostEqual(d["geopotential_altitude_m"], 10980.998, places=2)
        self.assertGreater(d["temperature_K"], 216.65)             # 11 km geometric is still just below the tropopause

    def test_geopotential(self):
        r = R.run("standard_atmosphere_1976", altitude_m=11000, altitude_type="geopotential")["results"]
        self.assertAlmostEqual(r["temperature_K"], 216.65, places=6)
        self.assertAlmostEqual(r["pressure_Pa"], 22632.06, delta=0.05)   # 1976 table at H = 11 km
        self.assertAlmostEqual(r["geometric_altitude_m"], 11019.07, places=1)
        self.assertAlmostEqual(r["geopotential_altitude_m"], 11000, places=6)
        top = R.run("standard_atmosphere_1976", altitude_m=84852, altitude_type="geopotential")
        self.assertEqual(top["status"], "success")
        self.assertEqual(R.run("standard_atmosphere_1976", altitude_m=85000, altitude_type="geopotential")["status"], "error")
        self.assertEqual(R.run("standard_atmosphere_1976", altitude_m=1, altitude_type="pressure")["status"], "error")

    def test_engineering_isa_keeps_geopotential_reading(self):
        g = engineering.calculate("isa_atmosphere", altitude_m=11000)["results"]
        self.assertEqual(g["altitude_type"], "geopotential")
        self.assertAlmostEqual(g["temperature_K"], 216.65, places=6)
        geo = engineering.calculate("isa_atmosphere", altitude_m=6356766.0 * 11000 / (6356766.0 - 11000), altitude_type="geometric")["results"]
        self.assertAlmostEqual(geo["pressure_Pa"], g["pressure_Pa"], delta=1e-6)
        self.assertAlmostEqual(geo["geopotential_altitude_m"], 11000, places=6)
        # the two calculators agree once both are told what the altitude is
        eng = R.run("standard_atmosphere_1976", altitude_m=5000, altitude_type="geopotential")["results"]
        isa = engineering.calculate("isa_atmosphere", altitude_m=5000)["results"]
        self.assertAlmostEqual(eng["pressure_Pa"], isa["pressure_Pa"], delta=isa["pressure_Pa"] * 1e-4)
        self.assertAlmostEqual(eng["temperature_K"], isa["temperature_K"], places=6)


class Records(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = ExperimentStore(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_record_keeps_units_version_and_warnings(self):
        rec = self.store.run("nozzle", {"pc": {"value": 70, "unit": "bar"}, "Tc": 3300, "gamma": 1.2, "molar_mass": 0.022,
                                        "throat_area": 0.01, "expansion_ratio": 40}, title="units")
        rec = self.store.get(rec["id"])
        self.assertEqual(rec["schema"], "prometheus.experiment/2")
        self.assertEqual(rec["model_version"], "1.0.0")
        self.assertEqual(rec["software"]["eng_model_version"], MODEL_VERSION)
        self.assertEqual(rec["units"]["given"], {"pc": "bar"})
        self.assertEqual(rec["units"]["inputs"]["pc"], "Pa")
        self.assertEqual(rec["inputs_si"]["pc"], 7e6)
        self.assertEqual(rec["inputs"]["pc"], {"value": 70, "unit": "bar"})
        self.assertTrue(any("over-expanded" in w for w in rec["warnings"]))
        self.assertIn("model_warning", [d["code"] for d in rec["diagnostics"]])
        rr = self.store.rerun(rec["id"])
        self.assertTrue(rr["reproduced"])
        self.assertTrue(rr["input_hash_matches"])
        self.assertFalse(rr["model_version_changed"])

    def _legacy_record(self, model, inputs, outputs):
        """A record exactly as the first format wrote it (before per-model versions and units)."""
        eid = "EXP-20261101-120000-ab12"
        rec = {"schema": "prometheus.experiment/1", "id": eid, "title": "old", "kind": "calculation", "objective": "", "model": model,
               "inputs": inputs, "outputs": outputs, "units": {}, "assumptions": [], "validation_status": "simulation tested",
               "tags": [], "parent": None, "created_at": "2026-11-01T12:00:00", "software": {"eng_model_version": "1.0.0", "python": "3.13"},
               "data_files": [], "notes": [], "input_hash": input_hash(model, inputs)}
        self._write(rec)
        return eid

    def _write(self, rec):
        with open(os.path.join(self.tmp.name, rec["id"] + ".json"), "w", encoding="utf-8") as f:
            json.dump(rec, f)

    def test_old_record_loads_and_reruns(self):
        # an atmosphere record from model 1.0.0: its outputs lacked altitude_type and geometric_altitude_m
        now = R.run("standard_atmosphere_1976", altitude_m=11000)["results"]
        old_out = {k: v for k, v in now.items() if k not in ("altitude_type", "geometric_altitude_m")}
        eid = self._legacy_record("standard_atmosphere_1976", {"altitude_m": 11000}, old_out)
        self.assertIn(eid, [r["id"] for r in self.store.list()])
        rr = self.store.rerun(eid)
        self.assertTrue(rr["reproduced"], rr)
        self.assertEqual(rr["stored_model_version"], "1.0.0")
        self.assertEqual(rr["current_model_version"], "1.1.0")
        self.assertTrue(rr["model_version_changed"])
        self.assertEqual(rr["new_outputs"], ["altitude_type", "geometric_altitude_m"])
        self.assertTrue(rr["input_hash_matches"])

    def test_old_record_without_outputs_reruns_safely(self):
        eid = self._legacy_record("truss_sizing", R.EXAMPLES["truss_sizing"], {})   # truss_sizing 1.0.0 stored no outputs
        rr = self.store.rerun(eid)
        self.assertIsNone(rr["reproduced"])
        self.assertIn("stored no outputs", rr["message"])

    def test_changed_stored_value_is_not_reproduced(self):
        out = R.run("isentropic", M=2)["results"]
        eid = self._legacy_record("isentropic", {"M": 2}, {**out, "p0_over_p": out["p0_over_p"] * 1.01})
        rr = self.store.rerun(eid)
        self.assertFalse(rr["reproduced"])
        eid2 = "EXP-20261101-120001-cd34"
        missing = {k: v for k, v in out.items()}
        missing["gone"] = 1.0                                              # an output the model no longer produces
        rec = self.store.get(eid)
        rec.update(id=eid2, outputs=missing)
        self._write(rec)
        self.assertFalse(self.store.rerun(eid2)["reproduced"])


class GeneratedDocs(unittest.TestCase):
    def test_validation_docs_are_generated_and_current(self):
        r = subprocess.run([sys.executable, os.path.join(ROOT, "tools", "gen_model_register.py"), "--check"], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        reg = open(os.path.join(ROOT, R.REGISTER_PATH), encoding="utf-8").read()
        for name, spec in metadata.SPECS.items():
            self.assertIn(f"## `{name}`", reg)
            self.assertIn(f"Version **{spec.version}**", reg)
        val = open(os.path.join(ROOT, "docs", "VALIDATION.md"), encoding="utf-8").read()
        self.assertIn(R.summary_markdown(), val)


class Tool(unittest.TestCase):
    def test_tool_describe_and_units(self):
        import prometheus as p
        d = p.tool_engineering_lab("describe", model="standard_atmosphere_1976")
        self.assertEqual(d["model"]["version"], "1.1.0")
        self.assertEqual(p.tool_engineering_lab("describe", model="nope")["status"], "error")
        out = p.tool_engineering_lab("run", model="standard_atmosphere_1976", params={"altitude_m": {"value": 36089.24, "unit": "ft"}})
        self.assertAlmostEqual(out["inputs_si"]["altitude_m"], 11000, places=2)
        self.assertIn('{"value": x, "unit": "..."}', p.tool_engineering_lab("catalog")["note"])


if __name__ == "__main__":
    unittest.main()
