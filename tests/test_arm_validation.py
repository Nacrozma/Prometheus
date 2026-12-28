"""eng/arm_validation.py: the physical validation sequence, its templates and its scoring (P5 sections 10-11).
The central rule: no evidence is never shown as a pass."""
import inspect
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import arm_bridge as br  # noqa: E402
import arm_gesture  # noqa: E402
from eng import EngError  # noqa: E402
from eng import arm_validation as av  # noqa: E402
from eng.calibration import PARAMETERS  # noqa: E402
from eng.experiments import ExperimentStore  # noqa: E402


def filled(step_id, values, group="", operator="Ada", confirm=True):
    rec = av.record_template(step_id)
    rec.update(operator=operator, date="2026-12-28", criterion_confirmed_by_owner=confirm)
    rec["measurements"] = [{"group": group, "trial": i + 1, "value": v, "unit": av.get(step_id).unit} for i, v in enumerate(values)]
    return rec


class Sequence(unittest.TestCase):
    def test_covers_every_required_validation(self):
        titles = " ".join(s.title.lower() for s in av.STEPS)
        for topic in ("dimension", "mass", "centres of mass", "torque", "power supply", "joint limits", "accuracy", "repeatability",
                      "payload", "communication loss", "emergency stop", "isolation", "lighting"):
            self.assertIn(topic, titles)
        self.assertEqual(len(set(av.STEP_IDS)), len(av.STEP_IDS))

    def test_every_step_is_complete(self):
        for s in av.STEPS:
            with self.subTest(s.id):
                self.assertTrue(s.method and s.equipment and s.prerequisites and s.unit and s.repeats >= 1)
                self.assertIn(s.criterion.status, av.CRITERION_STATUSES)
                self.assertTrue(s.criterion.basis)
                if s.criterion.status == "UNVERIFIED":
                    self.assertIsNone(s.criterion.limit)               # no invented numbers
                else:
                    self.assertIsNotNone(s.criterion.limit)
                for p in s.calibration:
                    self.assertIn(p, PARAMETERS)
                self.assertIn("value", s.columns)

    def test_design_criteria_match_the_code(self):
        self.assertAlmostEqual(av.get("V10").criterion.limit, br.WATCHDOG_S + 0.1)
        self.assertEqual(inspect.signature(arm_gesture.GestureController).parameters["hold_lost_frames"].default, av._HOLD_FRAMES)
        for n, (lo, hi) in zip(br.JOINT_NAMES, br.LIMITS_DEG):
            self.assertIn(f"{n} {lo}..{hi}", " ".join(av.get("V06").method))

    def test_the_gesture_design_claim_holds(self):
        c = arm_gesture.GestureController(arm_after=3)
        sent = None
        for _ in range(12):
            cmd = c.step(arm_gesture.synthetic_hand(0.3, 0.5, 0.15))
            sent = cmd.servo_deg if cmd.send else sent
        after = [c.step(None) for _ in range(40)]
        held = [a for a in after if a.send]
        self.assertLessEqual(len(held), av._HOLD_FRAMES)
        self.assertTrue(all(a.servo_deg == sent for a in held))       # never a changed target without a hand
        self.assertFalse(any(a.send for a in after[av._HOLD_FRAMES:]))

    def test_generated_docs_and_templates_are_current(self):
        self.assertEqual(av.check_templates(os.path.join(ROOT, "docs", "hardware")), [],
                         "run: python -m eng.arm_validation --write-templates docs/hardware")
        self.assertIn("NOT PERFORMED", av.sequence_markdown())

    def test_templates_are_empty_records(self):
        for sid in av.STEP_IDS:
            rec = av.record_template(sid)
            self.assertEqual(rec["measurements"], [])
            self.assertEqual(rec["result"], "NOT RUN")
            self.assertEqual(av.score(rec)["result"], "NOT RUN")
            json.dumps(rec)


class Scoring(unittest.TestCase):
    def test_no_evidence_is_never_a_pass(self):
        self.assertEqual(av.score(av.record_template("V10"))["result"], "NOT RUN")
        rec = filled("V10", [0.4] * 10, operator="")
        self.assertEqual(av.score(rec)["result"], "INCOMPLETE")         # who and when are required
        rec = filled("V10", [0.4] * 9)
        self.assertEqual(av.score(rec)["result"], "INCOMPLETE")         # 10 repeats required
        rec = filled("V10", [0.4, float("nan")] + [0.4] * 8)
        self.assertEqual(av.score(rec)["result"], "INCOMPLETE")         # a NaN is not a measurement

    def test_design_criterion_pass_and_fail(self):
        self.assertEqual(av.score(filled("V10", [0.42] * 10))["result"], "PASS")
        self.assertEqual(av.score(filled("V10", [0.42] * 9 + [0.9]))["result"], "FAIL")
        rec = filled("V10", [0.42] * 10)
        rec["measurements"][3]["fail_flag"] = "moved on reconnect"     # a qualitative failure overrides the numbers
        out = av.score(rec)
        self.assertEqual(out["result"], "FAIL")
        self.assertIn("moved on reconnect", out["fail_flags"])

    def test_unverified_criteria_can_never_pass(self):
        out = av.score(filled("V11", [40.0] * 10))
        self.assertEqual(out["result"], "NO CRITERION")
        self.assertIn("UNVERIFIED", out["why"])

    def test_proposed_criteria_need_the_owner(self):
        self.assertEqual(av.score(filled("V12", [0.0] * 3, confirm=False))["result"], "NO CRITERION")
        self.assertEqual(av.score(filled("V12", [0.0] * 3))["result"], "PASS")
        self.assertEqual(av.score(filled("V12", [0.0, 0.0, 5.9]))["result"], "FAIL")

    def test_groups_need_their_own_repeats(self):
        rec = filled("V01", [100.0, 100.2, 100.1, 100.3, 100.0], group="L1")
        rec["measurements"] += [{"group": "L2", "trial": 1, "value": 90.0}]
        out = av.score(rec)
        self.assertEqual(out["result"], "INCOMPLETE")
        self.assertIn("L2", out["why"])

    def test_unknown_step(self):
        with self.assertRaises(EngError):
            av.get("V99")


class Store(unittest.TestCase):
    def test_only_a_pass_is_hardware_tested(self):
        store = ExperimentStore(tempfile.mkdtemp())
        ok = av.record_to_store(filled("V10", [0.42] * 10), store)
        self.assertEqual(ok["validation_status"], "hardware tested")
        self.assertEqual(ok["kind"], "hardware")
        self.assertTrue(ok["data_files"])
        for rec in (av.record_template("V10"), filled("V11", [40.0] * 10), filled("V10", [0.9] * 10)):
            r = av.record_to_store(rec, store)
            self.assertEqual(r["validation_status"], "awaiting physical validation", rec["step"])
            self.assertNotEqual(r["outputs"]["result"], "PASS")

    def test_cli(self):
        tmp = tempfile.mkdtemp()
        self.assertEqual(av.main(["--write-templates", tmp]), 0)
        self.assertEqual(av.main(["--check", tmp]), 0)
        with open(os.path.join(tmp, "templates", "V10.csv"), "a") as f:
            f.write("x\n")
        self.assertEqual(av.main(["--check", tmp]), 1)


if __name__ == "__main__":
    unittest.main()
