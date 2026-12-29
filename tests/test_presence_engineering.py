"""Presence Phase L: engineering events become notices; project status from the record only."""

import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from app.services.presence import engineering_events as E  # noqa: E402
from app.services.presence import proactive as P  # noqa: E402


def shell(cmd, rc, out=""):
    return E.classify("execute_shell", {"command": cmd}, {"status": "success" if rc == 0 else "nonzero_exit", "returncode": rc, "stdout": out, "stderr": ""})


def test_test_runs_pass_quietly_and_fail_loudly():
    ok = shell("python -m pytest tests -q", 0, "....\n===== 12 passed in 3.1s =====\n")
    assert ok.title == "Tests passed" and ok.priority == "low" and "12 passed" in ok.body
    bad = shell("cd app && npm test", 1, "Tests:       2 failed, 30 passed, 32 total\n")
    assert bad.title == "Tests failed" and bad.priority == "normal" and bad.tone == "err" and "2 failed" in bad.body
    rust = shell("cargo test", 101, "test result: FAILED. 3 passed; 1 failed; 0 ignored")
    assert rust.title == "Tests failed" and "1 failed" in rust.body
    assert shell("pytest", 2, "").body.startswith("exit code 2")


def test_builds_and_other_commands():
    assert shell("cargo build --release", 0).title == "Build finished"
    b = shell("npm run build", 1)
    assert b.title == "Build failed" and b.tone == "err" and "exit code 1" in b.body
    assert shell("ls -la", 0) is None and shell("echo pytest-like", 0) is None
    assert shell("git status", 0) is None and shell("grep -r make src", 0) is None
    assert shell("cd app && npm test", 0).title == "Tests passed" and shell("CI=1 pytest -x", 1).title == "Tests failed"


def test_nothing_from_errors_refusals_or_odd_input():
    assert E.classify("execute_shell", {"command": "pytest"}, {"status": "error", "message": "timed out"}) is None
    assert E.classify("execute_shell", {"command": "pytest"}, {"status": "denied"}) is None
    assert E.classify("execute_shell", "nope", {}) is None and E.classify("write_file", {}, {"status": "success"}) is None


def test_mission_named_in_event():
    ev = E.classify("execute_shell", {"command": "pytest -q"}, {"status": "nonzero_exit", "returncode": 1, "stdout": "", "stderr": ""},
                    mission={"discipline": "debugger", "project": "arm"})
    assert "Forge debugger mission" in ev.body


def test_lab_events():
    run = E.classify("engineering_lab", {"action": "run", "model": "truss2d", "record": True},
                     {"status": "success", "experiment_id": "EXP-1", "validation_status": "analytically verified", "project_id": "PRJ-1", "revision": "V2"})
    assert run.title == "Experiment recorded" and run.priority == "low" and "EXP-1" in run.body and "PRJ-1 V2" in run.body
    assert E.classify("engineering_lab", {"action": "run"}, {"status": "success", "results": {}}) is None   # not recorded: no event
    st = E.classify("engineering_lab", {"action": "project_status"},
                    {"status": "success", "project_id": "PRJ-1", "title": "Arm", "current_revision": "V2", "all_met": True,
                     "requirements": 3, "met_by_hardware_test": 0})
    assert st.title == "Project milestone" and "model results" in st.body and st.key == "milestone:PRJ-1:V2:all_met"
    assert E.classify("engineering_lab", {"action": "project_status"}, {"status": "success", "project_id": "PRJ-1", "all_met": False}) is None
    rows = [{"verdict": "met", "strongest_validation": "hardware tested"}, {"verdict": "waived"}]
    ass = E.classify("engineering_lab", {"action": "project_assess"}, {"status": "success", "project_id": "PRJ-1", "current_revision": "V3", "requirements": rows})
    assert ass and "all 1 requirements met" in ass.body and "model results" not in ass.body
    rows.append({"verdict": "no evidence"})
    assert E.classify("engineering_lab", {"action": "project_assess"}, {"status": "success", "project_id": "PRJ-1", "requirements": rows}) is None


class Settings(dict):
    def get(self, k, d=None):
        return super().get(k, d)

    def set(self, k, v):
        self[k] = v


def test_categories_turned_off_go_to_history_only():
    st = Settings({"show_notifications": True, "presence_notice_off": ["engineering"]})
    pr = P.Proactive(st)
    d = pr.offer(P.Notice("Tests failed", priority="normal", category="engineering"), away=True)
    assert d.history and not (d.tray or d.caption or d.toast)
    d = pr.offer(P.Notice("Reminder", priority="urgent"), away=True)
    assert d.tray                                                     # reminders have no category: always delivered
    assert pr.offer(P.Notice("Reply", category="replies"), away=True).tray


# ----------------------------------------------------------------------------- project status from real records
@pytest.fixture()
def lab(tmp_path, monkeypatch):
    import prometheus as p

    monkeypatch.setattr(p, "ENG_DIR", str(tmp_path / "eng"))
    return p


def test_project_status_from_the_record(lab):
    from eng import projects as eng_prj

    out = lab.tool_engineering_lab("project_status")
    assert out["status"] == "success" and "no engineering projects" in out["spoken"]
    store = eng_prj.ProjectStore(os.path.join(lab.ENG_DIR, "projects"))
    prj = store.create("Bracket", "a test bracket")
    pid = prj["id"]
    store.add(pid, "revision", {"name": "first cut", "description": "baseline"})
    store.update(pid, current_revision="V1")
    store.add(pid, "requirement", {"text": "Peak stress below 200 MPa",
                                   "acceptance": {"output": "max_stress", "comparator": "<=", "target": 200, "unit": "MPa"}})
    store.add(pid, "risk", {"text": "Bolt loosening", "status": "open"})
    out = lab.tool_engineering_lab("project_status", project_id=pid)
    assert out["status"] == "success" and out["title"] == "Bracket" and out["current_revision"] == "V1"
    assert out["requirements"] == 1 and out["met"] == 0 and out["open_risks"] == 1 and not out["all_met"]
    assert "Bracket, revision V1: 0 of 1 requirements met." in out["spoken"] and "1 open risk" in out["spoken"]
    assert out["latest_experiment"] is None and "nothing was run" in out["note"]
    again = lab.tool_engineering_lab("project_status")                  # no id: the most recently changed project
    assert again["project_id"] == pid


def test_status_summary_says_model_results_are_not_tests():
    from eng import projects as eng_prj

    prj = {"id": "PRJ-9", "title": "Arm", "current_revision": "V2", "risks": [], "proposals": [{"status": "pending"}],
           "experiments": [{"id": "EXP-2", "revision": "V2"}], "revisions": [{"id": "V1"}, {"id": "V2"}]}
    ass = [{"id": "R1", "text": "Tip error under 2 mm", "verdict": "met", "strongest_validation": "simulation tested"},
           {"id": "R2", "text": "Payload 500 g", "verdict": "not met"}]
    exps = [{"id": "EXP-3", "title": "unlinked"}, {"id": "EXP-2", "title": "Reach study", "model": "arm_dynamics",
                                                    "validation_status": "simulation tested"}]
    s = eng_prj.status_summary(prj, ass, exps)
    assert s["met"] == 1 and s["requirements"] == 2 and s["latest_experiment"]["id"] == "EXP-2" and s["pending_proposals"] == 1
    assert "1 of 2 requirements met" in s["spoken"] and "R2 Payload 500 g" in s["spoken"]
    assert "Reach study on V2 (simulation tested)" in s["spoken"] and "not physical tests" in s["spoken"]
    assert "1 proposal waiting for you" in s["spoken"] and s["revisions"] == ["V1", "V2"]
