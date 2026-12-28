"""Engineering projects: the design record behind a piece of engineering work.

Who: someone designing something (a rocket stage, a bracket, the arm) who needs the why next to the numbers.
First thing they see: their projects; inside one, the requirements and whether the linked experiments meet them.
Primary actions: add a requirement with a measurable acceptance criterion, link an experiment (or record a run from
the Lab straight into a project), record a decision with its rationale. Secondary: constraints, assumptions,
revisions, risks, evidence, export.

Not a workspace folder (that is "Project intelligence", which looks at code). Experiments stay the authoritative
numerical records; a project only links them, and the assessment reads their stored outputs (eng/projects.py).
Every change goes through the store, which refuses stale writes (the record's `rev`), newer-schema files and
unreadable files, and keeps removed items in the history.
"""

from __future__ import annotations

import html
import json
import os
from typing import Callable, Dict, List, Optional, Tuple

from PyQt6.QtCore import Qt, QUrl
from PyQt6.QtGui import QDesktopServices
from PyQt6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QFrame, QHBoxLayout, QLineEdit,
                             QListWidget, QListWidgetItem, QPlainTextEdit, QPushButton, QSplitter, QStackedWidget, QTabWidget,
                             QTextBrowser, QVBoxLayout, QWidget)

from . import icons
from . import theme as T
from .feedback import notify
from .widgets import EmptyState, label

VERDICT_TONE = {"met": T.OK, "not met": T.ERR, "inconclusive": T.WARN, "no evidence": T.TEXT_FAINT,
                "written evidence only": T.TEXT_SECONDARY, "waived": T.TEXT_FAINT, "withdrawn": T.TEXT_FAINT}

# (key, label, kind, options) — kind: line | text | choice | check
Field = Tuple[str, str, str, object]


class FormDialog(QDialog):
    """A small form whose submit callback may refuse (EngError text is shown in the dialog, which stays open)."""

    def __init__(self, title: str, intro: str, fields: List[Field], values: Dict[str, object], submit: Callable[[Dict[str, object]], None], parent=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setMinimumWidth(560)
        self.submit = submit
        lay = QVBoxLayout(self)
        lay.setSpacing(8)
        lay.addWidget(label(title, "h2"))
        if intro:
            lay.addWidget(label(intro, "sub"))
        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight)
        self.widgets: Dict[str, QWidget] = {}
        for key, text, kind, opts in fields:
            v = values.get(key)
            if kind == "text":
                w = QPlainTextEdit()
                w.setPlainText("" if v is None else str(v))
                w.setFixedHeight(76)
            elif kind == "choice":
                w = QComboBox()
                for o in opts:  # type: ignore[union-attr]
                    w.addItem(str(o[1]) if isinstance(o, tuple) else str(o), o[0] if isinstance(o, tuple) else o)
                idx = w.findData(v)
                w.setCurrentIndex(max(0, idx))
            elif kind == "check":
                w = QCheckBox()
                w.setChecked(bool(v if v is not None else opts))
            else:
                w = QLineEdit("" if v is None else str(v))
                if isinstance(opts, str):
                    w.setPlaceholderText(opts)
            w.setAccessibleName(text)
            self.widgets[key] = w
            form.addRow(text, w)
        lay.addLayout(form)
        self.error = label("", "warn")
        self.error.setVisible(False)
        lay.addWidget(self.error)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(self._save)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def values(self) -> Dict[str, object]:
        out: Dict[str, object] = {}
        for k, w in self.widgets.items():
            if isinstance(w, QPlainTextEdit):
                out[k] = w.toPlainText()
            elif isinstance(w, QComboBox):
                out[k] = w.currentData()
            elif isinstance(w, QCheckBox):
                out[k] = w.isChecked()
            else:
                out[k] = w.text()  # type: ignore[attr-defined]
        return out

    def _save(self) -> None:
        from eng import EngError
        try:
            self.submit(self.values())
        except (EngError, ValueError) as e:
            self.error.setText(str(e))
            self.error.setVisible(True)
            return
        self.accept()


def comparison_html(cmp: dict) -> str:
    """A revision comparison for the inspector: which runs, whether they are like for like, then what changed."""
    e = html.escape

    def fmt(v) -> str:
        return f"{v:,.6g}" if isinstance(v, (int, float)) and not isinstance(v, bool) else e(str(v if v is not None else "—"))
    revs = cmp.get("revisions") or [{"name": r.get("id")} for r in cmp["runs"]]
    head = " → ".join(e(f"{r.get('id', '')} {r.get('name', '')}".strip()) for r in revs)
    parts = [f"<p style='color:{T.TEXT_FAINT}; margin:0;'>Comparison {e(cmp['comparison_id'][:12])} · from stored runs; no model was run</p>",
             f"<p style='font-size:11pt;'><b>{head}</b></p>"]
    runs = "".join(f"<li>{e(str(r['id']))} · {e(str(r['model']))} v{e(str(r['model_version']))} · {e(str(r.get('validation_status') or ''))}</li>"
                   for r in cmp["runs"])
    parts.append(f"<ul style='margin:0;'>{runs}</ul>")
    tone = T.OK if cmp.get("comparable") else T.WARN
    parts.append(f"<p style='color:{tone};'>{'Like for like: same model, version and assumptions.' if cmp.get('comparable') else 'Not like for like:'}</p>")
    for n in cmp.get("notes", []):
        parts.append(f"<p style='color:{T.WARN}; margin:2px 0;'>⚠ {e(n)}</p>")
    params = [p for p in cmp.get("revision_parameters", []) if len({json.dumps(v, sort_keys=True) for v in p["values"]}) > 1]
    labels = [str(r.get("id") or f"run {i + 1}") for i, r in enumerate(revs)]
    for title, rows in (("Revision parameters that differ", [(p["name"], "", [{"value": v} for v in p["values"]]) for p in params]),
                        ("Inputs that differ", [(r["name"], r["unit"] or "", r["runs"]) for r in cmp["inputs"] if not r["same"]]),
                        ("Outputs that differ", [(r["name"], r["unit"] or "", r["runs"]) for r in cmp["outputs"] if not r["same"]])):
        if not rows:
            continue
        body = ""   # one block per quantity: the inspector is narrow, so values stack instead of squeezing columns
        for name, unit, cells in rows[:40]:
            u = "" if unit in ("", "-", "1") else f" [{e(unit)}]"
            vals = []
            for lab, c in zip(labels, cells):
                v = c.get("value_in_baseline_unit", c.get("value"))
                d = f" <span style='color:{T.TEXT_FAINT};'>{c['relative_difference'] * 100:+.1f} %</span>" if "relative_difference" in c else ""
                vals.append(f"<span style='color:{T.TEXT_FAINT};'>{e(lab)}</span> <b>{fmt(v)}</b>{d}")
            body += (f"<p style='margin:6px 0 0 0; color:{T.TEXT_SECONDARY};'>{e(name.replace('_', ' '))}{u}</p>"
                     f"<p style='margin:0;'>{' &nbsp;→&nbsp; '.join(vals)}</p>")
        parts.append(f"<p style='color:{T.HIGHLIGHT}; margin-top:10px; font-weight:600;'>{title}</p>{body}")
    if not cmp.get("changed_outputs") and not cmp.get("changed_inputs"):
        parts.append(f"<p style='color:{T.TEXT_FAINT};'>The runs have the same inputs and outputs.</p>")
    return "".join(parts)


def proposal_html(x: dict) -> str:
    """An assistant proposal, visibly apart from project facts: a labelled banner, the assistant's reasoning marked as
    unverified, then the item exactly as it would be added."""
    e = html.escape
    tone = {"pending": T.WARN, "accepted": T.OK, "rejected": T.TEXT_FAINT}.get(x["status"], T.TEXT)
    state = {"pending": "Waiting for you: not a project fact", "accepted": f"Accepted as {x.get('item')}",
             "rejected": "Rejected" + (f": {x['reason']}" if x.get("reason") else "")}.get(x["status"], x["status"])
    parts = [f"<p style='color:{T.TEXT_FAINT}; margin:0;'>{x['id']} · proposed {e(x['created_at'][:16].replace('T', ' '))} by "
             f"{e(str(x.get('source')))}</p>",
             f"<table width='100%' cellpadding='7' style='margin:6px 0;'><tr><td style='background:{T.SURFACE_RAISED}; color:{tone};'>"
             f"<b>ASSISTANT SUGGESTION</b> · {e(state)}</td></tr></table>"]
    if x.get("rationale"):
        parts.append(f"<p style='color:{T.TEXT_SECONDARY}; margin-bottom:0;'>Assistant's reasoning (AI text, not verified)</p>"
                     f"<p style='font-style:italic; margin-top:2px;'>{e(x['rationale'])}</p>")
    parts.append(f"<p style='color:{T.TEXT_SECONDARY};'>Proposed {e(x['kind'])}</p><table>")
    for k, v in (x.get("data") or {}).items():
        if v in (None, "", []):
            continue
        if k == "acceptance" and isinstance(v, dict):
            from eng.projects import describe_acceptance
            v = describe_acceptance(v)
        parts.append(f"<tr><td style='color:{T.TEXT_SECONDARY}; padding:3px 12px 3px 0;'>{e(str(k).replace('_', ' '))}</td>"
                     f"<td>{e(', '.join(map(str, v)) if isinstance(v, list) else str(v))}</td></tr>")
    parts.append("</table>")
    if x["status"] == "pending":
        parts.append(f"<p style='color:{T.TEXT_FAINT};'>Accept adds it to the project (marked as coming from {x['id']}); "
                     "Reject keeps it only in the history.</p>")
    return "".join(parts)


def suggestions_html(req: dict, sugg: List[dict], criterion: str) -> str:
    e = html.escape
    parts = [f"<p style='color:{T.TEXT_FAINT}; margin:0;'>Model suggestions for {e(req['id'])} · from the model catalogue "
             "(outputs, units, words); nothing was run</p>",
             f"<p style='font-size:11pt; margin-bottom:2px;'><b>{e(req['text'])}</b></p>"]
    if criterion:
        parts.append(f"<p style='color:{T.TEXT_SECONDARY}; margin-top:0;'>{e(criterion)}</p>")
    for i, sg in enumerate(sugg):
        outs = ", ".join(f"{o['name']}" + (f" [{o['unit']}]" if o.get("unit") not in (None, "-", "1") else "") for o in sg["outputs"][:3])
        parts.append(f"<p style='margin:10px 0 0 0;'><b>{e(sg['title'])}</b> <span style='color:{T.TEXT_FAINT};'>· {e(sg['model'])} "
                     f"v{e(sg['version'])} · {e(sg['validation'])}</span></p>"
                     + "".join(f"<p style='margin:0; color:{T.TEXT_SECONDARY};'>– {e(r)}</p>" for r in sg["reasons"][:3])
                     + (f"<p style='margin:0; color:{T.TEXT_FAINT};'>outputs: {e(outs)}</p>" if outs else "")
                     + f"<p style='margin:2px 0 0 0;'><a href='lab:{e(sg['model'])}' style='color:{T.HIGHLIGHT};'>"
                     f"{'Open guided calculation in the Lab →' if i == 0 else 'Open in the Lab →'}</a></p>")
    parts.append(f"<p style='color:{T.TEXT_FAINT}; margin-top:12px;'>The Lab opens with the model's example inputs, this project "
                 "and its current revision selected for Run &amp; record, and the steps to judge the requirement.</p>")
    return "".join(parts)


def _ids(text: object) -> List[str]:
    return [x.strip() for x in str(text or "").replace(";", ",").split(",") if x.strip()]


def _count(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


def _num(text: object, field: str) -> Optional[float]:
    s = str(text or "").strip()
    if not s:
        return None
    try:
        return float(s)
    except ValueError:
        raise ValueError(f"{field} must be a number (got '{s}')") from None


class EngineeringProjects(QWidget):
    def __init__(self, core, parent=None):
        super().__init__(parent)
        from eng import experiments, projects

        self.core = core
        self.P = projects
        self.store = projects.ProjectStore(os.path.join(core.p.ENG_DIR, "projects"))
        self.exps = experiments.ExperimentStore(os.path.join(core.p.ENG_DIR, "experiments"))
        self.project: Optional[dict] = None
        self.assessment: Dict[str, dict] = {}
        self.last_comparison: Optional[dict] = None
        self.open_in_lab: Optional[Callable] = None   # set by the Engineering page: (model, project_id, revision, requirement)
        self.suggestion_req: Optional[dict] = None

        split = QSplitter(self)
        split.setHandleWidth(1)
        split.setChildrenCollapsible(False)
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.addWidget(split)

        rail = QFrame()
        rail.setObjectName("rail")
        rail.setMinimumWidth(200)
        rail.setMaximumWidth(280)
        rl = QVBoxLayout(rail)
        rl.setContentsMargins(14, 14, 10, 12)
        rl.addWidget(label("ENGINEERING PROJECTS", "eyebrow"))
        self.list = QListWidget()
        self.list.setObjectName("rail")
        self.list.setAccessibleName("Engineering projects")
        self.list.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.currentItemChanged.connect(lambda it, _p: self.open(it.data(Qt.ItemDataRole.UserRole)) if it and it.data(Qt.ItemDataRole.UserRole) else None)
        rl.addWidget(self.list, 1)
        self.unreadable = label("", "warn")
        self.unreadable.setVisible(False)
        rl.addWidget(self.unreadable)
        new = QPushButton(icons.icon("plus", T.ON_ACCENT), " New project")
        new.setObjectName("primary")
        new.clicked.connect(self.new_project)
        rl.addWidget(new)
        rl.addWidget(label("A design record: requirements, decisions, revisions and the experiments that support them. "
                           "Not a workspace folder.", "faint"))
        split.addWidget(rail)

        self.body = QStackedWidget()
        self.empty = EmptyState("engineering", "No engineering project yet",
                                "Start one to keep the brief, the requirements with measurable acceptance criteria, the decisions "
                                "and their rationale next to the experiments that back them.", "New project", self.new_project)
        self.body.addWidget(self.empty)
        self.body.addWidget(self._project_view())
        split.addWidget(self.body)

        right = QFrame()
        right.setObjectName("inspector")
        right.setMinimumWidth(300)
        rr = QVBoxLayout(right)
        rr.setContentsMargins(18, 18, 18, 14)
        rr.addWidget(label("DETAIL", "eyebrow"))
        self.detail = QTextBrowser()
        self.detail.setObjectName("conversation")
        self.detail.setAccessibleName("Selected item")
        self.detail.setOpenExternalLinks(False)
        self.detail.setOpenLinks(False)
        self.detail.anchorClicked.connect(self._link)
        rr.addWidget(self.detail, 1)
        split.addWidget(right)
        split.setStretchFactor(1, 1)
        split.setSizes([220, 660, 360])
        self.refresh()

    # ------------------------------------------------------------------ layout
    def _project_view(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(24, 18, 18, 14)
        lay.setSpacing(8)
        head = QHBoxLayout()
        self.title = label("", "h2")
        self.title.setStyleSheet("font-size: 14pt;")
        head.addWidget(self.title, 1)
        edit = QPushButton("Edit")
        edit.setObjectName("ghost")
        edit.setToolTip("Edit the title, brief, objectives and status")
        edit.clicked.connect(self.edit_project)
        head.addWidget(edit)
        self.export_btn = QPushButton(icons.icon("export", T.TEXT_SECONDARY), " Export")
        self.export_btn.setToolTip("Write the project with its requirements, decisions, linked experiment records and provenance (JSON and Markdown)")
        self.export_btn.clicked.connect(self.export)
        head.addWidget(self.export_btn)
        lay.addLayout(head)
        self.meta = label("", "faint", selectable=True)
        lay.addWidget(self.meta)
        self.summary = label("", "sub")
        lay.addWidget(self.summary)

        self.tabs = QTabWidget()
        self.tabs.setStyleSheet("QTabBar::tab { padding: 8px 8px; }")
        self.tabs.setUsesScrollButtons(False)   # six tabs fit at 1280 px; scroll arrows would hide the first one
        self.lists: Dict[str, QListWidget] = {}
        tab_defs = [
            ("Requirements", "Requirements and their acceptance criteria",
             [("requirement", "Requirements", [("Add", self.add_requirement), ("Suggest models", self.suggest_models)])]),
            ("Decisions", "Engineering decisions and their rationale",
             [("decision", "Decisions", [("Record", lambda: self.add_item("decision"))])]),
            ("Revisions", "Named design states; experiments can be linked to a revision",
             [("revision", "Revisions (design states)", [("Add", lambda: self.add_item("revision")), ("Make current", self.make_current),
                                                         ("Compare", self.compare_revisions)]),
              ("comparison", "Saved comparisons (evidence for decisions)", [("Save last comparison", self.save_comparison)])]),
            ("Evidence", "Linked experiments and reports, and other validation evidence",
             [("link", "Linked experiments", [("Link experiment", self.link_experiment)]), ("report", "Linked reports", []),
              ("evidence", "Validation evidence", [("Add", lambda: self.add_item("evidence"))])]),
            ("Context", "Constraints, assumptions and risks",
             [("constraint", "Constraints", [("Add", lambda: self.add_item("constraint"))]),
              ("assumption", "Assumptions", [("Add", lambda: self.add_item("assumption"))]),
              ("risk", "Risks", [("Add", lambda: self.add_item("risk"))])]),
            ("Proposals", "Suggestions from the assistant: not project facts until you accept them",
             [("proposal", "Assistant proposals", [("Accept", lambda: self.decide_proposal(True)),
                                                   ("Reject", lambda: self.decide_proposal(False))])]),
        ]
        for tab_name, tab_tip, sections in tab_defs:
            page = QWidget()
            pl = QVBoxLayout(page)
            pl.setContentsMargins(4, 10, 4, 4)
            for key, heading, actions in sections:
                row = QHBoxLayout()
                row.addWidget(label(heading.upper(), "eyebrow"))
                row.addStretch(1)
                for text, fn in actions:
                    b = QPushButton(text)
                    b.setObjectName("ghost")
                    b.clicked.connect(fn)
                    row.addWidget(b)
                if key not in ("report", "proposal"):
                    ed = QPushButton("Edit")
                    ed.setObjectName("ghost")
                    ed.clicked.connect(lambda _=False, k=key: self.edit_selected(k))
                    rm = QPushButton("Unlink" if key == "link" else "Remove")
                    rm.setObjectName("ghost")
                    rm.setToolTip("Removed items stay in the project history" if key != "link" else "The experiment record itself is not changed")
                    rm.clicked.connect(lambda _=False, k=key: self.remove_selected(k))
                    if key not in ("link", "comparison"):
                        row.addWidget(ed)
                    row.addWidget(rm)
                pl.addLayout(row)
                lst = QListWidget()
                lst.setAccessibleName(heading)
                lst.setWordWrap(True)
                lst.currentItemChanged.connect(lambda it, _p, k=key: self._show(k, it))
                lst.itemDoubleClicked.connect(lambda _it, k=key: self.edit_selected(k))
                self.lists[key] = lst
                if key == "proposal":
                    pl.addWidget(label("The assistant can suggest requirements, decisions, assumptions, constraints and risks. They "
                                       "stay here, outside the project, until you accept (they become project items, marked with "
                                       "their origin) or reject them.", "faint"))
                pl.addWidget(lst, 1)
            self.tabs.setTabToolTip(self.tabs.addTab(page, tab_name), tab_tip)
        self.proposals_tab = self.tabs.count() - 1
        lay.addWidget(self.tabs, 1)
        return w

    # ------------------------------------------------------------------ data
    def refresh(self) -> None:
        listing = self.store.list()
        cur = self.project["id"] if self.project else None
        self.list.blockSignals(True)
        self.list.clear()
        for p in listing["projects"]:
            c = p["counts"]
            it = QListWidgetItem(f"{p['title']}\n{p['status']} · {c['requirements']} req · {_count(c['experiments'], 'run')}"
                                 + (" · read-only" if p["read_only"] else ""))
            it.setData(Qt.ItemDataRole.UserRole, p["id"])
            it.setToolTip(f"{p['title']}\n{p['id']} · updated {p.get('updated_at') or ''}")
            self.list.addItem(it)
        self.list.blockSignals(False)
        bad = listing["unreadable"]
        self.unreadable.setText(f"{len(bad)} project file(s) could not be read and were left unchanged: " + ", ".join(b["file"] for b in bad[:3]) if bad else "")
        self.unreadable.setVisible(bool(bad))
        ids = [p["id"] for p in listing["projects"]]
        if cur in ids:
            self._select(cur)
        elif ids:
            self._select(ids[0])
        else:
            self.project = None
            self.body.setCurrentIndex(0)
            self.detail.setHtml(f"<p style='color:{T.TEXT_FAINT};'>Nothing selected.</p>")

    def _select(self, pid: str) -> None:
        for i in range(self.list.count()):
            if self.list.item(i).data(Qt.ItemDataRole.UserRole) == pid:
                self.list.setCurrentRow(i)
                self.open(pid)
                return

    def open(self, pid: str) -> None:
        from eng import EngError
        try:
            self.project = self.store.get(pid)
        except EngError as e:
            notify(self, "Could not open the project", "err", str(e))
            self.refresh()
            return
        try:
            self.assessment = {a["id"]: a for a in self.P.assess(self.project, self.exps)}
        except Exception as e:  # never hide the project because an assessment failed
            self.assessment = {}
            notify(self, "Could not assess the requirements", "warn", str(e)[:200])
        self.body.setCurrentIndex(1)
        self._render()

    def _render(self) -> None:
        p = self.project or {}
        self.title.setText(p.get("title", ""))
        cur = p.get("current_revision")
        cur_name = next((r["name"] for r in p.get("revisions", []) if r["id"] == cur), "")
        self.meta.setText(f"{p.get('id')} · {p.get('status')} · current revision {cur + ' ' + cur_name if cur else 'none'}"
                          + (" · READ-ONLY (written by a newer Prometheus)" if p.get("read_only") else ""))
        verdicts = [a["verdict"] for a in self.assessment.values()]
        counts = {v: verdicts.count(v) for v in ("met", "not met", "inconclusive", "no evidence")}
        self.summary.setText(("Brief: " + p["brief"][:220] + ("…" if len(p.get("brief", "")) > 220 else "") + "\n" if p.get("brief") else "")
                             + (f"{len(verdicts)} requirements: {counts['met']} met, {counts['not met']} not met, {counts['inconclusive']} inconclusive, "
                                f"{counts['no evidence']} without evidence (from stored experiment results)" if verdicts else "No requirements yet."))
        self.export_btn.setEnabled(bool(p))

        def fill(key: str, rows: List[Tuple[str, str]]) -> None:
            lst = self.lists[key]
            lst.clear()
            for rid, text in rows:
                it = QListWidgetItem(text)
                it.setData(Qt.ItemDataRole.UserRole, rid)
                lst.addItem(it)

        fill("requirement", [(r["id"], f"{r['id']} · {r['priority']} · {r['text']}\n    {self.P.describe_acceptance(r.get('acceptance')) or r.get('acceptance_text', '')}"
                              f"  →  {self.assessment.get(r['id'], {}).get('verdict', r.get('status'))}") for r in p.get("requirements", [])])
        fill("decision", [(d["id"], f"{d['id']} · {d['status']} · {d['title']}") for d in p.get("decisions", [])])
        fill("revision", [(r["id"], f"{r['id']} · {r['name']}" + ("  (current)" if r["id"] == cur else "") + (f"  · from {r['parent']}" if r.get("parent") else ""))
                          for r in p.get("revisions", [])])
        fill("link", [(x["id"], f"{x['id']} · {(x.get('snapshot') or {}).get('title', '')}\n    {(x.get('snapshot') or {}).get('model', '')}"
                       + (f" · revision {x['revision']}" if x.get("revision") else "") + (f" · evidence for {', '.join(x['requirements'])}" if x.get("requirements") else ""))
                      for x in p.get("experiments", [])])
        fill("report", [(r["path"], r["path"] + (f" · {r['experiment']}" if r.get("experiment") else "")) for r in p.get("reports", [])])
        fill("constraint", [(c["id"], f"{c['id']} · {c['kind']} · {c['text']}") for c in p.get("constraints", [])])
        fill("assumption", [(a["id"], f"{a['id']} · {a['text']}") for a in p.get("assumptions", [])])
        fill("risk", [(k["id"], f"{k['id']} · {k['likelihood']}/{k['impact']} · {k['status']} · {k['text']}") for k in p.get("risks", [])])
        fill("evidence", [(x["id"], f"{x['id']} · {x['kind']} · {x['text']}") for x in p.get("evidence", [])])
        fill("comparison", [(c["id"], f"{c['id']} · {c['title']}\n    {'like for like' if c.get('comparable') else 'not like for like'} · "
                             f"{len(c.get('changed_outputs') or [])} outputs changed") for c in p.get("comparisons", [])])
        props = p.get("proposals", [])
        fill("proposal", [(x["id"], f"{x['id']} · {x['status']} · {x['kind']} · "
                           f"{(x.get('data') or {}).get('text') or (x.get('data') or {}).get('title') or ''}") for x in reversed(props)])
        pending = sum(1 for x in props if x["status"] == "pending")
        self.tabs.setTabText(self.proposals_tab, f"Proposals ({pending})" if pending else "Proposals")
        self.detail.setHtml(self._overview_html())

    def _overview_html(self) -> str:
        p, e = self.project or {}, html.escape
        parts = [f"<p style='color:{T.TEXT_FAINT}; margin:0;'>Project overview · select an item for its detail</p>"]
        if p.get("brief"):
            parts.append(f"<p style='color:{T.TEXT_SECONDARY}; margin-top:8px;'>Brief</p><p>{e(p['brief'])}</p>")
        if p.get("objectives"):
            parts.append(f"<p style='color:{T.TEXT_SECONDARY};'>Objectives</p><ul>" + "".join(f"<li>{e(o)}</li>" for o in p["objectives"]) + "</ul>")
        hist = p.get("history", [])[-6:]
        if hist:
            parts.append(f"<p style='color:{T.TEXT_SECONDARY};'>Recent changes</p><ul>" + "".join(
                f"<li>{e(h['at'][:16].replace('T', ' '))} · {e(h['action'])} · {e(str(h.get('source', '')))}</li>" for h in reversed(hist)) + "</ul>")
        return "".join(parts)

    def _item(self, key: str, rid: str) -> Optional[dict]:
        p = self.project or {}
        coll = {"link": "experiments", "report": "reports", "proposal": "proposals", "comparison": "comparisons"}.get(key) or self.P.KINDS[key][0]
        return next((x for x in p.get(coll, []) if x.get("id", x.get("path")) == rid), None)

    def _show(self, key: str, it: Optional[QListWidgetItem]) -> None:
        if not it or not self.project:
            return
        x = self._item(key, it.data(Qt.ItemDataRole.UserRole))
        if x is None:
            return
        e = html.escape
        if key == "requirement":
            a = self.assessment.get(x["id"], {})
            v = a.get("verdict", "")
            rows = [f"<p style='color:{T.TEXT_FAINT}; margin:0;'>{x['id']} · {e(x['priority'])} · status {e(x['status'])}</p>",
                    f"<p style='font-size:11pt;'>{e(x['text'])}</p>",
                    f"<p style='color:{T.TEXT_SECONDARY};'>Acceptance</p><p>{e(self.P.describe_acceptance(x.get('acceptance')) or x.get('acceptance_text') or '')}</p>"]
            if x.get("acceptance") and x.get("acceptance_text"):
                rows.append(f"<p style='color:{T.TEXT_FAINT};'>{e(x['acceptance_text'])}</p>")
            rows.append(f"<p style='color:{VERDICT_TONE.get(v, T.TEXT)}; font-weight:600;'>Assessment: {e(v)}"
                        + (f" · strongest evidence: {e(a['strongest_validation'])}" if a.get("strongest_validation") else "") + "</p>")
            for ev in a.get("evidence", []):
                if isinstance(ev.get("value_in_criterion_unit"), (int, float)):
                    acc = x.get("acceptance") or {}
                    cu = "" if acc.get("unit") in ("-", "1", None) else f" {acc['unit']}"
                    val = f"{ev['value_in_criterion_unit']:,.6g}{cu}"
                    if ev.get("unit") not in (acc.get("unit"), "-", "1"):
                        val += f" (stored {ev['value']:,.6g} {e(str(ev['unit']))})"
                elif isinstance(ev.get("value"), (int, float)):
                    val = f"{ev['value']:,.6g} {e(str(ev.get('unit', '')))}"
                else:
                    val = e(str(ev.get("detail", "")))
                rows.append(f"<p style='margin:2px 0;'>• {e(ev['experiment'])}: <b>{e(ev['result'])}</b> · {val}"
                            + (f" · {e(ev.get('validation_status') or '')}" if ev.get("validation_status") else "")
                            + (" · earlier revision" if ev.get("earlier_revision") else "") + (" · record changed since linked" if ev.get("changed_since_linked") else "")
                            + (f" · unit from {e(ev['unit_source'])}" if ev.get("unit_source") else "") + "</p>")
            for n in a.get("notes", []):
                rows.append(f"<p style='color:{T.WARN};'>ⓘ {e(n)}</p>")
            if x.get("rationale"):
                rows.append(f"<p style='color:{T.TEXT_SECONDARY};'>Why</p><p>{e(x['rationale'])}</p>")
            if not a.get("evidence"):
                rows.append(f"<p style='color:{T.TEXT_FAINT};'>No experiment is linked as evidence. Link one on the Experiments tab, or "
                            "record a run from the Engineering lab with this project selected.</p>")
            self.detail.setHtml("".join(rows))
            return
        if key == "proposal":
            self.detail.setHtml(proposal_html(x))
            return
        if key == "comparison":
            v = next(iter(self.P.verify_comparisons({"comparisons": [x]}, self.exps)), {})
            runs = "".join(f"<li>{e(b['id'])} · {e(str(b.get('model')))} v{e(str(b.get('model_version')))}</li>" for b in x["basis"])
            cited = [d["id"] for d in (self.project or {}).get("decisions", []) if x["id"] in (d.get("comparisons") or [])]
            self.detail.setHtml(
                f"<p style='color:{T.TEXT_FAINT}; margin:0;'>{x['id']} · comparison {e(x['comparison_id'][:12])} · saved "
                f"{e(x['saved_at'][:16].replace('T', ' '))}</p><p style='font-size:11pt;'><b>{e(x['title'])}</b></p><ul>{runs}</ul>"
                + f"<p style='color:{T.OK if v.get('reproduced') else T.ERR};'>{e(v.get('message', ''))}</p>"
                + (f"<p style='color:{T.TEXT_SECONDARY};'>Inputs changed</p><p>{e(', '.join(x['changed_inputs']))}</p>" if x.get("changed_inputs") else "")
                + (f"<p style='color:{T.TEXT_SECONDARY};'>Outputs changed</p><p>{e(', '.join(x['changed_outputs'][:20]))}</p>" if x.get("changed_outputs") else "")
                + "".join(f"<p style='color:{T.WARN}; margin:2px 0;'>⚠ {e(n)}</p>" for n in x.get("notes") or [])
                + f"<p style='color:{T.TEXT_FAINT};'>{'Cited by ' + ', '.join(cited) if cited else 'Not cited by a decision yet: record a decision and list ' + x['id'] + ' under comparisons.'}</p>")
            return
        if key == "decision":
            self.detail.setHtml(
                f"<p style='color:{T.TEXT_FAINT}; margin:0;'>{x['id']} · {e(x['status'])}" + (f" · supersedes {x['supersedes']}" if x.get("supersedes") else "")
                + (f" · superseded by {x['superseded_by']}" if x.get("superseded_by") else "") + "</p>"
                f"<p style='font-size:11pt;'><b>{e(x['title'])}</b></p><p style='color:{T.TEXT_SECONDARY};'>Decision</p><p>{e(x['decision'])}</p>"
                f"<p style='color:{T.TEXT_SECONDARY};'>Rationale</p><p>{e(x['rationale'])}</p>"
                + (f"<p style='color:{T.TEXT_SECONDARY};'>Alternatives considered</p><ul>" + "".join(f"<li>{e(a)}</li>" for a in x["alternatives"]) + "</ul>" if x.get("alternatives") else "")
                + (f"<p style='color:{T.TEXT_FAINT};'>Requirements {e(', '.join(x['requirements']))}</p>" if x.get("requirements") else "")
                + (f"<p style='color:{T.TEXT_FAINT};'>Experiments {e(', '.join(x['experiments']))}</p>" if x.get("experiments") else "")
                + (f"<p style='color:{T.TEXT_FAINT};'>Comparisons {e(', '.join(x['comparisons']))}</p>" if x.get("comparisons") else "")
                + (f"<p style='color:{T.TEXT_FAINT};'>Accepted from assistant proposal {e(x['origin']['proposal'])}</p>" if x.get("origin") else ""))
            return
        if key == "link":
            try:
                rec = self.exps.get(x["id"])
                from .eng_lab import result_html
                body = result_html({"status": "success", "results": rec.get("outputs", {}), "assumptions": rec.get("assumptions", []), "model": rec.get("model"),
                                    "model_version": rec.get("model_version") or (rec.get("software") or {}).get("eng_model_version"),
                                    "units": rec.get("units") or {}, "warnings": rec.get("warnings", []), "diagnostics": rec.get("diagnostics", [])})
                head = f"<p style='color:{T.TEXT_SECONDARY};'>{e(rec['id'])} · {e(rec.get('title', ''))} · {e(rec.get('validation_status', ''))}</p>"
            except Exception as err:
                head, body = f"<p style='color:{T.ERR};'>The experiment record could not be read: {e(str(err))}</p>", ""
            self.detail.setHtml(head + (f"<p style='color:{T.TEXT_FAINT};'>Linked {e(x['linked_at'][:16].replace('T', ' '))}"
                                        + (f" · revision {e(x['revision'])}" if x.get("revision") else "") + (f" · {e(x['note'])}" if x.get("note") else "") + "</p>") + body)
            return
        if key == "revision":
            runs = [l["id"] for l in (self.project or {}).get("experiments", []) if l.get("revision") == x["id"]]
            self.detail.setHtml(f"<p style='color:{T.TEXT_FAINT}; margin:0;'>{x['id']}" + (f" · from {x['parent']}" if x.get("parent") else "") + "</p>"
                                f"<p style='font-size:11pt;'><b>{e(x['name'])}</b></p><p>{e(x.get('description', ''))}</p>"
                                + (f"<p style='color:{T.TEXT_SECONDARY};'>Parameters</p><pre style='color:{T.HIGHLIGHT}; white-space:pre-wrap;'>{e(json.dumps(x['parameters'], indent=2))}</pre>" if x.get("parameters") else "")
                                + f"<p style='color:{T.TEXT_SECONDARY};'>Runs</p><p>{e(', '.join(runs) or 'none linked yet')}</p>")
            return
        fields = {k: v for k, v in x.items() if k not in ("id",)}
        self.detail.setHtml(f"<p style='color:{T.TEXT_FAINT}; margin:0;'>{e(str(x.get('id', x.get('path'))))}</p><table>" + "".join(
            f"<tr><td style='color:{T.TEXT_SECONDARY}; padding:3px 12px 3px 0;'>{e(str(k).replace('_', ' '))}</td><td>{e(', '.join(v) if isinstance(v, list) else str(v))}</td></tr>"
            for k, v in fields.items() if v not in (None, "", [])) + "</table>")

    # ------------------------------------------------------------------ actions
    def _apply(self, fn: Callable[[int], dict], what: str) -> None:
        """Run a store change against the revision on screen; on a conflict, reload and say so."""
        from eng import EngError
        if not self.project:
            return
        try:
            self.project = fn(self.project["rev"])
        except EngError as e:
            if "changed since it was opened" in str(e):
                notify(self, "The project changed elsewhere", "warn", "It was reloaded; make the change again.")
                self.open(self.project["id"])
                self.refresh()
                return
            raise
        self.assessment = {a["id"]: a for a in self.P.assess(self.project, self.exps)}
        self._render()
        self.refresh()
        notify(self, what, "ok", self.project["id"])

    def new_project(self) -> None:
        def submit(v):
            p = self.store.create(str(v["title"]), str(v["brief"]), str(v["objectives"]))
            self.project = p
        d = FormDialog("New engineering project", "What are you designing, and what must it achieve?",
                       [("title", "Title", "line", "e.g. Sounding rocket, 20 km apogee"), ("brief", "Brief", "text", None),
                        ("objectives", "Objectives (one per line)", "text", None)], {}, submit, self)
        if d.exec():
            self.refresh()
            self._select(self.project["id"])

    def edit_project(self) -> None:
        p = self.project
        if not p:
            return
        d = FormDialog("Edit project", "", [("title", "Title", "line", None), ("brief", "Brief", "text", None),
                                             ("objectives", "Objectives (one per line)", "text", None),
                                             ("status", "Status", "choice", self.P.PROJECT_STATUSES)],
                       {"title": p["title"], "brief": p.get("brief", ""), "objectives": "\n".join(p.get("objectives", [])), "status": p["status"]},
                       lambda v: self._apply(lambda rev: self.store.update(p["id"], expected_rev=rev, title=v["title"], brief=v["brief"],
                                                                           objectives=v["objectives"], status=v["status"]), "Project saved"), self)
        d.exec()

    def _req_fields(self) -> List[Field]:
        from eng.metadata import SPECS
        return [("text", "Requirement", "text", None), ("priority", "Priority", "choice", self.P.PRIORITIES),
                ("model", "Model (optional)", "choice", [("", "any model")] + [(n, n) for n in sorted(SPECS)]),
                ("output", "Output", "line", "e.g. apogee_m"), ("comparator", "Comparison", "choice", [("", "none (written criterion only)")] + [(c, c) for c in self.P.COMPARATORS]),
                ("target", "Target", "line", "a number"), ("unit", "Unit", "line", "e.g. km, MPa, - for dimensionless"),
                ("tolerance", "Tolerance (for 'within')", "line", "same unit as the target"),
                ("acceptance_text", "Written criterion", "text", None), ("rationale", "Why it matters", "text", None),
                ("status", "Status", "choice", self.P.REQUIREMENT_STATUSES)]

    def _req_data(self, v) -> dict:
        acc = None
        if v["comparator"]:
            acc = {"output": str(v["output"]).strip(), "comparator": v["comparator"], "target": _num(v["target"], "Target"),
                   "unit": str(v["unit"]).strip() or "-", "tolerance": _num(v["tolerance"], "Tolerance") if v["comparator"] == "within" else None,
                   "model": v["model"] or None}
        return {"text": v["text"], "priority": v["priority"], "acceptance": acc, "acceptance_text": v["acceptance_text"],
                "rationale": v["rationale"], "status": v["status"]}

    def add_requirement(self, existing: Optional[dict] = None) -> None:
        if not self.project:
            return
        pid = self.project["id"]
        vals: Dict[str, object] = {"priority": "must", "status": "open", "unit": ""}
        if existing:
            acc = existing.get("acceptance") or {}
            vals = {**existing, **{k: acc.get(k) for k in ("output", "comparator", "target", "unit", "tolerance", "model")}}
            vals["model"] = acc.get("model") or ""
            vals["comparator"] = acc.get("comparator") or ""
        if existing:
            sub = lambda v: self._apply(lambda rev: self.store.edit(pid, "requirement", existing["id"], self._req_data(v), expected_rev=rev), "Requirement saved")  # noqa: E731
        else:
            sub = lambda v: self._apply(lambda rev: self.store.add(pid, "requirement", self._req_data(v), expected_rev=rev), "Requirement added")  # noqa: E731
        FormDialog("Edit requirement" if existing else "Add requirement",
                   "A measurable criterion names a model output, a comparison and a target with its unit; it is checked against the "
                   "stored results of the experiments you link as evidence.", self._req_fields(), vals, sub, self).exec()

    def _fields(self, kind: str) -> List[Field]:
        p = self.project or {}
        dec_ids = [("", "none")] + [(d["id"], f"{d['id']} {d['title']}") for d in p.get("decisions", [])]
        rev_ids = [("", "none")] + [(r["id"], f"{r['id']} {r['name']}") for r in p.get("revisions", [])]
        return {
            "constraint": [("text", "Constraint", "text", None), ("kind", "Kind", "choice", self.P.CONSTRAINT_KINDS)],
            "assumption": [("text", "Assumption", "text", None), ("source", "Source", "line", "where it comes from")],
            "decision": [("title", "Title", "line", None), ("decision", "Decision", "text", None), ("rationale", "Rationale", "text", None),
                         ("alternatives", "Alternatives (one per line)", "text", None), ("status", "Status", "choice", self.P.DECISION_STATUSES),
                         ("supersedes", "Supersedes", "choice", dec_ids), ("requirements", "Requirements (ids)", "line", "R1, R2"),
                         ("experiments", "Experiments (linked ids)", "line", "EXP-…"),
                         ("comparisons", "Saved comparisons (ids)", "line", "Q1")],
            "revision": [("name", "Name", "line", "e.g. Baseline, Longer burn"), ("description", "What changed", "text", None),
                         ("parameters", "Parameters (JSON)", "text", None), ("parent", "From revision", "choice", rev_ids),
                         ("make_current", "Make it the current revision", "check", True)],
            "risk": [("text", "Risk", "text", None), ("likelihood", "Likelihood", "choice", self.P.RISK_LEVELS),
                     ("impact", "Impact", "choice", self.P.RISK_LEVELS), ("mitigation", "Mitigation", "text", None),
                     ("status", "Status", "choice", self.P.RISK_STATUSES)],
            "evidence": [("text", "Evidence", "text", None), ("kind", "Kind", "choice", self.P.EVIDENCE_KINDS),
                         ("ref", "Reference", "line", "test id, document, hardware experiment id"), ("supports", "Supports requirements", "line", "R1, R2")],
        }[kind]

    def _data(self, kind: str, v: dict) -> dict:
        d = dict(v)
        if kind == "decision":
            d["requirements"], d["experiments"] = _ids(v["requirements"]), _ids(v["experiments"])
            d["comparisons"] = _ids(v.get("comparisons", ""))
            d["alternatives"] = str(v["alternatives"])
            d["supersedes"] = v["supersedes"] or None
        if kind == "revision":
            txt = str(v["parameters"]).strip()
            try:
                d["parameters"] = json.loads(txt) if txt else {}
            except ValueError as e:
                raise ValueError(f"Parameters must be JSON: {e}") from None
            d["parent"] = v["parent"] or None
        if kind == "evidence":
            d["supports"] = _ids(v["supports"])
        return d

    def add_item(self, kind: str, existing: Optional[dict] = None) -> None:
        if not self.project:
            return
        pid = self.project["id"]
        vals: Dict[str, object] = dict(existing or {})
        if existing:
            for k in ("requirements", "experiments", "supports", "comparisons"):
                if isinstance(vals.get(k), list):
                    vals[k] = ", ".join(vals[k])  # type: ignore[arg-type]
            if isinstance(vals.get("alternatives"), list):
                vals["alternatives"] = "\n".join(vals["alternatives"])  # type: ignore[arg-type]
            if "parameters" in vals:
                vals["parameters"] = json.dumps(vals["parameters"], indent=2)
            vals["make_current"] = False
            sub = lambda v: self._apply(lambda rev: self.store.edit(pid, kind, existing["id"], self._data(kind, v), expected_rev=rev), f"{kind.capitalize()} saved")  # noqa: E731
        else:
            if kind == "revision":
                vals["parent"] = (self.project or {}).get("current_revision") or ""
            sub = lambda v: self._apply(lambda rev: self.store.add(pid, kind, self._data(kind, v), expected_rev=rev), f"{kind.capitalize()} added")  # noqa: E731
        intro = {"decision": "Record what was decided and why, so the reasoning survives with the numbers.",
                 "revision": "A revision is a named design state (for example a parameter set). Experiments can be linked to it.",
                 "evidence": "Hardware evidence needs a reference to measured data; a model run is not a measurement."}.get(kind, "")
        FormDialog(("Edit " if existing else "Add ") + kind, intro, self._fields(kind), vals, sub, self).exec()

    def link_experiment(self) -> None:
        if not self.project:
            return
        pid = self.project["id"]
        linked = {x["id"] for x in self.project.get("experiments", [])}
        exps = [e for e in self.exps.list() if e["id"] not in linked]
        if not exps:
            notify(self, "No experiment to link", "warn", "Record one in the Engineering lab (Run & record) first.")
            return
        p = self.project
        fields: List[Field] = [("experiment", "Experiment", "choice", [(e["id"], f"{e['title']} · {e['model']} · {e['id']}") for e in exps]),
                               ("revision", "Revision", "choice", [("", "none")] + [(r["id"], f"{r['id']} {r['name']}") for r in p.get("revisions", [])]),
                               ("requirements", "Evidence for requirements", "line", "R1, R2"), ("note", "Note", "line", None)]
        FormDialog("Link experiment", "The experiment record is not changed; the project keeps the link and a snapshot of its provenance.",
                   fields, {"revision": p.get("current_revision") or ""},
                   lambda v: self._apply(lambda rev: self.store.link_experiment(pid, self.exps, v["experiment"], revision=v["revision"] or None,
                                                                                requirements=_ids(v["requirements"]), note=str(v["note"]), expected_rev=rev),
                                         "Experiment linked"), self).exec()

    def compare_revisions(self) -> None:
        """Compare the selected revision with the one it came from (or every revision with a run), from stored runs only."""
        p = self.project
        if not p:
            return
        with_runs = [r["id"] for r in p.get("revisions", []) if any(l.get("revision") == r["id"] for l in p.get("experiments", []))]
        it = self.lists["revision"].currentItem()
        sel = it.data(Qt.ItemDataRole.UserRole) if it else None
        rev = next((r for r in p.get("revisions", []) if r["id"] == sel), None)
        if rev and rev.get("parent"):
            wanted = [rev["parent"], rev["id"]]
        elif len(with_runs) >= 2:
            wanted = with_runs
        else:
            notify(self, "Nothing to compare yet", "warn", "Link a run to at least two revisions: record a run in the Engineering lab "
                   "with this project and the revision selected.")
            return
        res = self.core.engineering_lab("compare", project_id=p["id"], revisions=wanted)
        if res.get("status") != "success":
            notify(self, "Could not compare", "warn", str(res.get("message", ""))[:240])
            return
        self.last_comparison = res["comparison"]
        self.detail.setHtml(comparison_html(res["comparison"])
                            + f"<p style='color:{T.TEXT_FAINT};'>Save it (Saved comparisons → Save last comparison) to cite it in a decision.</p>")

    def save_comparison(self) -> None:
        if not self.project:
            return
        cmp = self.last_comparison
        if not cmp or (cmp.get("project") or {}).get("id") != self.project["id"]:
            notify(self, "Compare first", "warn", "Compare two revisions (Revisions → Compare), then save the comparison.")
            return
        pid = self.project["id"]
        self._apply(lambda rev: self.store.save_comparison(pid, cmp, expected_rev=rev), "Comparison saved")

    def decide_proposal(self, accept: bool) -> None:
        it = self.lists["proposal"].currentItem()
        if not it or not self.project:
            notify(self, "Select a proposal", "warn", "Choose one in the list first.")
            return
        x = self._item("proposal", it.data(Qt.ItemDataRole.UserRole))
        if not x or x["status"] != "pending":
            notify(self, "Already decided", "warn", f"{x['id'] if x else ''} was {x['status'] if x else 'not found'}.")
            return
        pid = self.project["id"]
        if accept:
            self._apply(lambda rev: self.store.accept_proposal(pid, x["id"], expected_rev=rev),
                        f"{x['id']} accepted as a project {x['kind']}")
            return
        FormDialog("Reject proposal", "The proposal stays in the project history with your reason.",
                   [("reason", "Reason (optional)", "line", None)], {},
                   lambda v: self._apply(lambda rev: self.store.reject_proposal(pid, x["id"], str(v["reason"]), expected_rev=rev),
                                         f"{x['id']} rejected"), self).exec()

    def suggest_models(self) -> None:
        """Models from the catalogue that could judge the selected requirement (deterministic; nothing is run)."""
        from eng import EngError, advisor
        p = self.project
        if not p:
            return
        it = self.lists["requirement"].currentItem()
        req = self._item("requirement", it.data(Qt.ItemDataRole.UserRole)) if it else None
        if req is None:
            notify(self, "Select a requirement", "warn", "Choose the requirement to find models for.")
            return
        try:
            sugg = advisor.suggest_models(req["text"], req.get("acceptance"), limit=5)
        except EngError as err:
            notify(self, "No suggestion", "warn", str(err))
            return
        self.suggestion_req = req
        self.detail.setHtml(suggestions_html(req, sugg, self.P.describe_acceptance(req.get("acceptance"))))

    def _link(self, url) -> None:
        if url.scheme() == "lab" and self.open_in_lab and self.project:
            self.open_in_lab(url.path() or url.host(), self.project["id"], self.project.get("current_revision") or "", self.suggestion_req)

    def make_current(self) -> None:
        it = self.lists["revision"].currentItem()
        if not it or not self.project:
            return
        rid = it.data(Qt.ItemDataRole.UserRole)
        self._apply(lambda rev: self.store.update(self.project["id"], expected_rev=rev, current_revision=rid), f"{rid} is the current revision")

    def edit_selected(self, key: str) -> None:
        it = self.lists[key].currentItem()
        if not it:
            return
        x = self._item(key, it.data(Qt.ItemDataRole.UserRole))
        if x is None:
            return
        if key == "requirement":
            self.add_requirement(x)
        elif key == "proposal":
            return
        elif key in self.P.KINDS:
            self.add_item(key, x)

    def remove_selected(self, key: str) -> None:
        from eng import EngError
        it = self.lists[key].currentItem()
        if not it or not self.project:
            return
        rid = it.data(Qt.ItemDataRole.UserRole)
        pid = self.project["id"]
        try:
            if key == "link":
                self._apply(lambda rev: self.store.unlink_experiment(pid, rid, expected_rev=rev), f"{rid} unlinked")
            elif key == "comparison":
                self._apply(lambda rev: self.store.remove_comparison(pid, rid, expected_rev=rev), f"{rid} removed (kept in the history)")
            else:
                self._apply(lambda rev: self.store.remove(pid, key, rid, expected_rev=rev), f"{rid} removed (kept in the history)")
        except EngError as e:
            notify(self, "Not removed", "warn", str(e)[:200])

    def export(self) -> None:
        if not self.project:
            return
        res = self.core.engineering_lab("project_export", project_id=self.project["id"])
        if res.get("status") != "success":
            notify(self, "Could not export the project", "err", str(res.get("message", ""))[:200])
            return
        notify(self, "Project exported", "ok", os.path.dirname(res["files"]["md"]))
        QDesktopServices.openUrl(QUrl.fromLocalFile(res["files"]["md"]))

    def projects_for_picker(self) -> List[dict]:
        return self.store.list()["projects"]
