"""P3: reproducible comparisons of stored runs (eng/compare.py) and optimisation provenance (eng/optimize.py)."""
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from eng import EngError, compare as C, experiments as X, projects as P, registry as R  # noqa: E402

BOLT = dict(d=0.012, pitch=0.00175, grip=0.03, load_per_bolt=5000, property_class="8.8")


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = X.ExperimentStore(os.path.join(self.tmp.name, "experiments"))

    def tearDown(self):
        self.tmp.cleanup()

    def edit(self, eid, fn):
        path = self.store._path(eid)
        rec = json.load(open(path, encoding="utf-8"))
        fn(rec)
        json.dump(rec, open(path, "w", encoding="utf-8"))


class Comparisons(Base):
    def test_two_runs_of_one_model(self):
        a = self.store.run("bolted_joint", BOLT)
        b = self.store.run("bolted_joint", dict(BOLT, load_per_bolt={"value": 7, "unit": "kN"}))
        c = C.compare_experiments(self.store, [a["id"], b["id"]])
        self.assertTrue(c["comparable"])
        self.assertEqual(c["changed_inputs"], ["load_per_bolt"])
        row = next(r for r in c["outputs"] if r["name"] == "n_separation")
        self.assertEqual(row["unit"], "-")
        # independent check: separation margin is inversely proportional to the external load (same preload, same C)
        self.assertAlmostEqual(row["runs"][1]["value"] / row["runs"][0]["value"], 5 / 7, places=9)
        self.assertAlmostEqual(row["runs"][1]["relative_difference"], 5 / 7 - 1, places=9)
        load = next(r for r in c["inputs"] if r["name"] == "load_per_bolt")
        self.assertEqual(load["unit"], "N")
        self.assertEqual([x["value"] for x in load["runs"]], [5000, 7000.0])
        for run in c["runs"]:                         # every comparison names model version, units and assumptions
            self.assertEqual(run["model_version"], R.SPECS["bolted_joint"].version)
            self.assertIn("outputs", run["units"])
            self.assertTrue(run["assumptions"])
        self.assertIn("no model was run", c["source"])

    def test_reproducible_from_stored_runs(self):
        a = self.store.run("bolted_joint", BOLT)
        b = self.store.run("bolted_joint", dict(BOLT, grip=0.04))
        c1 = C.compare_experiments(self.store, [a["id"], b["id"]])
        c2 = C.compare_experiments(self.store, [a["id"], b["id"]])
        self.assertEqual(c1, c2)
        self.assertEqual(C.verify(c1, self.store)["reproduced"], True)
        with mock.patch.object(R, "run", side_effect=AssertionError("a comparison must not run a model")):
            C.compare_experiments(self.store, [a["id"], b["id"]])
        self.edit(b["id"], lambda r: r["outputs"].__setitem__("n_load", 99.0))
        v = C.verify(c1, self.store)
        self.assertFalse(v["reproduced"])
        self.assertEqual(v["changed_records"], [b["id"]])

    def test_different_models_and_versions_are_flagged(self):
        a = self.store.run("bolted_joint", BOLT)
        b = self.store.run("isentropic", {"M": 2.0})
        c = C.compare_experiments(self.store, [a["id"], b["id"]])
        self.assertFalse(c["comparable"])
        self.assertTrue(any("different models" in n for n in c["notes"]))
        d = self.store.run("bolted_joint", BOLT)
        self.edit(d["id"], lambda r: r.__setitem__("model_version", "0.9.0"))
        c = C.compare_experiments(self.store, [a["id"], d["id"]])
        self.assertFalse(c["comparable"])
        self.assertTrue(any("different versions" in n for n in c["notes"]))

    def test_units_are_converted_or_refused(self):
        a = self.store.run("bolted_joint", BOLT)
        b = self.store.run("bolted_joint", BOLT)
        self.edit(b["id"], lambda r: (r["units"]["outputs"].__setitem__("preload_N", "kN"),
                                      r["outputs"].__setitem__("preload_N", r["outputs"]["preload_N"] / 1000)))
        c = C.compare_experiments(self.store, [a["id"], b["id"]])
        row = next(r for r in c["outputs"] if r["name"] == "preload_N")
        self.assertAlmostEqual(row["runs"][1]["value_in_baseline_unit"], row["runs"][0]["value"], places=6)
        self.assertTrue(row["same"] or abs(row["runs"][1]["relative_difference"]) < 1e-12)
        self.edit(b["id"], lambda r: r["units"]["outputs"].__setitem__("preload_N", "m"))
        c = C.compare_experiments(self.store, [a["id"], b["id"]])
        row = next(r for r in c["outputs"] if r["name"] == "preload_N")
        self.assertIn("unit_problem", row["runs"][1])
        self.assertFalse(c["comparable"])

    def test_old_records_without_units(self):
        a = self.store.run("bolted_joint", BOLT)
        old = self.store.run("bolted_joint", BOLT)
        self.edit(old["id"], lambda r: (r.pop("units"), r.pop("model_version"), r.pop("inputs_si"), r.__setitem__("schema", "prometheus.experiment/1"),
                                        r["software"].__setitem__("eng_model_version", "1.0.0")))
        c = C.compare_experiments(self.store, [a["id"], old["id"]])
        self.assertTrue(any("no unit record" in n for n in c["notes"]))
        self.assertEqual(c["runs"][1]["model_version"], X.LEGACY_MODEL_VERSION)
        row = next(r for r in c["outputs"] if r["name"] == "preload_N")
        self.assertEqual(row["runs"][1]["unit_source"], "model metadata")

    def test_input_errors(self):
        a = self.store.run("bolted_joint", BOLT)
        for bad in ([a["id"]], [a["id"], a["id"]], [a["id"], "EXP-nope"]):
            with self.assertRaises(EngError):
                C.compare_experiments(self.store, bad)
        b = self.store.run("bolted_joint", BOLT)
        with self.assertRaises(EngError):
            C.compare_experiments(self.store, [a["id"], b["id"]], baseline=2)

    def test_markdown(self):
        a = self.store.run("bolted_joint", BOLT)
        b = self.store.run("bolted_joint", dict(BOLT, load_per_bolt=6000))
        md = C.markdown(C.compare_experiments(self.store, [a["id"], b["id"]]))
        self.assertIn("| load_per_bolt | N | 5000 | 6000 (+20.00 %) |", md)
        self.assertIn("bolted_joint", md)


class Revisions(Base):
    def setUp(self):
        super().setUp()
        self.projects = P.ProjectStore(os.path.join(self.tmp.name, "projects"))
        p = self.projects.create("Joint")
        p = self.projects.add(p["id"], "revision", {"name": "M12", "parameters": BOLT})
        p = self.projects.add(p["id"], "revision", {"name": "M12 longer grip", "parameters": dict(BOLT, grip=0.05), "parent": "V1"})
        self.pid = p["id"]

    def run_for(self, rev, params):
        rec = self.store.run("bolted_joint", params, project=self.pid, revision=rev)
        self.projects.link_experiment(self.pid, self.store, rec["id"], revision=rev)
        return rec

    def test_compare_revisions_uses_the_latest_run_of_each(self):
        self.run_for("V1", dict(BOLT, load_per_bolt=1))         # superseded by the next run of V1
        v1 = self.run_for("V1", BOLT)
        v2 = self.run_for("V2", dict(BOLT, grip=0.05))
        c = C.compare_revisions(self.projects.get(self.pid), self.store)
        self.assertEqual([r["run"] for r in c["revisions"]], [v1["id"], v2["id"]])
        self.assertEqual(len(c["revisions"][0]["other_runs"]), 1)
        self.assertEqual([p["name"] for p in c["revision_parameters"] if len(set(map(str, p["values"]))) > 1], ["grip"])
        self.assertEqual(c["changed_inputs"], ["grip"])
        self.assertIn("bolt_stiffness_N_m", c["changed_outputs"])
        self.assertEqual(c, C.compare_revisions(self.projects.get(self.pid), self.store))

    def test_a_revision_without_a_run_is_named(self):
        self.run_for("V1", BOLT)
        with self.assertRaises(EngError) as cm:
            C.compare_revisions(self.projects.get(self.pid), self.store)
        self.assertIn("V2", str(cm.exception))
        with self.assertRaises(EngError):
            C.compare_revisions(self.projects.get(self.pid), self.store, ["V9"])


class Tool(unittest.TestCase):
    def setUp(self):
        import prometheus as p
        self.p = p
        self.tmp = tempfile.TemporaryDirectory()
        self.patch = mock.patch.object(p, "ENG_DIR", self.tmp.name)
        self.patch.start()

    def tearDown(self):
        self.patch.stop()
        self.tmp.cleanup()

    def lab(self, action, **kw):
        return self.p.dispatch_tool("engineering_lab", {"action": action, **kw})

    def test_compare_action(self):
        a = self.lab("run", model="bolted_joint", params=BOLT, record=True)["experiment_id"]
        b = self.lab("run", model="bolted_joint", params=dict(BOLT, load_per_bolt=6000), record=True)["experiment_id"]
        r = self.lab("compare", experiment_ids=[a, b])
        self.assertEqual(r["status"], "success", r)
        self.assertEqual(r["comparison"]["changed_inputs"], ["load_per_bolt"])
        self.assertTrue(all(row["same"] is False for row in r["comparison"]["outputs"]))       # unchanged rows left out
        self.assertIn("load_per_bolt", r["markdown"])
        self.assertEqual(self.lab("compare", experiment_ids="nope")["status"], "error")
        self.assertEqual(self.lab("compare", experiment_ids=[a])["status"], "error")
        self.assertEqual(self.lab("compare", experiment_ids=[a, b], baseline="x")["status"], "error")


class OptimisationProvenance(unittest.TestCase):
    def test_solver_constraints_and_infeasible_candidates_are_recorded(self):
        r = R.run("cantilever_optimisation", length=0.5, load=200, shape="tube", min_safety_factor=3, max_deflection=0.002,
                  sizes={"d_outer": [0.004, 0.02, 0.04], "wall": [0.001, 0.003]})
        res = r["results"]
        self.assertEqual(r["model_version"], "1.1.0")
        s = res["solver"]
        self.assertEqual(s["candidates_in_grid"], 6)
        self.assertEqual(s["invalid_geometry"], 1)                    # d_outer 4 mm with a 3 mm wall is not a tube
        self.assertEqual(s["evaluated"] + s["invalid_geometry"], 6)
        self.assertTrue(s["deterministic"])
        self.assertEqual({c["name"] for c in res["constraints"]}, {"safety_factor", "tip_deflection_m"})
        self.assertEqual(len(res["feasible"]) + len(res["infeasible"]), 6)
        bad = next(c for c in res["infeasible"] if c.get("evaluated") is False)
        self.assertIn("not a valid tube", bad["violations"][0])
        for c in res["infeasible"]:
            self.assertTrue(c["violations"])

    def test_recorded_in_the_experiment_and_old_records_still_reproduce(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = X.ExperimentStore(tmp)
            rec = store.run("truss_sizing", R.EXAMPLES["truss_sizing"])
            self.assertIn("solver", rec["outputs"])
            self.assertIn("infeasible", rec["outputs"])
            self.assertEqual(rec["outputs"]["solver"]["evaluated"], len(R.EXAMPLES["truss_sizing"]["areas"]))
            path = store._path(rec["id"])
            old = json.load(open(path, encoding="utf-8"))
            for k in ("solver", "constraints", "infeasible"):        # a record written by truss_sizing 1.1.0
                old["outputs"].pop(k)
            old["model_version"] = "1.1.0"
            json.dump(old, open(path, "w", encoding="utf-8"))
            again = store.rerun(rec["id"])
            self.assertTrue(again["reproduced"])
            self.assertTrue(again["model_version_changed"])
            self.assertEqual(set(again["new_outputs"]), {"solver", "constraints", "infeasible"})


if __name__ == "__main__":
    unittest.main()
