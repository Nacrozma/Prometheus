"""Screenshots of the Engineering Lab and Engineering projects in the real Prometheus Desktop window (visual QA).

Runs the application against throwaway folders. Every number shown is a real model output from eng/ with the
model's example input; nothing is a measurement. The demonstration project's requirements are assessed from those
recorded runs by eng/projects.py.

    xvfb-run -s "-screen 0 1600x1000x24" python tools/eng_screens.py docs/screenshots/engineering
"""

from __future__ import annotations

import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "docs", "screenshots", "engineering"))
tmp = tempfile.mkdtemp(prefix="prometheus-eng-shots-")
os.environ["HOME"] = tmp
os.environ["PROMETHEUS_HOME"] = os.path.join(tmp, ".prometheus")
os.environ["PROMETHEUS_WORKSPACE"] = os.path.join(tmp, "Documents", "Prometheus Workspace")
for k in ("OPENROUTER_API_KEY", "GROQ_API_KEY", "CEREBRAS_API_KEY", "MISTRAL_API_KEY", "ANTHROPIC_API_KEY"):
    os.environ.pop(k, None)
os.makedirs(os.environ["PROMETHEUS_WORKSPACE"], exist_ok=True)
sys.path.insert(0, ROOT)
os.chdir(tmp)

from PyQt6.QtCore import QTimer  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402

import app.application as A  # noqa: E402

os.makedirs(OUT, exist_ok=True)


def shoot(win, name):
    QApplication.processEvents()
    win.grab().save(os.path.join(OUT, f"{name}.png"))
    print("shot", name)


def run(win):
    if getattr(win, "launch", None) is not None:
        try:
            win.launch.finish()
        except RuntimeError:
            pass
    dlg = getattr(win, "onboarding", None)
    if dlg is not None and dlg.isVisible():
        dlg.accept()
    win.go("Engineering")
    page = win.pages["Engineering"]
    page.mode.button(1).setChecked(True)
    page._mode(1)
    lab = page.lab
    steps = []
    recorded = {}

    def select(model):
        for i in range(lab.models.count()):
            if lab.models.item(i).data(0x0100) == model:
                lab.models.setCurrentRow(i)
                return

    def run_model(model, plot=None, record=False, title=""):
        def go():
            select(model)
            if record:
                lab.exp_title.setText(title)
                res = lab.core.engineering_lab("run", model=model, params=lab.registry.EXAMPLES[model], record=True, title=title)
                full = lab.registry.run(model, **lab.registry.EXAMPLES[model])
                full["experiment_id"] = res["experiment_id"]
                recorded[model] = res["experiment_id"]
            else:
                full = lab.registry.run(model, **lab.registry.EXAMPLES[model])
            lab._done(full)
            if plot is not None:
                idx = lab.plot_pick.findData(plot)
                if idx >= 0:
                    lab.plot_pick.setCurrentIndex(idx)
        return go

    steps.append(("01-lab-trajectory", run_model("trajectory", "profile", record=True, title="Sounding rocket baseline")))
    steps.append(("02-lab-frame", run_model("frame")))
    steps.append(("03-lab-design-pareto", run_model("cantilever_optimisation", "mass_vs_sf", record=True, title="Cantilever trade study")))
    steps.append(("04-lab-control", run_model("control", "response")))
    steps.append(("05-lab-arm-torque", run_model("arm_trajectory", "torque_shoulder", record=True, title="Fast shoulder move")))
    steps.append(("06-lab-shock-sweep", run_model("mach_sweep", "p_ratio")))

    def reference():                      # picking a model shows its registry metadata until the first run
        select("nozzle")
    steps.append(("08-lab-model-reference", reference))

    def with_units():                     # explicit units are converted at the registry boundary and shown with the result
        import json
        select("standard_atmosphere_1976")
        params = {"altitude_m": {"value": 36089, "unit": "ft"}, "altitude_type": "geopotential"}
        lab.params.setPlainText(json.dumps(params, indent=2))
        lab._done(lab.registry.run("standard_atmosphere_1976", **params))
    steps.append(("09-lab-units", with_units))

    projects = page.projects

    def projects_empty():
        page.mode.button(2).setChecked(True)
        page._mode(2)
    steps.append(("10-projects-empty", projects_empty))

    def projects_requirements():
        st, exps = projects.store, projects.exps
        p = st.create("Sounding rocket, 20 km apogee", brief="A single-stage, solid-motor sounding rocket that carries a 2 kg "
                      "payload above 20 km and is recovered intact.", objectives=["Apogee above 20 km", "Survivable loads", "Recovery"])
        pid = p["id"]
        st.add(pid, "constraint", {"text": "Lift-off mass at most 50 kg (range limit)", "kind": "hard"})
        st.add(pid, "assumption", {"text": "Launch from sea level, standard atmosphere, no wind", "source": "range brief"})
        st.add(pid, "revision", {"name": "Baseline", "description": "220 s motor, 4 degree kick", "parameters": lab.registry.EXAMPLES["trajectory"]})
        st.add(pid, "requirement", {"text": "Reach an apogee of at least 20 km", "priority": "must", "rationale": "Science payload altitude",
                                    "acceptance": {"output": "apogee_m", "comparator": ">=", "target": 20, "unit": "km", "model": "trajectory"}})
        st.add(pid, "requirement", {"text": "Peak dynamic pressure at most 250 kPa", "priority": "must", "rationale": "Fin flutter margin",
                                    "acceptance": {"output": "max_q_Pa", "comparator": "<=", "target": 250, "unit": "kPa", "model": "trajectory"}})
        st.add(pid, "requirement", {"text": "Peak acceleration at most 100 m/s²", "priority": "should",
                                    "acceptance": {"output": "max_accel_m_s2", "comparator": "<=", "target": 100, "unit": "m/s^2"}})
        st.add(pid, "requirement", {"text": "Payload recovered intact", "priority": "must",
                                    "acceptance_text": "Parachute deploys; no structural damage on inspection after landing"})
        st.link_experiment(pid, exps, recorded["trajectory"], revision="V1", requirements=["R1", "R2", "R3"], note="baseline run")
        st.add(pid, "decision", {"title": "Motor", "decision": "Keep the 220 s, 4 kN motor for the baseline", "status": "accepted",
                                 "rationale": "R1 is met with 15 % margin; R2 is not, so the fin design is reviewed before the motor changes.",
                                 "alternatives": ["Higher-thrust motor (worse max-q)", "Longer burn at lower thrust"], "requirements": ["R1", "R2"],
                                 "experiments": [recorded["trajectory"]]})
        st.add(pid, "risk", {"text": "Fin flutter above max-q limit", "likelihood": "medium", "impact": "high",
                             "mitigation": "Thicker fin root or lower thrust; re-run trajectory"})
        projects.refresh()
        projects._select(pid)
        projects.lists["requirement"].setCurrentRow(1)
    steps.append(("11-projects-requirements", projects_requirements))

    def projects_decision():
        projects.tabs.setCurrentIndex(1)
        projects.lists["decision"].setCurrentRow(0)
    steps.append(("12-projects-decision", projects_decision))

    def lab_picker():
        page.mode.button(1).setChecked(True)
        page._mode(1)
        lab.project_pick.setCurrentIndex(1)
        select("trajectory")
    steps.append(("13-lab-project-picker", lab_picker))

    def unit_error():                    # P3: a unit of the wrong quantity is refused in plain words
        import json
        page.mode.button(1).setChecked(True)
        page._mode(1)
        lab.project_pick.setCurrentIndex(0)
        select("bolted_joint")
        params = dict(lab.registry.EXAMPLES["bolted_joint"], load_per_bolt={"value": 5, "unit": "kn"})
        lab.params.setPlainText(json.dumps(params, indent=2))
        lab._done(lab.registry.run("bolted_joint", **params))

    def unit_converted():                # P3: the value as given and as the model used it
        import json
        page.mode.button(1).setChecked(True)
        page._mode(1)
        lab.project_pick.setCurrentIndex(0)
        select("bolted_joint")
        params = dict(lab.registry.EXAMPLES["bolted_joint"], load_per_bolt={"value": 5, "unit": "kN"}, d={"value": 12, "unit": "mm"})
        lab.params.setPlainText(json.dumps(params, indent=2))
        lab._done(lab.registry.run("bolted_joint", **params))

    def studio_legacy():                 # P3: engineering_calc convert_units on the one unit registry, legacy spelling shown
        from app.ui.pages.engineering import result_html
        page.mode.button(0).setChecked(True)
        page._mode(0)
        page._build("convert_units")
        for k, v in {"value": "12", "from_unit": "kn", "to_unit": "n"}.items():
            page.fields[k].setText(v)
        page.calculate()
        assert result_html   # the page renders through this function
    steps.append(("17-studio-legacy-unit", studio_legacy))

    def projects_compare():              # P3: two revisions compared from their stored runs
        st, exps = projects.store, projects.exps
        pid = projects.projects_for_picker()[0]["id"]
        longer = dict(lab.registry.EXAMPLES["trajectory"], propellant_kg=28, thrust_vac_N=3600)
        st.add(pid, "revision", {"name": "Longer burn", "description": "28 kg propellant at 3.6 kN", "parameters": longer, "parent": "V1"})
        res = lab.core.engineering_lab("run", model="trajectory", params=longer, record=True, title="Longer burn", project_id=pid, revision="V2")
        st.link_experiment(pid, exps, res["experiment_id"], revision="V2", requirements=["R1", "R2", "R3"])
        page.mode.button(2).setChecked(True)
        page._mode(2)
        projects.refresh()
        projects._select(pid)
        projects.tabs.setCurrentIndex(2)
        projects.lists["revision"].setCurrentRow(1)
        projects.compare_revisions()
    steps.append(("18-projects-compare", projects_compare))

    def lab_sweep():                      # P4: a sweep of a real model with a Pareto front between two outputs
        import json
        page.mode.button(1).setChecked(True)
        page._mode(1)
        lab.project_pick.setCurrentIndex(0)
        select("parameter_sweep")
        params = {"model": "trajectory", "parameter": "propellant_kg", "values": [15, 20, 25, 30, 35],
                  "base": lab.registry.EXAMPLES["trajectory"], "outputs": ["apogee_m", "max_q_Pa", "max_accel_m_s2"],
                  "pareto": {"apogee_m": "max", "max_q_Pa": "min"}}
        lab.params.setPlainText(json.dumps(params, indent=2))
        lab._done(lab.registry.run("parameter_sweep", **params))
        idx = lab.plot_pick.findData("apogee_m")
        if idx >= 0:
            lab.plot_pick.setCurrentIndex(idx)
    steps.append(("20-lab-sweep-pareto", lab_sweep))

    def lab_uncertainty():                # P4: uncertainty through a registered model, two methods side by side
        import json
        select("model_uncertainty")
        params = lab.registry.EXAMPLES["model_uncertainty"]
        lab.params.setPlainText(json.dumps(params, indent=2))
        lab._done(lab.registry.run("model_uncertainty", **params))
    steps.append(("21-lab-uncertainty", lab_uncertainty))

    def projects_suggest():               # P4: catalogue models for a requirement (nothing is run)
        page.mode.button(2).setChecked(True)
        page._mode(2)
        projects.tabs.setCurrentIndex(0)
        projects.lists["requirement"].setCurrentRow(1)
        projects.suggest_models()
    steps.append(("22-projects-suggest", projects_suggest))

    def lab_guided():                     # P4: the guided calculation the suggestion opens
        from PyQt6.QtCore import QUrl
        projects._link(QUrl("lab:trajectory"))
    steps.append(("23-lab-guided", lab_guided))

    def projects_proposal():              # P4: an assistant proposal through the audited tool, waiting for the person
        pid = projects.projects_for_picker()[0]["id"]
        lab.core.engineering_lab("propose", project_id=pid, kind="requirement",
                                 data={"text": "Peak acceleration at most 120 m/s² during the burn", "priority": "should",
                                       "acceptance": {"output": "max_accel_m_s2", "comparator": "<=", "target": 120, "unit": "m/s^2"}},
                                 rationale="The payload's datasheet lists 12 g; R3 asks for 100 m/s², which may be stricter than needed.")
        page.mode.button(2).setChecked(True)
        page._mode(2)
        projects.refresh()
        projects._select(pid)
        projects.tabs.setCurrentIndex(projects.proposals_tab)
        projects.lists["proposal"].setCurrentRow(0)
    steps.append(("24-projects-proposal", projects_proposal))

    def projects_saved_comparison():      # P4: a saved comparison, verified against the stored runs, cited by a decision
        pid = projects.projects_for_picker()[0]["id"]
        projects.tabs.setCurrentIndex(2)
        projects.lists["revision"].setCurrentRow(1)
        projects.compare_revisions()
        projects.save_comparison()
        projects.store.add(pid, "decision", {"title": "Burn profile", "decision": "Study the longer burn further before choosing",
                                             "rationale": "Apogee +31 % but max-q rises; R2 is still not met (see Q1).",
                                             "status": "proposed", "comparisons": ["Q1"]})
        projects.open(pid)
        projects.tabs.setCurrentIndex(2)
        projects.lists["comparison"].setCurrentRow(0)
    steps.append(("25-projects-saved-comparison", projects_saved_comparison))

    def at_1280():
        page.mode.button(1).setChecked(True)
        page._mode(1)
        select("trajectory")
        win.resize(1280, 800)
    steps.append(("07-lab-1280x800", at_1280))

    def projects_1280():
        page.mode.button(2).setChecked(True)
        page._mode(2)
        projects.tabs.setCurrentIndex(0)
        projects.lists["requirement"].setCurrentRow(0)
    steps.append(("14-projects-1280x800", projects_1280))

    def compare_1280():
        projects.tabs.setCurrentIndex(2)
        projects.lists["revision"].setCurrentRow(1)
        projects.compare_revisions()
    steps.append(("19-projects-compare-1280x800", compare_1280))

    def proposal_1280():
        projects.tabs.setCurrentIndex(projects.proposals_tab)
        projects.lists["proposal"].setCurrentRow(0)
    steps.append(("26-projects-proposal-1280x800", proposal_1280))

    def sweep_1280():
        lab_sweep()
    steps.append(("27-lab-sweep-1280x800", sweep_1280))
    steps.append(("16-lab-unit-converted", unit_converted))   # last: the error toast of 15 would cover later shots
    steps.append(("15-lab-unit-error", unit_error))

    def step(i=0):
        if i >= len(steps):
            win.quit()
            return
        name, fn = steps[i]
        fn()
        QTimer.singleShot(700, lambda: (shoot(win, name), step(i + 1)))

    step()


_orig = QApplication.exec


def patched(self):
    win = next(w for w in QApplication.topLevelWidgets() if w.__class__.__name__ == "MainWindow")
    win.resize(1440, 900)
    win.settings.set("launch_animation", False)
    QTimer.singleShot(2500, lambda: run(win))
    return _orig()


QApplication.exec = patched
sys.exit(A.main(["prometheus"]))
