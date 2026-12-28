"""P4: engineering intelligence — model suggestions and guided workflows (eng/advisor.py), assistant proposals that need a
person's confirmation, saved comparisons cited by decisions, and the evidence-backed technical report (eng/projects.py),
plus the engineering_lab tool actions suggest / guide / propose."""
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from eng import EngError, advisor as A, compare as C, experiments as X, projects as P, registry as R  # noqa: E402

APOGEE = {"output": "apogee_m", "comparator": ">=", "target": 20, "unit": "km"}


class Advisor(unittest.TestCase):
    def test_acceptance_output_ranks_the_producing_model_first(self):
        s = A.suggest_models("The rocket shall reach an apogee of at least 20 km", APOGEE)
        self.assertEqual(s[0]["model"], "trajectory")
        self.assertTrue(any("acceptance criterion names" in r for r in s[0]["reasons"]))
        self.assertIn("apogee_m", [o["name"] for o in s[0]["outputs"]])
        self.assertEqual(s[0]["validation"], R.SPECS["trajectory"].validation)

    def test_dimension_filters_out_models_that_cannot_answer(self):
        # a length requirement: every suggested model must have a length output
        from eng import units as U
        for sug in A.suggest_models("tip deflection below 5 mm", {"output": "max_deflection_m", "comparator": "<=", "target": 5, "unit": "mm"}, 10):
            self.assertTrue(any(o["unit"] and U.compatible(o["unit"], "m") for o in sug["outputs"]), sug["model"])
        self.assertEqual(A.suggest_models("tip deflection below 5 mm",
                                          {"output": "max_deflection_m", "comparator": "<=", "target": 5, "unit": "mm"})[0]["model"], "beam")

    def test_words_alone(self):
        self.assertEqual(A.suggest_models("Bolt preload must keep the joint closed under the service load")[0]["model"], "bolted_joint")
        names = [s["model"] for s in A.suggest_models("stagnation pressure ratio at Mach 2")]
        self.assertIn("isentropic", names)

    def test_never_suggests_deprecated_models_or_studies(self):
        for text in ("standard atmosphere pressure at altitude", "truss member forces", "uncertainty sweep sensitivity"):
            for s in A.suggest_models(text, limit=20):
                self.assertFalse(R.SPECS[s["model"]].deprecated, s["model"])
                self.assertNotEqual(R.SPECS[s["model"]].category, "method", s["model"])

    def test_pinned_model_and_empty_request(self):
        s = A.suggest_models("", {"output": "x", "comparator": ">=", "target": 1, "unit": "-", "model": "shaft"})
        self.assertEqual(s[0]["model"], "shaft")
        with self.assertRaises(EngError):
            A.suggest_models("", None)

    def test_guide_lists_inputs_with_units_and_the_requirement_check(self):
        g = A.guide("trajectory", {"acceptance": dict(APOGEE)})
        self.assertEqual(g["version"], R.SPECS["trajectory"].version)
        names = {i["name"]: i for i in g["inputs"]}
        for p in R.SPECS["trajectory"].params:
            self.assertEqual(names[p.name]["unit"], p.unit)
        self.assertEqual(g["target"]["model_output_unit"], "m")
        self.assertTrue(g["target"]["produced_by_model"])
        self.assertEqual([s["step"] for s in g["steps"]], ["inputs", "run", "assess", "sensitivity", "uncertainty", "trade", "decide"])
        self.assertEqual(R.run("trajectory", **g["example"])["status"], "success")    # the example is a valid input set
        self.assertNotIn("assess", [s["step"] for s in A.guide("beam")["steps"]])
        with self.assertRaises(EngError):
            A.guide("nope")


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.exp = X.ExperimentStore(os.path.join(self.tmp.name, "experiments"))
        self.store = P.ProjectStore(os.path.join(self.tmp.name, "projects"))
        self.pid = self.store.create("Nozzle study")["id"]

    def tearDown(self):
        self.tmp.cleanup()


class Proposals(Base):
    REQ = {"text": "Stagnation pressure ratio at least 7.8", "acceptance": {"output": "p0_over_p", "comparator": ">=", "target": 7.8, "unit": "-"}}

    def test_a_proposal_is_not_a_fact_until_accepted(self):
        rec = self.store.propose(self.pid, "requirement", self.REQ, rationale="from the brief")
        self.assertEqual(rec["requirements"], [])
        prop = rec["proposals"][0]
        self.assertEqual((prop["id"], prop["status"], prop["source"]), ("P1", "pending", "assistant"))
        self.assertEqual(P.assess(rec, self.exp), [])             # not assessed while pending
        rec = self.store.accept_proposal(self.pid, "P1", source="desktop")
        req = rec["requirements"][0]
        self.assertEqual(req["origin"], {"proposal": "P1", "proposed_by": "assistant", "accepted_by": "desktop",
                                         "edited_before_accepting": False})
        self.assertEqual((rec["proposals"][0]["status"], rec["proposals"][0]["item"]), ("accepted", req["id"]))
        self.assertEqual([h["action"] for h in rec["history"]][-2:], ["proposed requirement", "accepted proposal"])
        with self.assertRaises(EngError):
            self.store.accept_proposal(self.pid, "P1")                # decided once

    def test_the_assistant_cannot_confirm_or_write_facts(self):
        self.store.propose(self.pid, "requirement", self.REQ)
        for call in (lambda: self.store.accept_proposal(self.pid, "P1", source="assistant"),
                     lambda: self.store.reject_proposal(self.pid, "P1", source="assistant"),
                     lambda: self.store.add(self.pid, "requirement", self.REQ, source="assistant")):
            with self.assertRaises(EngError):
                call()
        self.assertEqual(self.store.get(self.pid)["proposals"][0]["status"], "pending")

    def test_reject_edit_and_validation(self):
        self.store.propose(self.pid, "risk", {"text": "nozzle erosion", "impact": "high"})
        rec = self.store.reject_proposal(self.pid, "P1", reason="out of scope")
        self.assertEqual((rec["proposals"][0]["status"], rec["proposals"][0]["reason"]), ("rejected", "out of scope"))
        self.assertEqual(rec["risks"], [])
        self.store.propose(self.pid, "requirement", self.REQ)
        rec = self.store.accept_proposal(self.pid, "P2", edits={"priority": "should"})
        self.assertEqual(rec["requirements"][0]["priority"], "should")
        self.assertTrue(rec["requirements"][0]["origin"]["edited_before_accepting"])
        for kind, data in (("evidence", {"text": "x"}), ("revision", {"name": "x"}), ("requirement", {"text": "no criterion"}),
                           ("decision", {"title": "t", "decision": "d"})):
            with self.subTest(kind=kind), self.assertRaises(EngError):
                self.store.propose(self.pid, kind, data)

    def test_a_proposed_decision_stays_proposed(self):
        rec = self.store.propose(self.pid, "decision", {"title": "Use 8.8 bolts", "decision": "8.8", "rationale": "margin",
                                                        "status": "accepted"})
        self.assertEqual(rec["proposals"][0]["data"]["status"], "proposed")

    def test_old_records_without_proposals_still_work(self):
        path = self.store._path(self.pid)
        rec = json.load(open(path, encoding="utf-8"))
        self.assertNotIn("proposals", rec)          # P2 record shape: the new lists are added only when used
        self.store.propose(self.pid, "assumption", {"text": "sea-level ambient"})
        self.assertEqual(len(self.store.get(self.pid)["proposals"]), 1)


class Comparisons(Base):
    def _two_revisions(self):
        for name, m in (("Baseline", 2.0), ("Faster", 2.5)):
            prj = self.store.add(self.pid, "revision", {"name": name, "parameters": {"M": m}})
            rev = prj["current_revision"]
            rec = self.exp.run("isentropic", {"M": m}, project=self.pid, revision=rev)
            self.store.link_experiment(self.pid, self.exp, rec["id"], revision=rev)
        return C.compare_revisions(self.store.get(self.pid), self.exp)

    def test_save_cite_verify_and_protect(self):
        cmp = self._two_revisions()
        rec = self.store.save_comparison(self.pid, cmp)
        q = rec["comparisons"][0]
        self.assertEqual((q["id"], q["title"], q["comparison_id"]), ("Q1", "V1 Baseline → V2 Faster", cmp["comparison_id"]))
        self.assertEqual(self.store.save_comparison(self.pid, cmp)["history"][-1]["detail"], {"already_saved": "Q1"})
        rec = self.store.add(self.pid, "decision", {"title": "Go faster", "decision": "M 2.5", "rationale": "ratio",
                                                    "comparisons": ["Q1"]})
        self.assertEqual(rec["decisions"][0]["comparisons"], ["Q1"])
        with self.assertRaises(EngError):
            self.store.remove_comparison(self.pid, "Q1")                       # cited
        with self.assertRaises(EngError):
            self.store.add(self.pid, "decision", {"title": "t", "decision": "d", "rationale": "r", "comparisons": ["Q9"]})
        self.assertTrue(P.verify_comparisons(rec, self.exp)[0]["reproduced"])
        # a stored run edited afterwards is caught
        eid = q["basis"][1]["id"]
        path = self.exp._path(eid)
        r = json.load(open(path, encoding="utf-8"))
        r["outputs"]["p0_over_p"] *= 1.01
        json.dump(r, open(path, "w", encoding="utf-8"))
        v = P.verify_comparisons(self.store.get(self.pid), self.exp)[0]
        self.assertFalse(v["reproduced"])
        self.assertIn(eid, v["changed_records"])

    def test_only_linked_runs_and_real_comparisons(self):
        a = self.exp.run("isentropic", {"M": 2})
        b = self.exp.run("isentropic", {"M": 3})
        with self.assertRaises(EngError):
            self.store.save_comparison(self.pid, C.compare_experiments(self.exp, [a["id"], b["id"]]))
        for bad in ({}, {"basis": [1], "comparison_id": "x"}, "x"):
            with self.subTest(bad=bad), self.assertRaises(EngError):
                self.store.save_comparison(self.pid, bad)


class Report(Comparisons):
    def test_report_separates_assistant_text_and_keeps_units_versions_validation(self):
        cmp = self._two_revisions()
        self.store.save_comparison(self.pid, cmp)
        self.store.propose(self.pid, "requirement", Proposals.REQ, rationale="from the brief")
        self.store.accept_proposal(self.pid, "P1")
        self.store.propose(self.pid, "risk", {"text": "PROPOSED-ONLY risk text"})
        self.store.add(self.pid, "decision", {"title": "Go faster", "decision": "M 2.5", "rationale": "ratio", "comparisons": ["Q1"]})
        files = P.export(self.store.get(self.pid), self.exp, os.path.join(self.tmp.name, "out"))
        md = open(files["md"], encoding="utf-8").read()
        bundle = json.load(open(files["json"], encoding="utf-8"))
        self.assertTrue(bundle["comparisons"][0]["reproduced"])
        for s in ("How to read this report", "*(from proposal P1)*", "## Results by experiment", "| p0_over_p |",
                  f"isentropic v{R.SPECS['isentropic'].version} · simulation tested", "Assumptions: ", "## Saved comparisons",
                  "Q1 V1 Baseline → V2 Faster", "reproduced from the stored runs", "comparison Q1 (reproduced from the stored runs)",
                  "## Assistant proposals (not project facts)", "P1 (requirement, accepted as R1, by assistant)"):
            self.assertIn(s, md)
        # the pending proposal appears only in its own section, never among the risks
        risks = md.split("## Risks", 1)[1].split("## ", 1)[0]
        self.assertNotIn("PROPOSED-ONLY", risks)
        self.assertIn("P2 (risk, pending, by assistant): PROPOSED-ONLY", md)
        # the numbers shown are the stored model outputs
        rec = self.exp.get(cmp["basis"][0]["id"])
        self.assertIn(f"| p0_over_p | {rec['outputs']['p0_over_p']:.6g} | - |", md)


class Tool(unittest.TestCase):
    def setUp(self):
        import prometheus as p
        self.p = p
        self.tmp = tempfile.TemporaryDirectory()
        self.patch = mock.patch.object(p, "ENG_DIR", self.tmp.name)
        self.patch.start()
        self.store = P.ProjectStore(os.path.join(self.tmp.name, "projects"))
        self.pid = self.store.create("Tool project")["id"]
        self.store.add(self.pid, "requirement", {"text": "apogee above 20 km", "acceptance": APOGEE})

    def tearDown(self):
        self.patch.stop()
        self.tmp.cleanup()

    def lab(self, action, **kw):
        return self.p.dispatch_tool("engineering_lab", {"action": action, **kw})

    def test_suggest_and_guide(self):
        out = self.lab("suggest", project_id=self.pid, requirements=["R1"])
        self.assertEqual(out["status"], "success", out)
        self.assertEqual(out["suggestions"][0]["model"], "trajectory")
        self.assertEqual(self.lab("suggest", text="bolt preload joint")["suggestions"][0]["model"], "bolted_joint")
        g = self.lab("guide", model="trajectory", project_id=self.pid, requirements=["R1"])
        self.assertEqual(g["guide"]["target"]["output"], "apogee_m")
        self.assertEqual(self.lab("suggest", project_id=self.pid, requirements=["R9"])["status"], "error")
        exp_dir = os.path.join(self.tmp.name, "experiments")
        self.assertEqual(os.listdir(exp_dir) if os.path.isdir(exp_dir) else [], [])   # nothing was run or recorded

    def test_propose_is_pending_and_cannot_be_accepted_by_the_tool(self):
        out = self.lab("propose", project_id=self.pid, kind="risk", data={"text": "motor case burst", "impact": "high"},
                       rationale="common failure")
        self.assertEqual((out["status"], out["state"], out["proposal"]), ("success", "pending", "P1"))
        prj = self.store.get(self.pid)
        self.assertEqual(prj["risks"], [])
        self.assertEqual(prj["history"][-1]["source"], "assistant")
        for bad in (dict(kind="evidence", data={"text": "x"}), dict(kind="risk", data="x"), dict(kind="risk", data={"text": "x"}, project_id="")):
            with self.subTest(bad=bad):
                self.assertEqual(self.lab("propose", **{"project_id": self.pid, **bad})["status"], "error")
        self.assertEqual(self.lab("accept", project_id=self.pid)["status"], "error")    # no such action

    def test_studies_run_through_the_tool(self):
        out = self.lab("run", model="sensitivity", params={"model": "isentropic", "base": {"M": 2}, "outputs": ["T0_over_T"]})
        self.assertEqual(out["status"], "success", out)


class DesktopView(unittest.TestCase):
    """Engineering projects view: proposals tab, model suggestions with the guided Lab link, saved comparisons."""

    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        try:
            from PyQt6.QtWidgets import QApplication
        except ImportError:
            raise unittest.SkipTest("PyQt6 not installed")
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        from types import SimpleNamespace
        from app.ui import eng_projects as V
        self.V = V
        self.tmp = tempfile.TemporaryDirectory()
        self.notes = []
        self.patch = mock.patch.object(V, "notify", lambda _w, title, tone="ok", body="": self.notes.append((title, tone, body)))
        self.patch.start()
        self.view = V.EngineeringProjects(SimpleNamespace(p=SimpleNamespace(ENG_DIR=self.tmp.name)))
        self.pid = self.view.store.create("Rocket")["id"]

    def tearDown(self):
        self.patch.stop()
        self.view.deleteLater()
        self.tmp.cleanup()

    def test_accepting_a_proposal_from_the_tab(self):
        self.view.store.propose(self.pid, "requirement", {"text": "apogee above 20 km", "acceptance": APOGEE}, rationale="brief")
        self.view.refresh()
        self.view.open(self.pid)
        self.assertEqual(self.view.tabs.tabText(self.view.proposals_tab), "Proposals (1)")
        self.view.lists["proposal"].setCurrentRow(0)
        text = self.view.detail.toPlainText()
        for s in ("ASSISTANT SUGGESTION", "not a project fact", "Assistant's reasoning (AI text, not verified)", "apogee_m >= 20 km"):
            self.assertIn(s, text)
        self.assertEqual(self.view.lists["requirement"].count(), 0)
        self.view.decide_proposal(True)
        self.assertEqual(self.view.project["requirements"][0]["origin"]["proposal"], "P1")
        self.assertEqual(self.view.tabs.tabText(self.view.proposals_tab), "Proposals")
        self.assertEqual(self.view.lists["requirement"].count(), 1)

    def test_suggest_models_and_open_the_guided_lab(self):
        self.view.store.add(self.pid, "revision", {"name": "Baseline"})
        self.view.store.add(self.pid, "requirement", {"text": "The rocket shall reach an apogee of at least 20 km", "acceptance": APOGEE})
        self.view.refresh()
        self.view.open(self.pid)
        self.view.suggest_models()
        self.assertEqual(self.notes[-1][0], "Select a requirement")
        self.view.lists["requirement"].setCurrentRow(0)
        self.view.suggest_models()
        text = self.view.detail.toPlainText()
        self.assertIn("nothing was run", text)
        self.assertIn("Open guided calculation in the Lab", text)
        opened = []
        self.view.open_in_lab = lambda *a: opened.append(a)
        from PyQt6.QtCore import QUrl
        self.view._link(QUrl("lab:trajectory"))
        self.assertEqual(opened[0][:3], ("trajectory", self.pid, "V1"))
        self.assertEqual(opened[0][3]["id"], "R1")

    def test_save_a_comparison_and_cite_it(self):
        from eng import compare
        for name, m in (("Baseline", 2.0), ("Faster", 2.5)):
            prj = self.view.store.add(self.pid, "revision", {"name": name, "parameters": {"M": m}})
            rec = self.view.exps.run("isentropic", {"M": m}, project=self.pid, revision=prj["current_revision"])
            self.view.store.link_experiment(self.pid, self.view.exps, rec["id"], revision=prj["current_revision"])
        self.view.refresh()
        self.view.open(self.pid)
        self.view.save_comparison()
        self.assertEqual(self.notes[-1][0], "Compare first")
        self.view.core = type("Core", (), {"engineering_lab": staticmethod(
            lambda action, project_id, revisions: {"status": "success", "comparison": compare.compare_revisions(
                self.view.store.get(project_id), self.view.exps, revisions)})})()
        self.view.lists["revision"].setCurrentRow(1)
        self.view.compare_revisions()
        self.view.save_comparison()
        self.assertEqual(self.view.project["comparisons"][0]["id"], "Q1")
        self.view.lists["comparison"].setCurrentRow(0)
        self.assertIn("reproduced exactly from the stored runs", self.view.detail.toPlainText())
        self.assertIn("Not cited by a decision yet", self.view.detail.toPlainText())


class LabGuide(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        DesktopView.setUpClass.__func__(cls)

    def test_study_and_guide_rendering(self):
        from app.ui import eng_lab as L
        out = R.run("parameter_sweep", **R.EXAMPLES["parameter_sweep"])
        html_ = L.result_html(out)
        self.assertIn("Each number below is a run of <b>isentropic</b>", html_)
        self.assertIn("T0_over_T", html_)
        out = R.run("model_uncertainty", **R.EXAMPLES["model_uncertainty"])
        html_ = L.result_html(out)
        self.assertIn("standard uncertainty (GUM, first order)", html_)
        self.assertIn("Contribution to the variance", html_)
        self.assertIn("Normalised", L.result_html(R.run("sensitivity", **R.EXAMPLES["sensitivity"])))
        g = L.guide_html(A.guide("trajectory", {"acceptance": dict(APOGEE)}))
        self.assertIn("Guided calculation", g)
        self.assertIn("apogee_m &gt;= 20 km", g)


if __name__ == "__main__":
    unittest.main()
