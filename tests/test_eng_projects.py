"""P2: engineering project store (eng/projects.py), experiment links, assessment, export and the tool actions."""
import hashlib
import json
import os
import sys
import tempfile
import threading
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from eng import EngError, projects as P, registry as R  # noqa: E402
from eng.experiments import ExperimentStore, input_hash  # noqa: E402

P0_OVER_P_M2 = 1.8 ** 3.5            # isentropic stagnation ratio at M = 2, gamma = 1.4 (closed form): 7.8244
P_11KM_GEOPOTENTIAL = 22632.06       # U.S. Standard Atmosphere 1976 table, H = 11 km


def sha(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.eng = self.tmp.name
        self.exps = ExperimentStore(os.path.join(self.eng, "experiments"))
        self.store = P.ProjectStore(os.path.join(self.eng, "projects"))

    def tearDown(self):
        self.tmp.cleanup()

    def project(self, **kw):
        return self.store.create(kw.pop("title", "Sounding rocket"), brief=kw.pop("brief", "Reach 20 km"), objectives=["apogee", "recovery"])

    def req(self, pid, output, comp, target, unit, model=None, tol=None, text="req"):
        return self.store.add(pid, "requirement", {"text": text, "acceptance": {"output": output, "comparator": comp, "target": target,
                                                                                "unit": unit, "model": model, "tolerance": tol}})


class Persistence(Base):
    def test_create_and_reload_after_restart(self):
        p = self.project()
        self.assertEqual(p["schema"], "prometheus.eng_project/1")
        self.assertRegex(p["id"], P.ID_RE)
        self.assertEqual(p["rev"], 1)
        p = self.store.add(p["id"], "constraint", {"text": "Total mass under 50 kg", "kind": "hard"})
        again = P.ProjectStore(os.path.join(self.eng, "projects")).get(p["id"])   # a new store = a restart
        self.assertEqual(again["constraints"][0]["text"], "Total mass under 50 kg")
        self.assertEqual(again["rev"], 2)
        self.assertEqual(again["objectives"], ["apogee", "recovery"])
        on_disk = json.load(open(os.path.join(self.eng, "projects", p["id"] + ".json"), encoding="utf-8"))
        self.assertNotIn("read_only", on_disk)

    def test_list(self):
        a = self.project(title="A")
        self.req(a["id"], "apogee_m", ">=", 20, "km")
        listing = self.store.list()
        self.assertEqual(listing["unreadable"], [])
        self.assertEqual(listing["projects"][0]["counts"]["requirements"], 1)

    def test_stale_writer_is_refused(self):
        p = self.project()
        rev = p["rev"]
        self.store.add(p["id"], "assumption", {"text": "Sea-level launch"})            # someone else changes it
        before = sha(os.path.join(self.eng, "projects", p["id"] + ".json"))
        with self.assertRaisesRegex(EngError, "changed since it was opened"):
            self.store.add(p["id"], "assumption", {"text": "stale"}, expected_rev=rev)
        self.assertEqual(sha(os.path.join(self.eng, "projects", p["id"] + ".json")), before)

    def test_concurrent_changes_are_all_kept(self):
        p = self.project()

        def add(i):
            self.store.add(p["id"], "assumption", {"text": f"assumption {i}"})
        threads = [threading.Thread(target=add, args=(i,)) for i in range(12)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        got = self.store.get(p["id"])
        self.assertEqual(len(got["assumptions"]), 12)
        self.assertEqual(len({a["id"] for a in got["assumptions"]}), 12)
        self.assertEqual(got["rev"], 13)

    def test_corrupt_file_is_moved_aside_not_overwritten(self):
        p = self.project()
        path = os.path.join(self.eng, "projects", p["id"] + ".json")
        with open(path, "w", encoding="utf-8") as f:
            f.write('{"schema": "prometheus.eng_project/1", "id": "' + p["id"] + '", "title": "half')
        with self.assertRaisesRegex(EngError, "moved aside"):
            self.store.get(p["id"])
        self.assertFalse(os.path.exists(path))
        aside = [n for n in os.listdir(os.path.dirname(path)) if ".corrupt." in n]
        self.assertEqual(len(aside), 1)
        self.assertIn('"title": "half', open(os.path.join(os.path.dirname(path), aside[0]), encoding="utf-8").read())
        self.assertEqual(self.store.list()["unreadable"][0]["reason"], "moved aside after a failed read")

    def test_foreign_json_is_left_alone(self):
        path = os.path.join(self.eng, "projects", "PRJ-20260101-000000-abcd.json")
        self.assertEqual(self.store.list(), {"projects": [], "unreadable": []})   # no folder yet: listing works and creates nothing
        self.assertFalse(os.path.exists(os.path.dirname(path)))
        os.makedirs(os.path.dirname(path))
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"hello": "world"}, f)
        before = sha(path)
        self.assertEqual(len(self.store.list()["unreadable"]), 1)
        with self.assertRaisesRegex(EngError, "not an engineering project"):
            self.store.get("PRJ-20260101-000000-abcd")
        with self.assertRaises(EngError):
            self.store.add("PRJ-20260101-000000-abcd", "assumption", {"text": "x"})
        self.assertEqual(sha(path), before)

    def test_newer_schema_is_read_only(self):
        p = self.project()
        path = os.path.join(self.eng, "projects", p["id"] + ".json")
        rec = json.load(open(path, encoding="utf-8"))
        rec["schema"] = "prometheus.eng_project/2"
        rec["future_field"] = {"kept": True}
        with open(path, "w", encoding="utf-8") as f:
            json.dump(rec, f)
        before = sha(path)
        got = self.store.get(p["id"])
        self.assertTrue(got["read_only"])
        self.assertTrue(self.store.list()["projects"][0]["read_only"])
        with self.assertRaisesRegex(EngError, "read-only"):
            self.store.add(p["id"], "assumption", {"text": "x"})
        with self.assertRaisesRegex(EngError, "read-only"):
            self.store.update(p["id"], title="renamed")
        self.assertEqual(sha(path), before)

    def test_schema_change_backs_up_the_old_file_first(self):
        """No migration exists yet; this checks the rule a future one relies on: the old file is copied before an upgrade."""
        p = self.project()
        path = os.path.join(self.eng, "projects", p["id"] + ".json")
        old = open(path, "rb").read()
        with mock.patch.object(P, "SCHEMA_VERSION", 2), mock.patch.object(P, "SCHEMA", "prometheus.eng_project/2"):
            new = self.store.add(p["id"], "assumption", {"text": "after upgrade"})
        self.assertEqual(new["schema"], "prometheus.eng_project/2")
        bak = os.path.join(self.eng, "projects", f"{p['id']}.v1.bak.json")
        self.assertEqual(open(bak, "rb").read(), old)
        self.assertEqual(self.store.list()["unreadable"], [])      # the backup is not mistaken for a project

    def test_bad_ids_and_kinds(self):
        for bad in ("../x", "PRJ-1", "", None):
            with self.assertRaises(EngError):
                self.store.get(bad)
        p = self.project()
        with self.assertRaises(EngError):
            self.store.add(p["id"], "wish", {"text": "x"})
        with self.assertRaises(EngError):
            self.store.update(p["id"], rev=9)
        with self.assertRaises(EngError):
            self.store.create("   ")


class Items(Base):
    def test_requirement_needs_a_criterion(self):
        p = self.project()
        with self.assertRaisesRegex(EngError, "acceptance criterion"):
            self.store.add(p["id"], "requirement", {"text": "Be good"})
        p = self.store.add(p["id"], "requirement", {"text": "Survive landing", "acceptance_text": "no visible damage after a drop test"})
        self.assertIsNone(p["requirements"][0]["acceptance"])

    def test_acceptance_validation(self):
        p = self.project()
        bad = [({"output": "apogee_m", "comparator": "~", "target": 1, "unit": "m"}, "comparator"),
               ({"output": "apogee_m", "comparator": ">=", "target": "high", "unit": "m"}, "finite number"),
               ({"output": "apogee_m", "comparator": ">=", "target": float("nan"), "unit": "m"}, "finite number"),
               ({"output": "apogee_m", "comparator": ">=", "target": 1, "unit": "furlong"}, "unit"),
               ({"output": "apogee_m", "comparator": "within", "target": 1, "unit": "m"}, "tolerance"),
               ({"output": "apogee_m", "comparator": ">=", "target": 1, "unit": "m", "tolerance": 1}, "only with 'within'"),
               ({"output": "apogee m", "comparator": ">=", "target": 1, "unit": "m"}, "output"),
               ({"output": "apogee_m", "comparator": ">=", "target": 1, "unit": "m", "model": "warp_drive"}, "unknown model")]
        for acc, msg in bad:
            with self.subTest(acc):
                with self.assertRaisesRegex(EngError, msg):
                    self.store.add(p["id"], "requirement", {"text": "x", "acceptance": acc})
        self.assertEqual(self.store.get(p["id"])["requirements"], [])

    def test_ids_are_never_reused_and_removal_is_kept_in_history(self):
        p = self.project()
        for t in ("a", "b"):
            p = self.store.add(p["id"], "risk", {"text": t})
        p = self.store.remove(p["id"], "risk", "K2")
        p = self.store.add(p["id"], "risk", {"text": "c"})
        self.assertEqual([k["id"] for k in p["risks"]], ["K1", "K3"])
        removed = [h for h in p["history"] if h["action"] == "removed risk"][0]
        self.assertEqual(removed["detail"]["removed"]["text"], "b")

    def test_references_block_removal(self):
        p = self.project()
        p = self.req(p["id"], "apogee_m", ">=", 20, "km")
        p = self.store.add(p["id"], "decision", {"title": "Motor", "decision": "Use the K-class motor", "rationale": "meets R1 with margin",
                                                 "requirements": ["R1"]})
        with self.assertRaisesRegex(EngError, "referenced by D1"):
            self.store.remove(p["id"], "requirement", "R1")
        with self.assertRaisesRegex(EngError, "unknown requirement R9"):
            self.store.add(p["id"], "decision", {"title": "x", "decision": "y", "rationale": "z", "requirements": ["R9"]})

    def test_decision_supersedes(self):
        p = self.project()
        p = self.store.add(p["id"], "decision", {"title": "Fins", "decision": "Three fins", "rationale": "simplest", "status": "accepted"})
        p = self.store.add(p["id"], "decision", {"title": "Fins", "decision": "Four fins", "rationale": "stability margin was 0.8 cal",
                                                 "status": "accepted", "supersedes": "D1", "alternatives": "three fins\nlonger body"})
        d1, d2 = p["decisions"]
        self.assertEqual((d1["status"], d1["superseded_by"]), ("superseded", "D2"))
        self.assertEqual(d2["alternatives"], ["three fins", "longer body"])
        with self.assertRaisesRegex(EngError, "rationale is required"):
            self.store.add(p["id"], "decision", {"title": "x", "decision": "y"})

    def test_revisions_and_current(self):
        p = self.project()
        p = self.store.add(p["id"], "revision", {"name": "Baseline", "parameters": {"isp_vac_s": 220}})
        p = self.store.add(p["id"], "revision", {"name": "Longer burn", "parent": "V1", "parameters": {"isp_vac_s": 230}})
        self.assertEqual(p["current_revision"], "V2")
        p = self.store.add(p["id"], "revision", {"name": "Side study", "make_current": False})
        self.assertEqual(p["current_revision"], "V2")
        with self.assertRaisesRegex(EngError, "referenced by V2"):
            self.store.remove(p["id"], "revision", "V1")
        p = self.store.remove(p["id"], "revision", "V2")
        self.assertEqual(p["current_revision"], "V1")
        with self.assertRaises(EngError):
            self.store.add(p["id"], "revision", {"name": "x", "parameters": {"bad": float("inf")}})
        with self.assertRaises(EngError):
            self.store.update(p["id"], current_revision="V9")

    def test_hardware_evidence_needs_a_reference(self):
        p = self.project()
        with self.assertRaisesRegex(EngError, "measured data"):
            self.store.add(p["id"], "evidence", {"text": "bench test", "kind": "hardware"})

    def test_edit_keeps_id_and_records_before(self):
        p = self.project()
        p = self.store.add(p["id"], "constraint", {"text": "mass < 50 kg"})
        p = self.store.edit(p["id"], "constraint", "C1", {"text": "mass < 45 kg"})
        self.assertEqual(p["constraints"][0]["id"], "C1")
        self.assertEqual(p["constraints"][0]["kind"], "hard")
        self.assertEqual(p["history"][-1]["detail"]["before"]["text"], "mass < 50 kg")


class Links(Base):
    def test_link_does_not_touch_the_experiment(self):
        p = self.project()
        rec = self.exps.run("isentropic", {"M": 2}, title="M2")
        path = self.exps._path(rec["id"])
        before = sha(path)
        p = self.store.add(p["id"], "revision", {"name": "Baseline"})
        p = self.req(p["id"], "p0_over_p", ">=", 7.8, "-")
        p = self.store.link_experiment(p["id"], self.exps, rec["id"], revision="V1", requirements=["R1"], note="first run")
        self.assertEqual(sha(path), before)
        link = p["experiments"][0]
        self.assertEqual(link["snapshot"]["record_sha256"], before)
        self.assertEqual(link["snapshot"]["input_hash"], input_hash("isentropic", {"M": 2}))
        self.assertEqual(link["snapshot"]["model_version"], "1.0.0")
        with self.assertRaisesRegex(EngError, "no experiment"):
            self.store.link_experiment(p["id"], self.exps, "EXP-20260101-000000-0000")
        with self.assertRaisesRegex(EngError, "no revision"):
            self.store.link_experiment(p["id"], self.exps, rec["id"], revision="V7")
        with self.assertRaisesRegex(EngError, "unknown requirement"):
            self.store.link_experiment(p["id"], self.exps, rec["id"], requirements=["R5"])

    def test_old_v1_experiment_links_and_stays_unchanged(self):
        eid = "EXP-20261101-120000-ab12"
        out = R.run("isentropic", M=2)["results"]
        old = {"schema": "prometheus.experiment/1", "id": eid, "title": "old", "kind": "calculation", "objective": "", "model": "isentropic",
               "inputs": {"M": 2}, "outputs": out, "units": {}, "assumptions": [], "validation_status": "simulation tested", "tags": [],
               "parent": None, "created_at": "2026-11-01T12:00:00", "software": {"eng_model_version": "1.0.0"}, "data_files": [], "notes": [],
               "input_hash": input_hash("isentropic", {"M": 2})}
        path = os.path.join(self.exps.root, eid + ".json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(old, f)
        before = sha(path)
        p = self.project()
        p = self.req(p["id"], "p0_over_p", ">=", 7.8, "-")
        p = self.store.link_experiment(p["id"], self.exps, eid, requirements=["R1"])
        self.assertEqual(sha(path), before)
        a = P.assess(p, self.exps)[0]
        self.assertEqual(a["verdict"], "met")
        self.assertEqual(a["evidence"][0]["unit_source"], "model metadata (the record has no output units)")
        self.assertTrue(self.exps.rerun(eid)["reproduced"])

    def test_runs_recorded_in_a_project_carry_project_and_revision(self):
        rec = self.exps.run("isentropic", {"M": 2}, title="in project", project="PRJ-20260101-000000-abcd", revision="V1")
        self.assertEqual((rec["project"], rec["revision"]), ("PRJ-20260101-000000-abcd", "V1"))
        listed = self.exps.list()[0]
        self.assertEqual(listed["project"], "PRJ-20260101-000000-abcd")
        plain = self.exps.run("isentropic", {"M": 2}, title="plain")
        self.assertNotIn("project", plain)

    def test_unlink_and_cited_experiments(self):
        p = self.project()
        rec = self.exps.run("isentropic", {"M": 2}, title="M2")
        p = self.store.link_experiment(p["id"], self.exps, rec["id"])
        p = self.store.add(p["id"], "decision", {"title": "x", "decision": "y", "rationale": "z", "experiments": [rec["id"]]})
        with self.assertRaisesRegex(EngError, "cited by D1"):
            self.store.unlink_experiment(p["id"], rec["id"])
        p = self.store.remove(p["id"], "decision", "D1")
        p = self.store.unlink_experiment(p["id"], rec["id"])
        self.assertEqual(p["experiments"], [])
        self.assertTrue(os.path.exists(self.exps._path(rec["id"])))

    def test_reports_must_be_in_the_engineering_folder(self):
        p = self.project()
        inside = os.path.join(self.eng, "reports", "r.md")
        os.makedirs(os.path.dirname(inside))
        open(inside, "w").write("# r")
        p = self.store.link_report(p["id"], inside, self.eng)
        self.assertEqual(p["reports"][0]["path"], "reports/r.md")
        outside = os.path.join(tempfile.gettempdir(), "elsewhere.md")
        open(outside, "w").write("x")
        with self.assertRaisesRegex(EngError, "engineering data folder"):
            self.store.link_report(p["id"], outside, self.eng)
        os.remove(outside)


class Assessment(Base):
    def linked(self, model, inputs, *reqs, revision=None):
        p = self.project()
        rec = self.exps.run(model, inputs, title=model)
        for r in reqs:
            p = self.req(p["id"], *r)
        ids = [r["id"] for r in p["requirements"]]
        p = self.store.link_experiment(p["id"], self.exps, rec["id"], requirements=ids, revision=revision)
        return p, rec, {a["id"]: a for a in P.assess(p, self.exps)}

    def test_against_closed_form_reference(self):
        p, rec, a = self.linked("isentropic", {"M": 2}, ("p0_over_p", ">=", 7.82, "-"), ("p0_over_p", "<", 7.82, "-"),
                               ("p0_over_p", "within", round(P0_OVER_P_M2, 4), "-", None, 1e-4))
        self.assertAlmostEqual(rec["outputs"]["p0_over_p"], P0_OVER_P_M2, places=9)
        self.assertEqual([a[k]["verdict"] for k in ("R1", "R2", "R3")], ["met", "not met", "met"])
        self.assertEqual(a["R1"]["strongest_validation"], "simulation tested")
        self.assertIn("not by a physical measurement", a["R1"]["notes"][0])

    def test_unit_conversion_against_the_1976_table(self):
        p, rec, a = self.linked("standard_atmosphere_1976", {"altitude_m": 11000, "altitude_type": "geopotential"},
                               ("pressure_Pa", "within", P_11KM_GEOPOTENTIAL / 1000, "kPa", None, 0.05),
                               ("pressure_Pa", "<=", 3.2, "psi"), ("pressure_Pa", ">=", 1, "m"), ("temperature_K", "within", -56.5, "degC", None, 0.01))
        self.assertEqual(a["R1"]["verdict"], "met")
        self.assertAlmostEqual(a["R1"]["evidence"][0]["value_in_criterion_unit"], 22.632, places=2)
        self.assertEqual(a["R2"]["verdict"], "not met")         # 22.632 kPa = 3.2825 psi
        self.assertAlmostEqual(a["R2"]["evidence"][0]["value_in_criterion_unit"], 3.2825, places=3)
        self.assertEqual(a["R3"]["verdict"], "inconclusive")    # a pressure cannot be compared with a length
        self.assertIn("cannot compare", a["R3"]["evidence"][0]["detail"])
        self.assertEqual(a["R4"]["verdict"], "met")             # 216.65 K = -56.5 degC

    def test_missing_wrong_and_non_finite_outputs(self):
        p, rec, a = self.linked("fatigue", R.EXAMPLES["fatigue"], ("cycles_to_failure", ">=", 1e6, "-"), ("no_such_output", ">=", 1, "-"),
                               ("n_goodman", ">=", 1, "-", "shaft"))
        self.assertEqual(rec["outputs"]["cycles_to_failure"], "inf")
        self.assertEqual(a["R1"]["verdict"], "inconclusive")
        self.assertIn("not a finite number", a["R1"]["evidence"][0]["detail"])
        self.assertIn("stored no output", a["R2"]["evidence"][0]["detail"])
        self.assertIn("criterion is for model shaft", a["R3"]["evidence"][0]["detail"])

    def test_no_evidence_waived_and_written_evidence(self):
        p = self.project()
        p = self.req(p["id"], "apogee_m", ">=", 20, "km")
        p = self.req(p["id"], "apogee_m", ">=", 20, "km")
        p = self.store.edit(p["id"], "requirement", "R2", {"status": "waived"})
        p = self.store.add(p["id"], "requirement", {"text": "drop test", "acceptance_text": "no damage"})
        p = self.store.add(p["id"], "evidence", {"text": "drop test report", "kind": "document", "ref": "docs/drop.md", "supports": ["R3"]})
        a = {x["id"]: x for x in P.assess(p, self.exps)}
        self.assertEqual((a["R1"]["verdict"], a["R2"]["verdict"], a["R3"]["verdict"]), ("no evidence", "waived", "written evidence only"))

    def test_earlier_revision_changed_and_missing_records(self):
        p = self.project()
        p = self.store.add(p["id"], "revision", {"name": "V1 baseline"})
        p = self.req(p["id"], "p0_over_p", ">=", 7.8, "-")
        r1 = self.exps.run("isentropic", {"M": 2}, title="a")
        r2 = self.exps.run("isentropic", {"M": 2}, title="b")
        p = self.store.link_experiment(p["id"], self.exps, r1["id"], revision="V1", requirements=["R1"])
        p = self.store.link_experiment(p["id"], self.exps, r2["id"], requirements=["R1"])
        p = self.store.add(p["id"], "revision", {"name": "V2"})
        self.exps.add_note(r2["id"], "edited after linking")
        a = P.assess(p, self.exps)[0]
        self.assertTrue(a["evidence"][0]["earlier_revision"])
        self.assertTrue(a["evidence"][1]["changed_since_linked"])
        self.assertEqual(len(a["notes"]), 3)
        os.remove(self.exps._path(r1["id"]))
        a = P.assess(p, self.exps)[0]
        self.assertEqual(a["verdict"], "inconclusive")
        self.assertEqual(a["evidence"][0]["result"], "missing")


class Export(Base):
    def test_export_contains_everything_with_provenance(self):
        p = self.project()
        p = self.store.add(p["id"], "revision", {"name": "Baseline", "parameters": {"M": 2}})
        p = self.req(p["id"], "p0_over_p", ">=", 7.8, "-", text="Stagnation pressure ratio at least 7.8")
        rec = self.exps.run("isentropic", {"M": 2}, title="M2 run", project=p["id"], revision="V1")
        self.exps.attach_table(rec["id"], "bench", [{"t": 0, "p": 1.0}])
        p = self.store.link_experiment(p["id"], self.exps, rec["id"], revision="V1", requirements=["R1"])
        p = self.store.add(p["id"], "decision", {"title": "Inlet", "decision": "Design for M2", "rationale": "R1 met with margin",
                                                 "requirements": ["R1"], "experiments": [rec["id"]]})
        p = self.store.add(p["id"], "risk", {"text": "real-gas effects", "mitigation": "stay below M5"})
        ghost = "EXP-20260101-000000-0000"
        p["experiments"].append({"id": ghost, "requirements": []})        # a link whose record has gone (shown, not hidden)
        files = P.export(p, self.exps, os.path.join(self.eng, "out"), self.eng)
        b = json.load(open(files["json"], encoding="utf-8"))
        self.assertEqual(b["schema"], "prometheus.eng_project_export/1")
        self.assertEqual(b["project"]["requirements"][0]["text"], "Stagnation pressure ratio at least 7.8")
        self.assertEqual(b["project"]["decisions"][0]["rationale"], "R1 met with margin")
        got = b["experiments"][rec["id"]]
        self.assertEqual(got["record"]["inputs"], {"M": 2})
        self.assertEqual(got["record"]["input_hash"], rec["input_hash"])
        self.assertEqual(got["file_sha256"], sha(self.exps._path(rec["id"])))
        self.assertEqual(got["record"]["units"]["outputs"]["p0_over_p"], "-")
        self.assertEqual(b["assessment"][0]["verdict"], "met")
        self.assertEqual(b["missing_experiments"][0]["id"], ghost)
        self.assertTrue(os.path.exists(os.path.join(self.eng, "out", f"{p['id']}-data", f"{rec['id']}_bench.csv")))
        md = open(files["md"], encoding="utf-8").read()
        for s in ("Stagnation pressure ratio at least 7.8", "Design for M2", "R1 met with margin", rec["id"], "isentropic (1.0.0)",
                  rec["input_hash"][:12], "real-gas effects", "**missing**", "V1 Baseline", "not from measurements"):
            self.assertIn(s, md)


class Tool(unittest.TestCase):
    def setUp(self):
        import prometheus as p
        self.p = p
        self.tmp = tempfile.TemporaryDirectory()
        self.patch = mock.patch.object(p, "ENG_DIR", self.tmp.name)
        self.patch.start()
        self.store = P.ProjectStore(os.path.join(self.tmp.name, "projects"))
        self.prj = self.store.create("Tool project")
        self.prj = self.store.add(self.prj["id"], "revision", {"name": "Baseline"})
        self.prj = self.store.add(self.prj["id"], "requirement", {"text": "ratio", "acceptance": {"output": "p0_over_p", "comparator": ">=", "target": 7.8, "unit": "-"}})

    def tearDown(self):
        self.patch.stop()
        self.tmp.cleanup()

    def lab(self, action, **kw):
        return self.p.dispatch_tool("engineering_lab", {"action": action, **kw})

    def test_run_into_a_project(self):
        pid = self.prj["id"]
        out = self.lab("run", model="isentropic", params={"M": 2}, record=True, project_id=pid, revision="V1", requirements=["R1"])
        self.assertEqual(out["status"], "success", out)
        rec = json.load(open(os.path.join(self.tmp.name, "experiments", out["experiment_id"] + ".json"), encoding="utf-8"))
        self.assertEqual((rec["project"], rec["revision"]), (pid, "V1"))
        prj = self.store.get(pid)
        self.assertEqual(prj["experiments"][0]["requirements"], ["R1"])
        self.assertEqual(prj["history"][-1]["source"], "engineering_lab tool")
        a = self.lab("project_assess", project_id=pid)
        self.assertEqual(a["requirements"][0]["verdict"], "met")
        rep = self.lab("report", experiment_id=out["experiment_id"], project_id=pid, formats=["md"])
        self.assertEqual(rep["status"], "success", rep)
        self.assertTrue(all(r["experiment"] == out["experiment_id"] for r in self.store.get(pid)["reports"]))
        exp = self.lab("project_export", project_id=pid)
        self.assertTrue(os.path.exists(exp["files"]["json"]))
        self.assertEqual(self.lab("project_list")["projects"][0]["id"], pid)
        self.assertEqual(self.lab("project_get", project_id=pid)["project"]["title"], "Tool project")

    def test_bad_project_requests_leave_no_orphan_record(self):
        pid = self.prj["id"]
        exp_dir = os.path.join(self.tmp.name, "experiments")
        count = lambda: len([n for n in os.listdir(exp_dir) if n.endswith(".json")]) if os.path.isdir(exp_dir) else 0  # noqa: E731
        for kw in ({"project_id": pid, "revision": "V9"}, {"project_id": "PRJ-20260101-000000-abcd"}, {"project_id": pid, "record": False}):
            out = self.lab("run", model="isentropic", params={"M": 2}, **{"record": True, **kw})
            self.assertEqual(out["status"], "error", kw)
        self.assertEqual(count(), 0)

    def test_link_existing(self):
        pid = self.prj["id"]
        out = self.lab("run", model="isentropic", params={"M": 2}, record=True)
        res = self.lab("project_link", project_id=pid, experiment_id=out["experiment_id"], revision="V1")
        self.assertEqual(res["status"], "success", res)
        self.assertEqual(self.lab("project_link", project_id=pid, experiment_id="EXP-20260101-000000-0000")["status"], "error")
        self.assertIn("project_assess", self.lab("nonsense")["message"])




class DesktopView(unittest.TestCase):
    """The Engineering projects view: dialogs submit through the store, refusals stay in the dialog, conflicts reload."""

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

    def tearDown(self):
        self.patch.stop()
        self.view.deleteLater()
        self.tmp.cleanup()

    def dialog(self, values, opener):
        """Open a dialog through the view, fill it and press Save; return (accepted, error text)."""
        seen = {}

        def fake_exec(dlg):
            for k, v in values.items():
                w = dlg.widgets[k]
                if hasattr(w, "setPlainText"):
                    w.setPlainText(str(v))
                elif hasattr(w, "findData"):
                    w.setCurrentIndex(w.findData(v))
                else:
                    w.setText(str(v))
            dlg._save()
            seen["error"] = dlg.error.text() if not dlg.error.isHidden() else ""
            return dlg.result()
        with mock.patch.object(self.V.FormDialog, "exec", fake_exec):
            opener()
        return seen.get("error", "")

    def test_create_requirement_link_and_conflict(self):
        self.assertEqual(self.view.body.currentIndex(), 0)
        self.dialog({"title": "Bracket", "brief": "Holds the arm motor", "objectives": "stiff\nlight"}, self.view.new_project)
        p = self.view.project
        self.assertEqual((p["title"], p["objectives"]), ("Bracket", ["stiff", "light"]))
        self.assertEqual(self.view.body.currentIndex(), 1)
        err = self.dialog({"text": "Margin", "comparator": ">=", "output": "p0_over_p", "target": "lots", "unit": "-"}, self.view.add_requirement)
        self.assertIn("Target must be a number", err)
        err = self.dialog({"text": "Margin", "comparator": "", "acceptance_text": ""}, self.view.add_requirement)
        self.assertIn("acceptance criterion", err)
        self.assertEqual(self.view.store.get(p["id"])["requirements"], [])
        self.assertEqual(self.dialog({"text": "Pressure ratio at least 7.8", "comparator": ">=", "output": "p0_over_p", "target": "7.8", "unit": "-"},
                                     self.view.add_requirement), "")
        self.assertEqual(self.view.project["requirements"][0]["acceptance"]["target"], 7.8)
        rec = self.view.exps.run("isentropic", {"M": 2}, title="M2")
        self.dialog({"experiment": rec["id"], "requirements": "R1"}, self.view.link_experiment)
        self.assertEqual(self.view.assessment["R1"]["verdict"], "met")
        self.assertIn("met", self.view.lists["requirement"].item(0).text())
        self.view.store.add(p["id"], "assumption", {"text": "changed elsewhere"})        # another window saves first
        self.dialog({"text": "Mass under 2 kg"}, lambda: self.view.add_item("constraint"))
        self.assertTrue(any(t == "The project changed elsewhere" for t, _tone, _b in self.notes))
        fresh = self.view.store.get(p["id"])
        self.assertEqual((fresh["constraints"], len(fresh["assumptions"])), ([], 1))
        self.assertEqual(self.view.project["rev"], fresh["rev"])                    # the view reloaded
        self.view.lists["link"].setCurrentRow(0)
        self.view.remove_selected("link")
        self.assertEqual(self.view.project["experiments"], [])
        self.assertTrue(os.path.exists(self.view.exps._path(rec["id"])))

    def test_compare_revisions_from_the_revisions_tab(self):
        from eng import compare
        p = self.view.store.create("Joint")
        bolt = dict(d=0.012, pitch=0.00175, grip=0.03, load_per_bolt=5000)
        self.view.store.add(p["id"], "revision", {"name": "Short grip", "parameters": bolt})
        self.view.store.add(p["id"], "revision", {"name": "Long grip", "parameters": dict(bolt, grip=0.05), "parent": "V1"})
        self.view.refresh()
        self.view.open(p["id"])
        calls = []

        def lab(action, project_id, revisions):   # what the desktop core does: the audited tool, from stored runs
            calls.append((action, project_id, revisions))
            return {"status": "success", "comparison": compare.compare_revisions(self.view.store.get(project_id), self.view.exps, revisions)}
        self.view.core = type("Core", (), {"engineering_lab": staticmethod(lab)})()
        self.view.compare_revisions()
        self.assertEqual(self.notes[-1][0], "Nothing to compare yet")                  # no runs linked yet
        for rev, params in (("V1", bolt), ("V2", dict(bolt, grip=0.05))):
            rec = self.view.exps.run("bolted_joint", params, project=p["id"], revision=rev)
            self.view.store.link_experiment(p["id"], self.view.exps, rec["id"], revision=rev)
        self.view.open(p["id"])
        self.view.lists["revision"].setCurrentRow(1)                                  # V2 compares with its parent V1
        self.view.compare_revisions()
        self.assertEqual(calls[-1], ("compare", p["id"], ["V1", "V2"]))
        text = self.view.detail.toPlainText()
        self.assertIn("Like for like", text)
        self.assertIn("Inputs that differ", text)
        self.assertIn("grip", text)
        self.assertIn("no model was run", text)

    def test_unreadable_files_are_reported(self):
        os.makedirs(os.path.join(self.tmp.name, "projects"))
        with open(os.path.join(self.tmp.name, "projects", "PRJ-20260101-000000-abcd.json"), "w") as f:
            f.write("{not json")
        self.view.refresh()
        self.assertFalse(self.view.unreadable.isHidden())
        self.assertIn("left unchanged", self.view.unreadable.text())


class Packaging(unittest.TestCase):
    def test_every_eng_module_is_bundled(self):
        """The Windows build lists the eng modules explicitly; a module missing there is missing from the installed app."""
        spec = open(os.path.join(ROOT, "packaging", "prometheus.spec"), encoding="utf-8").read()
        mods = sorted(n[:-3] for n in os.listdir(os.path.join(ROOT, "eng")) if n.endswith(".py") and n != "__init__.py")
        missing = [m for m in mods if f'"eng.{m}"' not in spec]
        self.assertEqual(missing, [])

if __name__ == "__main__":
    unittest.main()
