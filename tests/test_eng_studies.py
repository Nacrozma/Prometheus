"""P4: studies over registered models (eng/studies.py): sweeps with a Pareto front, sensitivity, uncertainty.

References are independent of the code under test: closed-form isentropic relations, the cantilever tip deflection
P L^3 / (3 E I) (its exponents are the normalised sensitivities), first-order propagation for a product worked by hand,
and a Pareto set worked by hand.
"""
import math
import os
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from eng import EngError, compare as C, experiments as X, registry as R, studies as S  # noqa: E402

CANT = dict(support="cantilever", load="point", length=1.0, magnitude=1000, E=200e9, I=8e-9)


class Sweep(unittest.TestCase):
    def test_isentropic_against_closed_form(self):
        out = R.run("parameter_sweep", model="isentropic", parameter="M", start=0.5, stop=3.0, points=6,
                    outputs=["T0_over_T", "p0_over_p"])
        self.assertEqual(out["status"], "success", out.get("message"))
        res = out["results"]
        self.assertEqual((res["points"], res["evaluated"], res["failed"]), (6, 6, []))
        self.assertEqual(res["model_validation"], R.SPECS["isentropic"].validation)
        for row in res["table"]:
            t = 1 + 0.2 * row["value"] ** 2
            self.assertAlmostEqual(row["outputs"]["T0_over_T"], t, places=12)
            self.assertAlmostEqual(row["outputs"]["p0_over_p"], t ** 3.5, places=9)
        self.assertEqual(out["series"]["T0_over_T"]["x"], [r["value"] for r in res["table"]])

    def test_log_scale_and_listed_values(self):
        res = S.parameter_sweep("isentropic", "M", start=0.1, stop=10, points=3, scale="log")["results"]
        self.assertEqual([round(r["value"], 12) for r in res["table"]], [0.1, 1.0, 10.0])
        res = S.parameter_sweep("isentropic", "M", values=[2, 1])["results"]
        self.assertEqual([r["value"] for r in res["table"]], [2.0, 1.0])

    def test_base_inputs_with_units(self):
        res = S.parameter_sweep("beam", "magnitude", values=[1000, 2000], outputs=["max_deflection_m"],
                                base=dict(CANT, length={"value": 1000, "unit": "mm"}))["results"]
        ref = 1000 * 1.0 ** 3 / (3 * 200e9 * 8e-9)
        self.assertAlmostEqual(res["table"][0]["outputs"]["max_deflection_m"], ref, places=12)
        self.assertAlmostEqual(res["table"][1]["outputs"]["max_deflection_m"], 2 * ref, places=12)
        self.assertEqual(res["outputs"]["max_deflection_m"], "m")

    def test_refused_points_are_listed_not_dropped(self):
        res = S.parameter_sweep("beam", "length", values=[1.0, -1.0, 2.0], base=CANT, outputs=["max_deflection_m"])["results"]
        self.assertEqual(res["evaluated"], 2)
        self.assertEqual([f["value"] for f in res["failed"]], [-1.0])
        self.assertTrue(res["failed"][0]["message"])

    def test_pareto_front_by_hand(self):
        rows = [{"value": v, "outputs": {"a": a, "b": b}} for v, a, b in ((1, 1, 5), (2, 2, 3), (3, 3, 4), (4, 4, 1), (5, None, 0))]
        front = [r["value"] for r in S.pareto_nd(rows, [("a", "min"), ("b", "min")])]
        self.assertEqual(front, [1, 2, 4])          # (3, 4) is dominated by (2, 3); the row missing 'a' is left out
        front = [r["value"] for r in S.pareto_nd(rows, [("a", "max"), ("b", "min")])]
        self.assertEqual(front, [4])

    def test_pareto_in_a_sweep(self):
        # cantilever: a longer beam deflects more and carries the same reaction: minimise deflection, maximise length
        res = S.parameter_sweep("beam", "length", values=[0.5, 1.0, 1.5], base=CANT,
                                outputs=["max_deflection_m", "max_moment_Nm"],
                                pareto={"max_deflection_m": "min", "max_moment_Nm": "max"})["results"]
        self.assertEqual(res["pareto_front"], [0.5, 1.0, 1.5])   # a genuine trade-off: every point is non-dominated
        self.assertEqual([tuple(o) for o in res["pareto_objectives"]], [("max_deflection_m", "min"), ("max_moment_Nm", "max")])

    def test_refusals(self):
        cases = [dict(model="nope", parameter="M", values=[1]),
                 dict(model="sensitivity", parameter="M", values=[1]),
                 dict(model="isentropic", parameter="gamma_x", values=[1]),
                 dict(model="beam", parameter="support", values=[1]),
                 dict(model="isentropic", parameter="M"),
                 dict(model="isentropic", parameter="M", values=[]),
                 dict(model="isentropic", parameter="M", values=[1, float("nan")]),
                 dict(model="isentropic", parameter="M", start=0, stop=1, points=1),
                 dict(model="isentropic", parameter="M", start=0, stop=1, scale="log"),
                 dict(model="isentropic", parameter="M", values=list(range(1, 300))),
                 dict(model="isentropic", parameter="M", values=[2], outputs=["nope"]),
                 dict(model="isentropic", parameter="M", values=[2], base=[1]),
                 dict(model="isentropic", parameter="M", values=[2, 3], outputs=["T0_over_T"], pareto={"T0_over_T": "min"}),
                 dict(model="isentropic", parameter="M", values=[2, 3], outputs=["T0_over_T", "p0_over_p"],
                      pareto={"T0_over_T": "min", "p0_over_p": "most"})]
        for c in cases:
            with self.subTest(c=c):
                out = R.run("parameter_sweep", **c)
                self.assertEqual(out["status"], "error")
                self.assertTrue(out["message"])

    def test_time_budget_refuses_up_front(self):
        with mock.patch.object(S, "TIME_BUDGET_S", 1e-9):
            out = R.run("parameter_sweep", model="isentropic", parameter="M", values=[1, 2, 3])
        self.assertEqual(out["status"], "error")
        self.assertIn("budget", out["message"])


class Sensitivity(unittest.TestCase):
    def test_power_law_exponents(self):
        out = R.run("sensitivity", model="beam", base=CANT, parameters=["length", "magnitude", "E", "I"],
                    outputs=["max_deflection_m"])
        self.assertEqual(out["status"], "success", out.get("message"))
        res = out["results"]
        got = {r["parameter"]: r["normalised"] for r in res["sensitivities"]}
        for k, exp in {"length": 3, "magnitude": 1, "E": -1, "I": -1}.items():
            self.assertAlmostEqual(got[k], exp, places=5)
        self.assertEqual(res["sensitivities"][0]["parameter"], "length")    # ranked by |normalised|
        d = next(r for r in res["sensitivities"] if r["parameter"] == "length")
        self.assertAlmostEqual(d["derivative"], 1000 * 3 * 1.0 ** 2 / (3 * 200e9 * 8e-9), places=6)
        self.assertEqual((d["parameter_unit"], d["output_unit"]), ("m", "m"))
        self.assertEqual(res["runs"], 9)

    def test_refusals(self):
        for c in (dict(model="beam", base=CANT, parameters=["support"]), dict(model="beam", base=CANT, rel_step=0.5),
                  dict(model="beam", base=dict(CANT, length=-1))):
            with self.subTest(c=c):
                self.assertEqual(R.run("sensitivity", **c)["status"], "error")


class Uncertainty(unittest.TestCase):
    def test_product_against_hand_propagation(self):
        # thermal expansion dL = alpha L dT: relative u is the root sum of squares of the relative input u (first order)
        base = dict(length=2.0, alpha=12e-6, delta_T=50)
        u = {"length": 0.002, "alpha": 0.24e-6, "delta_T": 0.5}
        out = R.run("model_uncertainty", model="thermal_expansion", output="delta_L_m", base=base, uncertainties=u,
                    samples=4000, seed=3)
        self.assertEqual(out["status"], "success", out.get("message"))
        res = out["results"]
        y = 12e-6 * 2.0 * 50
        rel = math.sqrt((0.002 / 2) ** 2 + (0.24e-6 / 12e-6) ** 2 + (0.5 / 50) ** 2)
        self.assertAlmostEqual(res["linear"]["y"], y, places=12)
        self.assertAlmostEqual(res["linear"]["u_y"], y * rel, delta=y * rel * 1e-6)
        self.assertAlmostEqual(res["monte_carlo"]["std"], y * rel, delta=y * rel * 0.05)
        self.assertLess(res["agreement"], 0.05)
        self.assertEqual(res["output_unit"], "m")
        self.assertEqual(res["inputs"]["length"]["unit"], "m")
        again = R.run("model_uncertainty", model="thermal_expansion", output="delta_L_m", base=base, uncertainties=u,
                      samples=4000, seed=3)["results"]
        self.assertEqual(again["monte_carlo"], res["monte_carlo"])     # same seed, same numbers

    def test_refusals(self):
        base = dict(length=2.0, alpha=12e-6, delta_T=50)
        for c in (dict(output="delta_L_m", uncertainties={}), dict(output="nope", uncertainties={"length": 0.1}),
                  dict(output="delta_L_m", uncertainties={"length": -1}), dict(output="delta_L_m", uncertainties={"zzz": 1}),
                  dict(output="delta_L_m", uncertainties={"length": 0.1}, samples=10),
                  dict(output="delta_L_m", uncertainties={"length": 0.1}, samples=10 ** 6)):
            with self.subTest(c=c):
                self.assertEqual(R.run("model_uncertainty", model="thermal_expansion", base=base, **c)["status"], "error")


class RecordedStudies(unittest.TestCase):
    def test_a_study_records_reruns_and_compares(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = X.ExperimentStore(os.path.join(tmp, "experiments"))
            p = dict(model="beam", parameter="length", values=[0.5, 1.0], base=CANT, outputs=["max_deflection_m"])
            a = store.run("parameter_sweep", p)
            b = store.run("parameter_sweep", dict(p, base=dict(CANT, I=1.6e-8)))
            self.assertTrue(store.rerun(a["id"])["reproduced"])
            cmp = C.compare_experiments(store, [a["id"], b["id"]])
            self.assertEqual(cmp["changed_inputs"], ["base.I"])   # nested inputs are named by path
            self.assertTrue(C.verify(cmp, store)["reproduced"])


if __name__ == "__main__":
    unittest.main()
