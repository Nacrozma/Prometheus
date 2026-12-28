"""P3: one engineering catalogue. Every engineering_calc calculator is a registered model (eng.registry), the two
duplicates (isa_atmosphere, truss) are adapters over the models they duplicated, and both entry points give the same
numbers from the same implementation."""
import inspect
import math
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import engineering  # noqa: E402
from eng import EngError, metadata, registry as R  # noqa: E402


def results(r):
    assert r["status"] == "success", r
    return r["results"]


class OneCatalogue(unittest.TestCase):
    def test_every_engineering_calc_entry_is_a_registered_model(self):
        names = set(engineering.CALCULATIONS) - {"convert_units"}          # a unit utility, not a model
        self.assertEqual(names - set(R.MODELS), set())
        for n in names:
            spec = metadata.SPECS[n]
            self.assertTrue(spec.version and spec.validation and spec.evidence, n)

    def test_both_entry_points_give_the_same_numbers(self):
        for n in set(engineering.CALCULATIONS) - {"convert_units"}:
            ex = R.EXAMPLES[n]
            with self.subTest(n):
                a, b = results(engineering.calculate(n, **ex)), results(R.run(n, **ex))
                self.assertEqual(set(a), set(b))
                for k, v in a.items():
                    if isinstance(v, float) and isinstance(b[k], float):
                        self.assertAlmostEqual(b[k], v, delta=abs(v) * 1e-12)

    def test_registered_calculators_take_units(self):
        r = R.run("beam", support="simply_supported", load="udl", length={"value": 2000, "unit": "mm"},
                  magnitude={"value": 5, "unit": "kN/m"}, E={"value": 200, "unit": "GPa"}, I={"value": 4.1667e6, "unit": "mm^4"})
        self.assertEqual(r["status"], "success", r.get("message"))
        self.assertAlmostEqual(r["results"]["max_moment_Nm"], 5000 * 4 / 8)                    # w L^2 / 8
        self.assertEqual(r["units"]["inputs"]["magnitude"], "N/m")
        point = R.run("beam", support="cantilever", load="point", length=1, magnitude={"value": 5, "unit": "kN/m"}, E=200e9, I=1e-6)
        self.assertEqual(point["code"], "incompatible_unit")                                      # a point load needs a force
        # a temperature DIFFERENCE given in degC would be read as 283.15 K by an affine conversion: refused
        diff = R.run("thermal_expansion", length=1, alpha=1e-5, delta_T={"value": 10, "unit": "degC"})
        self.assertEqual(diff["code"], "temperature_difference", diff.get("message"))
        self.assertAlmostEqual(R.run("thermal_expansion", length=1, alpha=1e-5, delta_T={"value": 18, "unit": "degR"})["results"]["delta_L_m"], 1e-4)

    def test_input_errors_are_reported_as_invalid_input(self):
        r = R.run("safety_factor", strength=250e6, stress=0)
        self.assertEqual(r["status"], "error")
        self.assertEqual(r["code"], "invalid_input")
        self.assertTrue(issubclass(engineering.CalcError, EngError))


class RetiredDuplicates(unittest.TestCase):
    def test_isa_atmosphere_is_an_adapter_over_the_1976_model(self):
        spec = metadata.SPECS["isa_atmosphere"]
        self.assertTrue(spec.deprecated)
        self.assertEqual(spec.replaced_by, "standard_atmosphere_1976")
        self.assertIn("standard_atmosphere_1976", inspect.getsource(engineering.isa_atmosphere))
        self.assertNotIn("R_AIR", inspect.getsource(engineering.isa_atmosphere))                 # no second copy of the equations
        run = R.run("isa_atmosphere", altitude_m=5000)
        self.assertTrue(any(d["code"] == "deprecated_model" for d in run["diagnostics"]))

    def test_isa_results_unchanged_from_the_old_implementation(self):
        # values returned by the pre-P3 implementation (engineering.py at d2d9c8b), typed in
        old = {0: (288.15, 101325.0, 1.225000018124288), 5000: (255.65, 54019.888188145786, 0.736115547399152),
               11000: (216.65, 22632.040095007793, 0.3639176481016034), 20000: (216.65, 5474.882239463062, 0.08803476221563096)}
        for h, (t, p, rho) in old.items():
            r = results(engineering.calculate("isa_atmosphere", altitude_m=h))
            self.assertAlmostEqual(r["temperature_K"], t, places=9)
            self.assertAlmostEqual(r["pressure_Pa"], p, delta=p * 2e-6)
            self.assertAlmostEqual(r["density_kg_m3"], rho, delta=rho * 2e-6)
        self.assertEqual(engineering.calculate("isa_atmosphere", altitude_m=25000)["status"], "error")   # same range as before

    def test_truss_is_an_adapter_over_truss_stiffness(self):
        spec = metadata.SPECS["truss"]
        self.assertTrue(spec.deprecated)
        self.assertEqual(spec.replaced_by, "truss_stiffness")
        self.assertIn("truss_stiffness", inspect.getsource(engineering.truss))
        self.assertFalse(hasattr(engineering, "_solve"), "the method-of-joints solver was removed")
        ex = R.EXAMPLES["truss"]
        a, b = results(engineering.calculate("truss", **ex)), results(R.run("truss_stiffness", **ex))
        for k, v in a["member_forces_N"].items():
            self.assertAlmostEqual(v, b["member_forces_N"][k], delta=1e-9 * max(1, abs(v)))
        self.assertEqual(set(a["reactions_N"]), {"A.Rx", "A.Ry", "B.Ry"})                        # the old key format
        # hand solution, joint A of the 4 m x 3 m triangle: F_AC = -5000 sqrt(13)/3
        self.assertAlmostEqual(a["member_forces_N"]["A-C"], -5000 * math.sqrt(13) / 3, places=6)

    def test_optimisation_still_uses_the_single_beam_implementation(self):
        import eng.optimize as opt
        self.assertIn("engineering.beam", inspect.getsource(opt))


if __name__ == "__main__":
    unittest.main()
