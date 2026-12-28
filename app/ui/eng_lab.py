"""Engineering Lab: the eng/ models with their inputs, results, plots, experiment records and reports.

Who: someone checking a design or studying a model. First thing they see: the model library and a ready, valid
input (the model's example), so pressing Run immediately shows a real result and its plots. Primary action: Run;
"Run & record" keeps a re-runnable experiment (written through the audited engineering_lab tool). Secondary:
experiments list, re-run (reproducibility check), report (Markdown, HTML, PDF). Every result says what it is: a
model output with its assumptions, never a measurement.

Everything shown about a model (version, validation class, parameters with units and valid ranges, outputs,
assumptions, limitations) comes from the registry metadata (eng/metadata.py); picking a model shows that reference
until the first run.
"""

from __future__ import annotations

import html
import json
import os
from typing import Optional

from PyQt6.QtCore import QByteArray, Qt, QUrl
from PyQt6.QtGui import QDesktopServices, QFont
from PyQt6.QtWidgets import (QComboBox, QFrame, QHBoxLayout, QLineEdit, QListWidget, QListWidgetItem, QPlainTextEdit, QPushButton,
                             QSplitter, QTextBrowser, QVBoxLayout, QWidget)

from . import icons
from . import theme as T
from .feedback import notify
from .widgets import label, run_bg

CATEGORY_NAMES = {"structures": "Structures", "machine": "Machine design", "design": "Design optimisation", "aerospace": "Aerospace",
                  "control": "Control", "arm": "Robot arm", "method": "Uncertainty"}


def _fmt(v) -> str:
    if isinstance(v, float):
        return f"{v:,.6g}"
    if isinstance(v, (dict, list)):
        return json.dumps(v, ensure_ascii=False, default=str)[:300]
    return str(v)


def _range_text(p: dict) -> str:
    if p.get("choices"):
        return " | ".join(map(str, p["choices"]))
    if p.get("range"):
        lo, hi = p["range"]
        if lo is None:
            return "" if hi is None else f"≤ {_fmt(hi)}"
        return f"≥ {_fmt(lo)}" if hi is None else f"{_fmt(lo)} … {_fmt(hi)}"
    return ""


def spec_html(d: dict) -> str:
    """The model reference shown before a run: what it computes, in which units, where it is valid, how it was checked."""
    e = html.escape
    dep = (f"<p style='color:{T.WARN};'>Deprecated" + (f": use {e(d['replaced_by'])}" if d.get("replaced_by") else "") + "</p>") if d.get("deprecated") else ""
    rows = []
    for p in d["params"]:
        unit = p.get("unit") or (" / ".join(f"{v} ({k})" for k, v in p["unit_by"][1].items()) if p.get("unit_by") else "")
        unit = "" if unit in ("-", "1") else unit
        opt = "" if p["required"] else f"<span style='color:{T.TEXT_FAINT};'> optional</span>"
        rows.append(f"<tr><td style='padding:2px 10px 2px 0; white-space:nowrap;'><b>{e(p['name'])}</b>{opt}</td>"
                    f"<td style='color:{T.HIGHLIGHT}; padding-right:10px; white-space:nowrap;'>{e(unit)}</td>"
                    f"<td style='color:{T.TEXT_SECONDARY}; padding-right:10px; white-space:nowrap;'>{e(_range_text(p))}</td>"
                    f"<td style='color:{T.TEXT_SECONDARY};'>{e(p['description'])}</td></tr>")
    outs = ", ".join(f"{e(o['name'])}" + (f" [{e(o['unit'])}]" if o.get("unit") and o["unit"] not in ("-", "1") else "") for o in d["outputs"])
    return (f"<p style='color:{T.TEXT_FAINT}; margin:0;'>Model reference · press Run to compute with the inputs on the left</p>{dep}"
            f"<p style='color:{T.TEXT_SECONDARY}; margin-top:8px;'>Parameters (unit · valid range · meaning)</p><table>{''.join(rows)}</table>"
            f"<p style='color:{T.TEXT_SECONDARY}; margin-top:8px;'>Outputs</p><p>{outs}</p>"
            f"<p style='color:{T.TEXT_SECONDARY}; margin-top:8px;'>Assumptions</p><ul>" + "".join(f"<li>{e(a)}</li>" for a in d["assumptions"]) + "</ul>"
            f"<p style='color:{T.TEXT_SECONDARY};'>Limitations</p><ul>" + "".join(f"<li>{e(a)}</li>" for a in d["limitations"]) + "</ul>"
            f"<p style='color:{T.TEXT_FAINT};'>Validation: {e(d['validation'])}" + (f" ({e(d['validation_note'])})" if d.get("validation_note") else "")
            + f" · evidence {e(', '.join(d['evidence']))}</p>")


# What a unit error means, in the words a user needs (codes from eng/units.py; docs/validation/UNITS.md).
UNIT_ERRORS = {
    "incompatible_unit": ("The unit does not fit this parameter.",
                          "Each parameter has one physical quantity; its expected unit is listed in the model reference. "
                          "Use a unit of the same quantity, e.g. kN or lbf for a force."),
    "incompatible_quantity": ("Energy and torque are different quantities.",
                              "They share a dimension, so write torque as a force and a length (N m, lbf in) and energy as J, kWh or BTU."),
    "case_mismatch": ("Units are case-sensitive.", "Write the symbol exactly as suggested; Prometheus never guesses the case."),
    "ambiguous_unit": ("That unit could mean more than one thing.", "Write the exact symbol: kN is the kilonewton, kn the knot."),
    "unsupported_unit": ("Unknown unit.", "The supported symbols are listed in docs/validation/UNITS.md."),
    "non_finite_input": ("A value is not a finite number.", "Infinity and NaN cannot be used as inputs."),
    "not_a_number": ("A value is not a number.", ""),
    "overflow": ("The converted value is too large to represent.", ""),
    "out_of_range": ("The value is outside what the unit allows.", "Temperatures cannot be below absolute zero."),
}


def _conversion_text(name: str, out: dict, given_unit: str, unit: str) -> str:
    """'load_per_bolt 5 kN = 5000 N': the value as given and as the model used it."""
    given = (out.get("inputs") or {}).get(name)
    used = (out.get("inputs_si") or {}).get(name)
    gv = given.get("value") if isinstance(given, dict) else None
    if isinstance(gv, (int, float)) and isinstance(used, (int, float)):
        return f"{name} {_fmt(gv)} {given_unit} = {_fmt(used)} {unit}"
    return f"{name} from {given_unit} to {unit}"


STUDIES = ("parameter_sweep", "sensitivity", "model_uncertainty")


def _u(unit, name: str = "") -> str:
    """' unit' for display, or '' when dimensionless or when the name already ends in it (apogee_m, max_accel_m_s2)."""
    if unit in (None, "", "-", "1"):
        return ""
    if name and name.endswith("_" + str(unit).replace("/", "_").replace("^", "").replace(" ", "_")):
        return ""
    return f" {unit}"


def study_html(out: dict) -> str:
    """A study's result as tables: every number is a run of the studied model (named, with its version and validation)."""
    e = html.escape
    r = out.get("results") or {}
    cell = "padding:2px 12px 2px 0;"
    head = (f"<p style='margin:4px 0 6px 0;'>Each number below is a run of <b>{e(str(r.get('model')))}</b> "
            f"v{e(str(r.get('model_version')))} · {e(str(r.get('model_validation')))}</p>")
    if out.get("model") == "parameter_sweep":
        outs = list((r.get("outputs") or {}).items())
        front = set(r.get("pareto_front") or [])
        th = "".join(f"<th style='{cell} text-align:left; color:{T.TEXT_SECONDARY};'>{e(o)}{e(_u(u, o))}</th>" for o, u in outs)
        rows = ""
        for row in (r.get("table") or [])[:60]:
            star = f" <span style='color:{T.HIGHLIGHT};'>◆</span>" if row["value"] in front else ""
            rows += (f"<tr><td style='{cell} font-weight:600;'>{e(_fmt(row['value']))}{star}</td>"
                     + "".join(f"<td style='{cell}'>{e(_fmt(row['outputs'].get(o)))}</td>" for o, _u2 in outs) + "</tr>")
        body = (f"<table><tr><th style='{cell} text-align:left; color:{T.TEXT_SECONDARY};'>{e(str(r.get('parameter')))}"
                f"{e(_u(r.get('parameter_unit'), str(r.get('parameter'))))}</th>{th}</tr>{rows}</table>")
        if front:
            obj = ", ".join(f"{o} {s}" for o, s in r.get("pareto_objectives") or [])
            body += f"<p style='color:{T.TEXT_SECONDARY};'>◆ Pareto front ({e(obj)}): {len(front)} of {r.get('evaluated')} points</p>"
        for f in r.get("failed") or []:
            body += f"<p style='color:{T.WARN};'>⚠ {e(_fmt(f['value']))}: {e(str(f['message']))}</p>"
        return head + body
    if out.get("model") == "sensitivity":
        rows = "".join(
            f"<tr><td style='{cell}'>{e(x['parameter'])}{e(_u(x.get('parameter_unit')))}</td><td style='{cell}'>{e(x['output'])}</td>"
            f"<td style='{cell} font-weight:600;'>{e(_fmt(x['normalised']) if x['normalised'] is not None else '—')}</td>"
            f"<td style='{cell} color:{T.TEXT_SECONDARY};'>{e(_fmt(x['derivative']))}</td></tr>" for x in (r.get("sensitivities") or [])[:40])
        return head + (f"<p style='color:{T.TEXT_SECONDARY};'>Normalised sensitivity: % change of the output for 1 % change of the "
                       f"input, around the base point (ranked).</p><table><tr>"
                       + "".join(f"<th style='{cell} text-align:left; color:{T.TEXT_SECONDARY};'>{h}</th>" for h in
                                 ("Input", "Output", "Normalised", "dOutput/dInput")) + f"</tr>{rows}</table>")
    lin, mc, unit = r.get("linear") or {}, r.get("monte_carlo") or {}, _u(r.get("output_unit"))
    contrib = sorted((lin.get("contribution_pct") or {}).items(), key=lambda kv: -kv[1])
    rows = "".join(f"<tr><td style='{cell}'>{e(k)}</td><td style='{cell}'>{e(_fmt((r.get('inputs') or {}).get(k, {}).get('value')))}"
                   f" ± {e(_fmt((r.get('inputs') or {}).get(k, {}).get('standard_uncertainty')))}{e(_u((r.get('inputs') or {}).get(k, {}).get('unit')))}</td>"
                   f"<td style='{cell} font-weight:600;'>{v:.1f} %</td></tr>" for k, v in contrib)
    agree = r.get("agreement")
    return head + (
        f"<table><tr><td style='{cell} color:{T.TEXT_SECONDARY};'>{e(str(r.get('output')))}</td><td style='{cell} font-weight:600;'>"
        f"{e(_fmt(lin.get('y')))}{e(unit)}</td></tr>"
        f"<tr><td style='{cell} color:{T.TEXT_SECONDARY};'>standard uncertainty (GUM, first order)</td><td style='{cell} font-weight:600;'>"
        f"{e(_fmt(lin.get('u_y')))}{e(unit)}</td></tr>"
        f"<tr><td style='{cell} color:{T.TEXT_SECONDARY};'>standard deviation (Monte Carlo, {e(str(mc.get('n')))} runs)</td>"
        f"<td style='{cell} font-weight:600;'>{e(_fmt(mc.get('std')))}{e(unit)}</td></tr>"
        f"<tr><td style='{cell} color:{T.TEXT_SECONDARY};'>95 % interval (Monte Carlo)</td><td style='{cell}'>"
        f"{e(_fmt(mc.get('p2_5')))} … {e(_fmt(mc.get('p97_5')))}{e(unit)}</td></tr></table>"
        + (f"<p style='color:{T.OK if agree < 0.1 else T.WARN};'>The two methods agree within {agree * 100:.1f} %"
           + ("." if agree < 0.1 else ": the model is not linear over this spread; trust the Monte Carlo.") + "</p>"
           if isinstance(agree, (int, float)) else "")
        + f"<p style='color:{T.TEXT_SECONDARY}; margin-top:8px;'>Contribution to the variance</p><table>{rows}</table>")


def result_html(out: dict) -> str:
    from eng.report import _flat

    e = html.escape
    if out.get("status") != "success":
        code = str(out.get("code") or "")
        title, hint = UNIT_ERRORS.get(code, ("Could not run.", ""))
        msg = str(out.get("message", out)).split(". Usage: ")[0]   # the usage line repeats the model reference shown above
        return (f"<p style='color:{T.ERR}; font-size:11pt;'><b>{e(title)}</b></p><p>{e(msg)}</p>"
                + (f"<p style='color:{T.TEXT_SECONDARY};'>{e(hint)}</p>" if hint else ""))
    res = {k: v for k, v in (out.get("results") or {}).items() if k not in ("inputs", "material_properties")} if isinstance(out.get("results"), dict) else out.get("results", {})
    rows = "".join(f"<tr><td style='color:{T.TEXT_SECONDARY}; padding:3px 14px 3px 0;'>{e(str(k).replace('_', ' '))}</td>"
                   f"<td style='font-weight:600;'>{e(_fmt(v))}</td></tr>" for k, v in _flat(res)[:80])
    ver = f"{out.get('model', 'model')} v{out.get('model_version', '?')}" if out.get("model") else f"eng model {out.get('model_version', '?')}"
    units_used = (out.get("units") or {}).get("inputs") or {}
    given = (out.get("units") or {}).get("given") or {}
    parts = [f"<p style='color:{T.TEXT_FAINT}; margin:0;'>Model output (software) · {e(str(ver))}"
             + (f" · {e(str(out['validation']))}" if out.get("validation") else "") + " · not a measurement</p>"]
    conv = [_conversion_text(k, out, given[k], u) for k, u in units_used.items() if k in given]
    if conv:   # provenance: what was converted at the registry boundary (the full unit record is kept with the result)
        parts.append(f"<p style='color:{T.TEXT_FAINT}; margin:2px 0 4px 0;'>Converted (eng.units): {e('; '.join(conv))}</p>")
    parts.append(study_html(out) if out.get("model") in STUDIES else f"<table>{rows}</table>")
    if out.get("formula"):
        parts.append(f"<p style='color:{T.TEXT_SECONDARY}; margin-top:10px;'>Equations</p><pre style='color:{T.HIGHLIGHT}; white-space:pre-wrap;'>{e(str(out['formula']))}</pre>")
    if out.get("assumptions"):
        parts.append(f"<p style='color:{T.TEXT_SECONDARY}; margin-top:8px;'>Assumptions and limits</p><ul>" + "".join(f"<li>{e(str(a))}</li>" for a in out["assumptions"]) + "</ul>")
    for w in out.get("warnings", []) or []:
        parts.append(f"<p style='color:{T.WARN};'>⚠ {e(str(w))}</p>")
    for d in out.get("diagnostics", []) or []:   # info notes; warnings are listed above, unit reading is shown with the inputs
        if d.get("severity") == "info" and d.get("code") != "legacy_si_assumed":
            parts.append(f"<p style='color:{T.TEXT_FAINT};'>ⓘ {e(str(d.get('message', '')))}</p>")
    return "".join(parts)


def guide_html(g: dict) -> str:
    """The steps of a guided calculation (eng.advisor.guide): text from the catalogue, no numbers invented."""
    e = html.escape
    parts = [f"<p style='color:{T.HIGHLIGHT}; font-weight:600; margin:0 0 4px 0;'>Guided calculation · {e(g['title'])}</p>"]
    if g.get("target"):
        t = g["target"]
        parts.append(f"<p style='margin:0 0 6px 0;'>Aim: <b>{e(str(t['output']))} {e(t['comparator'])} {t['target']:g}"
                     f"{e(_u(t['unit']))}</b>" + ("" if t["produced_by_model"] else
                     f" <span style='color:{T.WARN};'>(this model has no output of that name)</span>") + "</p>")
    parts.append("<ol style='margin-top:0;'>" + "".join(f"<li><b>{e(s['title'])}</b> — {e(s['text'])}</li>" for s in g["steps"]) + "</ol>")
    return parts[0] + "".join(parts[1:]) + f"<hr style='border:0; border-top:1px solid {T.BORDER};'>"


class EngineeringLab(QWidget):
    def __init__(self, core, parent=None):
        super().__init__(parent)
        from eng import registry

        self.core = core
        self.registry = registry
        self.current: Optional[str] = None
        self.last: Optional[dict] = None
        self.selected_exp: Optional[str] = None
        self.projects_source = None   # the Engineering projects view, set by the page (lists projects for the picker)
        split = QSplitter(self)
        split.setHandleWidth(1)
        split.setChildrenCollapsible(False)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(split)

        rail = QFrame()
        rail.setObjectName("rail")
        rail.setMinimumWidth(230)
        rail.setMaximumWidth(300)
        rl = QVBoxLayout(rail)
        rl.setContentsMargins(14, 14, 10, 12)
        self.models = QListWidget()
        self.models.setObjectName("rail")
        self.models.setAccessibleName("Engineering models")
        self.models.currentItemChanged.connect(lambda it, _p: self._pick(it.data(Qt.ItemDataRole.UserRole)) if it and it.data(Qt.ItemDataRole.UserRole) else None)
        rl.addWidget(self.models, 3)
        rl.addWidget(label("EXPERIMENTS", "eyebrow"))
        self.exps = QListWidget()
        self.exps.setObjectName("rail")
        self.exps.setAccessibleName("Recorded experiments")
        self.exps.itemClicked.connect(self._open_exp)
        rl.addWidget(self.exps, 2)
        split.addWidget(rail)

        mid = QWidget()
        ml = QVBoxLayout(mid)
        ml.setContentsMargins(24, 18, 18, 14)
        ml.setSpacing(8)
        self.title = label("", "h2")
        self.title.setStyleSheet("font-size: 14pt;")
        ml.addWidget(self.title)
        self.doc = label("", "faint", selectable=True)
        ml.addWidget(self.doc)
        ml.addWidget(label("INPUTS (JSON)", "eyebrow"))
        ml.addWidget(label('Numbers are read in the units listed for the model; write {"value": 30, "unit": "km"} to use another unit.', "faint"))
        self.params = QPlainTextEdit()
        self.params.setAccessibleName("Model inputs as JSON")
        f = QFont("Consolas")
        f.setStyleHint(QFont.StyleHint.Monospace)
        f.setPointSizeF(9.5)
        self.params.setFont(f)
        ml.addWidget(self.params, 1)
        self.exp_title = QLineEdit()
        self.exp_title.setPlaceholderText("Experiment title (used by Run & record)")
        self.exp_title.setAccessibleName("Experiment title")
        ml.addWidget(self.exp_title)
        prow = QHBoxLayout()
        self.project_pick = QComboBox()
        self.project_pick.setAccessibleName("Engineering project for Run & record")
        self.project_pick.setToolTip("Run & record adds the new experiment to this engineering project (and revision)")
        self.project_pick.currentIndexChanged.connect(lambda _i: self._fill_revisions())
        prow.addWidget(self.project_pick, 3)
        self.revision_pick = QComboBox()
        self.revision_pick.setAccessibleName("Project revision for Run & record")
        prow.addWidget(self.revision_pick, 1)
        ml.addLayout(prow)
        row = QHBoxLayout()
        self.run_btn = QPushButton(icons.icon("bolt", T.ON_ACCENT), " Run")
        self.run_btn.setObjectName("primary")
        self.run_btn.clicked.connect(lambda: self.run(record=False))
        row.addWidget(self.run_btn)
        self.rec_btn = QPushButton(icons.icon("check", T.TEXT_SECONDARY), " Run && record")
        self.rec_btn.setToolTip("Run and keep an experiment record (inputs, model version, results, plots) that can be re-run")
        self.rec_btn.clicked.connect(lambda: self.run(record=True))
        row.addWidget(self.rec_btn)
        row.addStretch(1)
        reset = QPushButton("Example")
        reset.setObjectName("ghost")
        reset.setToolTip("Restore the example input for this model")
        reset.clicked.connect(lambda: self._pick(self.current) if self.current else None)
        row.addWidget(reset)
        ml.addLayout(row)
        ml.addWidget(label("Educational and experimental engineering models with stated assumptions. Not certified design; "
                           "no result here is a physical measurement. Validation status: docs/VALIDATION.md.", "faint"))
        split.addWidget(mid)

        right = QFrame()
        right.setObjectName("inspector")
        right.setMinimumWidth(380)
        rr = QVBoxLayout(right)
        rr.setContentsMargins(18, 18, 18, 14)
        rr.addWidget(label("RESULT", "eyebrow"))
        self.out = QTextBrowser()
        self.out.setObjectName("conversation")
        self.out.setAccessibleName("Result")
        self.out.setHtml(f"<p style='color:{T.TEXT_FAINT};'>Pick a model; its example input is ready. Press Run.</p>")
        rr.addWidget(self.out, 3)
        prow = QHBoxLayout()
        prow.addWidget(label("PLOT", "eyebrow"))
        self.plot_pick = QComboBox()
        self.plot_pick.setAccessibleName("Plot")
        self.plot_pick.currentIndexChanged.connect(self._show_plot)
        prow.addWidget(self.plot_pick, 1)
        rr.addLayout(prow)
        from PyQt6.QtSvgWidgets import QSvgWidget

        self.plot = QSvgWidget()
        self.plot.setMinimumHeight(230)
        self.plot.setAccessibleName("Plot of the result")
        rr.addWidget(self.plot, 3)
        arow = QHBoxLayout()
        self.rerun_btn = QPushButton(icons.icon("retry", T.TEXT_SECONDARY), " Re-run")
        self.rerun_btn.setObjectName("ghost")
        self.rerun_btn.setToolTip("Run the selected experiment again with its stored inputs and compare")
        self.rerun_btn.setEnabled(False)
        self.rerun_btn.clicked.connect(self.rerun)
        arow.addWidget(self.rerun_btn)
        self.report_btn = QPushButton(icons.icon("export", T.TEXT_SECONDARY), " Report")
        self.report_btn.setObjectName("ghost")
        self.report_btn.setToolTip("Write Markdown, HTML and PDF reports of the selected experiment")
        self.report_btn.setEnabled(False)
        self.report_btn.clicked.connect(self.report)
        arow.addWidget(self.report_btn)
        self.ask_btn = QPushButton(icons.icon("chat", T.TEXT_SECONDARY), " Explain")
        self.ask_btn.setObjectName("ghost")
        self.ask_btn.setEnabled(False)
        self.ask_btn.clicked.connect(self._ask)
        arow.addWidget(self.ask_btn)
        self.link_btn = QPushButton(icons.icon("plus", T.TEXT_SECONDARY), " Link")
        self.link_btn.setObjectName("ghost")
        self.link_btn.setToolTip("Link the selected experiment to the project chosen on the left (the experiment record is not changed)")
        self.link_btn.setEnabled(False)
        self.link_btn.clicked.connect(self.link_to_project)
        arow.addWidget(self.link_btn)
        rr.addLayout(arow)
        split.addWidget(right)
        split.setStretchFactor(1, 1)
        split.setSizes([250, 520, 470])
        self._fill_models()
        self.refresh_experiments()
        self.refresh_projects()

    # ----- projects -----
    def _project_store(self):
        from eng.projects import ProjectStore

        return ProjectStore(os.path.join(self.core.p.ENG_DIR, "projects"))

    def refresh_projects(self) -> None:
        cur = self.project_pick.currentData()
        self.project_pick.blockSignals(True)
        self.project_pick.clear()
        self.project_pick.addItem("No project", "")
        try:
            listing = self._project_store().list()["projects"]
        except Exception:
            listing = []
        for p in listing:
            if p["status"] != "archived" and not p["read_only"]:
                self.project_pick.addItem(p["title"], p["id"])
        self.project_pick.setCurrentIndex(max(0, self.project_pick.findData(cur)))
        self.project_pick.blockSignals(False)
        self._fill_revisions()

    def _fill_revisions(self) -> None:
        self.revision_pick.clear()
        pid = self.project_pick.currentData()
        self.revision_pick.setEnabled(bool(pid))
        self.link_btn.setEnabled(bool(pid and self.selected_exp))
        if not pid:
            self.revision_pick.addItem("—", "")
            return
        try:
            prj = self._project_store().get(pid)
        except Exception:
            self.revision_pick.addItem("—", "")
            return
        self.revision_pick.addItem("No revision", "")
        for r in prj.get("revisions", []):
            self.revision_pick.addItem(f"{r['id']} {r['name']}" + (" ●" if r["id"] == prj.get("current_revision") else ""), r["id"])
            self.revision_pick.setItemData(self.revision_pick.count() - 1, "current revision" if r["id"] == prj.get("current_revision") else r.get("description", ""),
                                           Qt.ItemDataRole.ToolTipRole)
        self.revision_pick.setCurrentIndex(max(0, self.revision_pick.findData(prj.get("current_revision") or "")))

    def link_to_project(self) -> None:
        pid, rev = self.project_pick.currentData(), self.revision_pick.currentData()
        if not (pid and self.selected_exp):
            return
        res = self.core.engineering_lab("project_link", project_id=pid, experiment_id=self.selected_exp, revision=rev or "")
        if res.get("status") == "success":
            notify(self, "Linked to the project", "ok", f"{self.selected_exp} → {self.project_pick.currentText()}" + (f" ({rev})" if rev else ""))
        else:
            notify(self, "Not linked", "warn", str(res.get("message", ""))[:200])

    # ----- library -----
    def _fill_models(self) -> None:
        self.models.clear()
        groups = {}
        for name, spec in self.registry.SPECS.items():
            cat = spec.category
            groups.setdefault(cat, []).append(name)
        for cat in ("structures", "machine", "design", "aerospace", "control", "arm", "method"):
            if cat not in groups:
                continue
            h = QListWidgetItem(CATEGORY_NAMES.get(cat, cat).upper())
            h.setFlags(Qt.ItemFlag.NoItemFlags)
            fnt = h.font()
            fnt.setBold(True)
            fnt.setPointSizeF(8)
            h.setFont(fnt)
            self.models.addItem(h)
            for n in groups[cat]:
                spec = self.registry.SPECS[n]
                it = QListWidgetItem("   " + n.replace("_", " ").capitalize() + ("  (deprecated)" if spec.deprecated else ""))
                it.setData(Qt.ItemDataRole.UserRole, n)
                it.setToolTip(f"{spec.title} · v{spec.version} · {spec.validation}")
                self.models.addItem(it)
        for i in range(self.models.count()):
            if self.models.item(i).data(Qt.ItemDataRole.UserRole):
                self.models.setCurrentRow(i)
                break

    def _pick(self, name: str) -> None:
        self.current = name
        spec = self.registry.SPECS[name]
        self.title.setText(spec.title)
        self.doc.setText(f"{name} · version {spec.version} · {spec.validation}")
        self.params.setPlainText(json.dumps(self.registry.EXAMPLES.get(name, {}), indent=2))
        self.out.setHtml(spec_html(self.registry.describe(name)))
        self.last = None
        self.ask_btn.setEnabled(False)
        self._load_plots({})

    def open_for(self, model: str, project_id: str = "", revision: str = "", requirement: Optional[dict] = None) -> None:
        """Guided workflow (P4): select the model with its example inputs, aim Run & record at the project and revision, and
        show the steps (inputs with units, how the requirement will be judged, follow-up studies)."""
        from eng import advisor
        for i in range(self.models.count()):
            if self.models.item(i).data(Qt.ItemDataRole.UserRole) == model:
                self.models.setCurrentRow(i)
                break
        self.refresh_projects()
        if project_id:
            self.project_pick.setCurrentIndex(max(0, self.project_pick.findData(project_id)))
            self._fill_revisions()
            if revision:
                self.revision_pick.setCurrentIndex(max(0, self.revision_pick.findData(revision)))
        if requirement:
            self.exp_title.setText(f"{model} for {requirement.get('id')}: {str(requirement.get('text', ''))[:60]}")
        self.out.setHtml(guide_html(advisor.guide(model, requirement)) + spec_html(self.registry.describe(model)))

    def refresh_experiments(self) -> None:
        self.exps.clear()
        try:
            lst = self._store().list()[:60]
        except Exception:
            lst = []
        if not lst:
            it = QListWidgetItem("No experiments yet: Run & record keeps one")
            it.setFlags(Qt.ItemFlag.NoItemFlags)
            self.exps.addItem(it)
        for r in lst:
            it = QListWidgetItem(f"{r['title']}\n{r['model']} · {r['validation_status']}")
            it.setData(Qt.ItemDataRole.UserRole, r["id"])
            it.setToolTip(f"{r['id']} · {r['created_at']}")
            self.exps.addItem(it)

    def _store(self):
        from eng.experiments import ExperimentStore

        return ExperimentStore(os.path.join(self.core.p.ENG_DIR, "experiments"))

    # ----- run -----
    def _inputs(self) -> Optional[dict]:
        try:
            v = json.loads(self.params.toPlainText() or "{}")
        except ValueError as e:
            self.out.setHtml(f"<p style='color:{T.ERR};'>The inputs are not valid JSON: {html.escape(str(e))}</p>")
            return None
        if not isinstance(v, dict):
            self.out.setHtml(f"<p style='color:{T.ERR};'>The inputs must be a JSON object of named parameters.</p>")
            return None
        return v

    def run(self, record: bool = False) -> None:
        if not self.current:
            return
        params = self._inputs()
        if params is None:
            return
        name = self.current
        title = self.exp_title.text().strip() or f"{name.replace('_', ' ')} run"
        pid, rev = (self.project_pick.currentData() or "", self.revision_pick.currentData() or "") if record else ("", "")
        self.run_btn.setEnabled(False)
        self.rec_btn.setEnabled(False)
        self.out.setHtml(f"<p style='color:{T.TEXT_FAINT};'>Running {html.escape(name)}…</p>")

        def work():
            if record:
                res = self.core.engineering_lab("run", model=name, params=params, record=True, title=title, project_id=pid, revision=rev)
                if res.get("status") != "success":
                    return res
                rec = self._store().get(res["experiment_id"])
                full = self.registry.run(name, **params)
                full["experiment_id"] = rec["id"]
                full["project_id"] = res.get("project_id")
                return full
            return self.registry.run(name, **params)

        run_bg(work, self._done, lambda m: self._done({"status": "error", "message": m}), owner=self)

    def _done(self, out: dict) -> None:
        self.run_btn.setEnabled(True)
        self.rec_btn.setEnabled(True)
        self.last = out
        self.out.setHtml(result_html(out))
        self.ask_btn.setEnabled(out.get("status") == "success")
        self._load_plots(out)
        if out.get("experiment_id"):
            self.selected_exp = out["experiment_id"]
            self.rerun_btn.setEnabled(True)
            self.report_btn.setEnabled(True)
            self.refresh_experiments()
            self.link_btn.setEnabled(bool(self.project_pick.currentData()))
            notify(self, "Experiment recorded", "ok", out["experiment_id"] + (f" · added to {self.project_pick.currentText()}" if out.get("project_id") else ""))
        elif out.get("status") != "success":
            title = UNIT_ERRORS.get(str(out.get("code") or ""), ("Could not run the model", ""))[0]   # the result pane has the detail
            notify(self, title.rstrip("."), "err", str(out.get("message", "")).split(". Usage: ")[0][:160])

    def _load_plots(self, out: dict) -> None:
        self.series = out.get("series") or {}
        self.plot_pick.blockSignals(True)
        self.plot_pick.clear()
        for k, s in self.series.items():
            self.plot_pick.addItem(f"{s.get('ylabel', k)} vs {s.get('xlabel', '')}", k)
        self.plot_pick.blockSignals(False)
        self.plot_pick.setEnabled(bool(self.series))
        self._show_plot()

    def _show_plot(self) -> None:
        from eng.report import plots_for

        key = self.plot_pick.currentData()
        if not key or key not in self.series:
            self.plot.load(QByteArray(b'<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10"/>'))
            return
        w = max(420, self.plot.width())
        svgs = plots_for({"title": self.current or "", "series": {key: self.series[key]}, "id": (self.last or {}).get("experiment_id", "not recorded"),
                          "software": {"eng_model_version": (self.last or {}).get("model_version", "?")}, "validation_status": "model output"},
                         width=w, height=int(w * 0.62))
        if key in svgs:
            self.plot.load(QByteArray(svgs[key].encode("utf-8")))

    # ----- experiments -----
    def _open_exp(self, item) -> None:
        eid = item.data(Qt.ItemDataRole.UserRole)
        if not eid:
            return
        try:
            rec = self._store().get(eid)
        except Exception as e:
            notify(self, "Could not open the experiment", "err", str(e))
            return
        self.selected_exp = eid
        self.rerun_btn.setEnabled(bool(rec.get("model")))
        self.report_btn.setEnabled(True)
        self.link_btn.setEnabled(bool(self.project_pick.currentData()))
        legacy = rec.get("software", {}).get("eng_model_version")   # records before per-model versions: every model was 1.0.0
        out = {"status": "success", "results": rec.get("outputs", {}), "assumptions": rec.get("assumptions", []), "model": rec.get("model"),
               "model_version": rec.get("model_version") or legacy, "units": rec.get("units") or {}, "warnings": rec.get("warnings", []),
               "diagnostics": rec.get("diagnostics", []), "series": rec.get("series") or {}, "experiment_id": eid}
        self.last = out
        if rec.get("model") in self.registry.MODELS:
            self.current = rec["model"]
            self.title.setText(f"{rec['title']} ({rec['model']})")
            self.params.setPlainText(json.dumps(rec.get("inputs", {}), indent=2))
        self.out.setHtml(f"<p style='color:{T.TEXT_SECONDARY};'>{html.escape(rec['id'])} · {html.escape(rec['validation_status'])} · {html.escape(rec.get('created_at', ''))}</p>"
                         + result_html(out))
        self.ask_btn.setEnabled(True)
        self._load_plots(out)

    def rerun(self) -> None:
        if not self.selected_exp:
            return
        res = self.core.engineering_lab("rerun", experiment_id=self.selected_exp)
        extra = []
        if res.get("model_version_changed"):
            extra.append(f"model v{res.get('stored_model_version')} → v{res.get('current_model_version')}")
        if res.get("new_outputs"):
            extra.append(f"{len(res['new_outputs'])} new output(s) not compared")
        note = ("; " + "; ".join(extra)) if extra else ""
        if res.get("status") == "success" and res.get("reproduced"):
            notify(self, "Reproduced", "ok", f"{res.get('compared_values')} stored values, max relative difference "
                                             f"{res.get('max_relative_difference'):.3g}{note}")
        elif res.get("status") == "success" and res.get("reproduced") is None:
            notify(self, "Ran again; nothing stored to compare", "warn", str(res.get("message", ""))[:200])
        else:
            notify(self, "Not reproduced", "warn", (str(res.get("message") or f"max relative difference {res.get('max_relative_difference')}") + note)[:200])

    def report(self) -> None:
        if not self.selected_exp:
            return
        res = self.core.engineering_lab("report", experiment_id=self.selected_exp, formats=["md", "html", "pdf"])
        if res.get("status") != "success":
            notify(self, "Could not write the report", "err", str(res.get("message", ""))[:200])
            return
        notify(self, "Report written", "ok", os.path.dirname(res["files"]["md"]))
        QDesktopServices.openUrl(QUrl.fromLocalFile(res["files"].get("html") or res["files"]["md"]))

    def _ask(self) -> None:
        if not self.last:
            return
        win = self.window()
        if hasattr(win, "go"):
            win.go("Companion")
            brief = {k: v for k, v in self.last.items() if k not in ("series", "candidates")}
            win.companion.send(f"Explain this engineering result in plain terms, including its assumptions, limits and validation status "
                               f"(it is a model output, not a measurement): model {self.current}, "
                               f"result {json.dumps(brief.get('results'), default=str)[:3000]}")
