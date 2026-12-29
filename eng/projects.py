"""Engineering projects: the brief, requirements, constraints, decisions, revisions, risks and evidence of a piece of
engineering work, with links to the experiments and reports that support it.

This is not a Forge workspace folder (app/services/project_intel.py looks at code folders); it is a design record.
Experiments stay the authoritative numerical records: a project only *references* experiment ids. Linking never edits
an experiment file, and every number a project shows comes from a stored experiment record.

Storage: one JSON file per project, `<data>/engineering/projects/PRJ-YYYYmmdd-HHMMSS-xxxx.json`, written atomically
through state_io. Schema history (a record is never rewritten silently to a new schema):

    prometheus.eng_project/1   the first format (this file)

Safety rules, all enforced here (not in the UI):
    * every change is load → modify → save under a lock, and the record carries `rev`, a counter raised by each save;
      a caller that passes `expected_rev` gets a conflict error instead of overwriting a change it has not seen;
    * a file written by a newer Prometheus (a later schema) is read-only here;
    * an unreadable file is moved aside to `<name>.corrupt.<time>` (never overwritten) and listed as unreadable;
    * before a record is saved under a newer schema than the one on disk, the old file is copied to
      `<id>.v<old>.bak.json` (no migration exists yet; the rule is in place for the first one);
    * removing an item keeps its full content in the project history; projects are archived, not deleted.

Requirement assessment compares a requirement's measurable acceptance criterion with the stored outputs of the
experiments linked to it (converted with eng.units). It is computed on request and never written back as a fact.
"""
from __future__ import annotations

import datetime as _dt
import hashlib
import json
import math
import os
import re
import secrets
import shutil
import threading
import time
from typing import Any, Dict, List, Optional

from . import EngError

SCHEMA_PREFIX = "prometheus.eng_project/"
SCHEMA_VERSION = 1
SCHEMA = f"{SCHEMA_PREFIX}{SCHEMA_VERSION}"
EXPORT_SCHEMA = "prometheus.eng_project_export/1"
ID_RE = r"PRJ-[0-9]{8}-[0-9]{6}-[0-9a-f]{4}"

PROJECT_STATUSES = ("active", "on hold", "complete", "archived")
PRIORITIES = ("must", "should", "could")
REQUIREMENT_STATUSES = ("open", "waived", "withdrawn")
COMPARATORS = ("<=", "<", ">=", ">", "==", "within")
CONSTRAINT_KINDS = ("hard", "soft")
DECISION_STATUSES = ("proposed", "accepted", "rejected", "superseded")
RISK_LEVELS = ("low", "medium", "high")
RISK_STATUSES = ("open", "mitigated", "accepted", "closed")
EVIDENCE_KINDS = ("experiment", "test", "document", "review", "hardware")
# P4: what the assistant may propose. A proposal is not a project fact until a person accepts it (accept_proposal).
PROPOSAL_KINDS = ("requirement", "constraint", "assumption", "decision", "risk")
PROPOSAL_STATUSES = ("pending", "accepted", "rejected")
MACHINE_SOURCES = ("assistant",)   # sources that may propose but never confirm

# item kinds: list key in the record, id prefix
KINDS = {"requirement": ("requirements", "R"), "constraint": ("constraints", "C"), "assumption": ("assumptions", "A"),
         "decision": ("decisions", "D"), "revision": ("revisions", "V"), "risk": ("risks", "K"), "evidence": ("evidence", "E")}

_LOCKS: Dict[str, threading.Lock] = {}
_LOCKS_GUARD = threading.Lock()


def _now() -> str:
    return _dt.datetime.now().astimezone().isoformat(timespec="seconds")


def _text(v: Any, field: str, limit: int, required: bool = False) -> str:
    s = "" if v is None else str(v).strip()
    if required and not s:
        raise EngError(f"{field} is required")
    if len(s) > limit:
        raise EngError(f"{field} is too long (at most {limit} characters)")
    return s


def _choice(v: Any, field: str, choices: tuple) -> str:
    if v not in choices:
        raise EngError(f"{field} must be one of: {', '.join(map(str, choices))}")
    return v


def _texts(v: Any, field: str, limit: int = 500, most: int = 50) -> List[str]:
    if v is None:
        return []
    if isinstance(v, str):
        v = [x for x in v.splitlines()]
    if not isinstance(v, (list, tuple)):
        raise EngError(f"{field} must be a list of texts")
    out = [_text(x, field, limit) for x in v]
    out = [x for x in out if x]
    if len(out) > most:
        raise EngError(f"{field}: at most {most} entries")
    return out


def _number(v: Any, field: str) -> float:
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        raise EngError(f"{field} must be a finite number")
    return float(v)


def validate_acceptance(acc: Any) -> Optional[dict]:
    """A measurable acceptance criterion: an output of a model run, a comparison and a target with its unit.
    {"output": "apogee_m", "comparator": ">=", "target": 20000, "unit": "m", "tolerance": null, "model": "trajectory"}"""
    if acc in (None, {}, ""):
        return None
    if not isinstance(acc, dict):
        raise EngError("acceptance must be an object: output, comparator, target, unit (and tolerance for 'within')")
    from . import units as U
    out = _text(acc.get("output"), "acceptance output", 120, required=True)
    if not re.fullmatch(r"[A-Za-z0-9_]+(\.[A-Za-z0-9_]+|\[[0-9]+\])*", out):
        raise EngError("acceptance output must be an output name or path such as apogee_m or joints.shoulder.peak_torque_Nm")
    comp = _choice(acc.get("comparator"), "acceptance comparator", COMPARATORS)
    target = _number(acc.get("target"), "acceptance target")
    unit = _text(acc.get("unit") or "-", "acceptance unit", 40)
    try:
        U.parse(unit)
    except U.UnitError as e:
        raise EngError(f"acceptance unit: {e}") from None
    tol = acc.get("tolerance")
    if comp == "within":
        tol = _number(tol, "acceptance tolerance")
        if tol < 0:
            raise EngError("acceptance tolerance must not be negative")
    elif tol is not None:
        raise EngError("a tolerance is used only with 'within'")
    model = _text(acc.get("model"), "acceptance model", 80)
    if model:
        from .metadata import SPECS
        if model not in SPECS:
            raise EngError(f"unknown model '{model}'")
    return {"output": out, "comparator": comp, "target": target, "unit": unit, "tolerance": tol, "model": model or None}


def describe_acceptance(acc: Optional[dict]) -> str:
    if not acc:
        return ""
    unit = "" if acc["unit"] in ("-", "1") else f" {acc['unit']}"
    if acc["comparator"] == "within":
        crit = f"{acc['output']} = {acc['target']:g} ± {acc['tolerance']:g}{unit}"
    else:
        crit = f"{acc['output']} {acc['comparator']} {acc['target']:g}{unit}"
    return crit + (f" ({acc['model']})" if acc.get("model") else "")


def _schema_version(rec: dict) -> Optional[int]:
    s = rec.get("schema") if isinstance(rec, dict) else None
    if not isinstance(s, str) or not s.startswith(SCHEMA_PREFIX):
        return None
    try:
        return int(s[len(SCHEMA_PREFIX):])
    except ValueError:
        return None


class ProjectStore:
    def __init__(self, root: str):
        self.root = root   # created on the first save: reading and listing never write
        with _LOCKS_GUARD:
            self._lock = _LOCKS.setdefault(os.path.realpath(root), threading.Lock())

    # ------------------------------------------------------------------ files
    def _path(self, pid: str) -> str:
        if not re.fullmatch(ID_RE, str(pid or "")):
            raise EngError("not a valid project id")
        return os.path.join(self.root, pid + ".json")

    def _read(self, pid: str) -> dict:
        import state_io
        p = self._path(pid)
        if not os.path.exists(p):
            raise EngError(f"no project {pid}")
        try:
            rec = state_io.read_json_state(p)
        except json.JSONDecodeError:
            raise EngError(f"project {pid} could not be read; the file was moved aside (…{os.path.basename(p)}.corrupt.*) and nothing "
                           "was overwritten") from None
        except OSError as e:
            raise EngError(f"project {pid} could not be read: {e}") from None
        v = _schema_version(rec)
        if v is None or not isinstance(rec, dict) or rec.get("id") != pid:
            raise EngError(f"{os.path.basename(p)} is not an engineering project record; it was left unchanged")
        rec["read_only"] = v > SCHEMA_VERSION
        return rec

    def _write(self, rec: dict, expected_rev: Optional[int]) -> dict:
        """Save under the lock: refuse newer-schema files and stale writers; back up before a schema change."""
        import state_io
        p = self._path(rec["id"])
        on_disk = None
        if os.path.exists(p):
            on_disk = self._read(rec["id"])
            if on_disk.get("read_only"):
                raise EngError(f"project {rec['id']} was written by a newer Prometheus ({on_disk.get('schema')}); it is read-only here")
            if expected_rev is not None and on_disk.get("rev") != expected_rev:
                raise EngError(f"project {rec['id']} changed since it was opened (revision {on_disk.get('rev')}, not {expected_rev}); "
                               "reload it and make the change again", ) from None
            old_v = _schema_version(on_disk)
            if old_v is not None and old_v < SCHEMA_VERSION:
                bak = os.path.join(self.root, f"{rec['id']}.v{old_v}.bak.json")
                if not os.path.exists(bak):
                    shutil.copy2(p, bak)
        rec = {k: v for k, v in rec.items() if k != "read_only"}
        rec["schema"] = SCHEMA
        rec["rev"] = int((on_disk or {}).get("rev", 0)) + 1
        rec["updated_at"] = _now()
        os.makedirs(self.root, exist_ok=True)
        if not state_io.atomic_write_json(p, rec):
            raise EngError("could not write the project record")
        return rec

    def _change(self, pid: str, fn, action: str, source: str, expected_rev: Optional[int] = None, detail: Any = None) -> dict:
        with self._lock:
            rec = self._read(pid)
            if rec.get("read_only"):
                raise EngError(f"project {pid} was written by a newer Prometheus ({rec.get('schema')}); it is read-only here")
            if expected_rev is not None and rec.get("rev") != expected_rev:
                raise EngError(f"project {pid} changed since it was opened (revision {rec.get('rev')}, not {expected_rev}); "
                               "reload it and make the change again")
            result = fn(rec)
            rec.setdefault("history", []).append({"at": _now(), "action": action, "source": _text(source, "source", 40) or "unknown",
                                                  "detail": detail if detail is not None else result})
            return self._write(rec, rec.get("rev"))

    # ------------------------------------------------------------------ projects
    def create(self, title: str, brief: str = "", objectives: Any = None, source: str = "desktop") -> dict:
        title = _text(title, "title", 200, required=True)
        with self._lock:
            pid = f"PRJ-{time.strftime('%Y%m%d-%H%M%S')}-{secrets.token_hex(2)}"
            while os.path.exists(self._path(pid)):
                pid = f"PRJ-{time.strftime('%Y%m%d-%H%M%S')}-{secrets.token_hex(2)}"
            now = _now()
            rec = {"schema": SCHEMA, "id": pid, "rev": 0, "title": title, "status": "active", "brief": _text(brief, "brief", 5000),
                   "objectives": _texts(objectives, "objectives"), "requirements": [], "constraints": [], "assumptions": [],
                   "decisions": [], "revisions": [], "current_revision": None, "risks": [], "evidence": [],
                   "experiments": [], "reports": [], "counters": {}, "created_at": now,
                   "history": [{"at": now, "action": "created", "source": source, "detail": {"title": title}}]}
            return self._write(rec, None)

    def get(self, pid: str) -> dict:
        return self._read(pid)

    def list(self) -> Dict[str, List[dict]]:
        """{"projects": [summaries, newest first], "unreadable": [files that could not be read, never deleted]}"""
        out, bad = [], []
        names = os.listdir(self.root) if os.path.isdir(self.root) else []
        for name in sorted(names, reverse=True):
            path = os.path.join(self.root, name)
            if re.fullmatch(ID_RE + r"\.json", name):
                try:
                    with open(path, encoding="utf-8") as f:
                        r = json.load(f)
                    if _schema_version(r) is None:
                        raise ValueError("not a project record")
                    out.append({"id": r["id"], "title": r.get("title", ""), "status": r.get("status", ""), "rev": r.get("rev"),
                                "updated_at": r.get("updated_at"), "read_only": (_schema_version(r) or 0) > SCHEMA_VERSION,
                                "counts": {k: len(r.get(k) or []) for k in ("requirements", "decisions", "revisions", "experiments", "risks")}})
                except (OSError, ValueError, KeyError, TypeError):
                    bad.append({"file": name, "reason": "unreadable (left unchanged)"})
            elif re.fullmatch(ID_RE + r"\.json\.corrupt\.[0-9]+", name):
                bad.append({"file": name, "reason": "moved aside after a failed read"})
        return {"projects": out, "unreadable": bad}

    def update(self, pid: str, source: str = "desktop", expected_rev: Optional[int] = None, **fields) -> dict:
        allowed = {"title", "brief", "objectives", "status", "current_revision"}
        unknown = set(fields) - allowed
        if unknown:
            raise EngError(f"cannot change {', '.join(sorted(unknown))} here")

        def fn(rec):
            before = {k: rec.get(k) for k in fields}
            if "title" in fields:
                rec["title"] = _text(fields["title"], "title", 200, required=True)
            if "brief" in fields:
                rec["brief"] = _text(fields["brief"], "brief", 5000)
            if "objectives" in fields:
                rec["objectives"] = _texts(fields["objectives"], "objectives")
            if "status" in fields:
                rec["status"] = _choice(fields["status"], "status", PROJECT_STATUSES)
            if "current_revision" in fields:
                v = fields["current_revision"]
                if v is not None and not any(r["id"] == v for r in rec["revisions"]):
                    raise EngError(f"no revision {v} in this project")
                rec["current_revision"] = v
            return {"before": before, "after": {k: rec.get(k) for k in fields}}
        return self._change(pid, fn, "updated", source, expected_rev)

    # ------------------------------------------------------------------ items
    def _next_id(self, rec: dict, kind: str) -> str:
        key, prefix = KINDS[kind]
        n = int(rec.setdefault("counters", {}).get(kind, 0))
        n = max(n, *(int(i["id"][1:]) for i in rec[key] if re.fullmatch(prefix + r"[0-9]+", i.get("id", ""))), 0) + 1
        rec["counters"][kind] = n
        return f"{prefix}{n}"

    def _clean_item(self, kind: str, rec: dict, data: dict, old: Optional[dict] = None) -> dict:
        old = old or {}
        g = lambda k, d=None: data.get(k, old.get(k, d))  # noqa: E731
        if kind == "requirement":
            item = {"text": _text(g("text"), "requirement text", 1000, required=True),
                    "priority": _choice(g("priority", "must"), "priority", PRIORITIES),
                    "status": _choice(g("status", "open"), "status", REQUIREMENT_STATUSES),
                    "acceptance": validate_acceptance(g("acceptance")),
                    "acceptance_text": _text(g("acceptance_text"), "acceptance text", 1000),
                    "rationale": _text(g("rationale"), "rationale", 1000)}
            if not item["acceptance"] and not item["acceptance_text"]:
                raise EngError("a requirement needs an acceptance criterion: a measurable one (output, comparator, target, unit) "
                               "or at least a written one")
        elif kind == "constraint":
            item = {"text": _text(g("text"), "constraint", 1000, required=True), "kind": _choice(g("kind", "hard"), "kind", CONSTRAINT_KINDS)}
        elif kind == "assumption":
            item = {"text": _text(g("text"), "assumption", 1000, required=True), "source": _text(g("source"), "source", 300)}
        elif kind == "decision":
            item = {"title": _text(g("title"), "decision title", 200, required=True),
                    "decision": _text(g("decision"), "decision", 2000, required=True),
                    "rationale": _text(g("rationale"), "rationale", 3000, required=True),
                    "alternatives": _texts(g("alternatives"), "alternatives"),
                    "status": _choice(g("status", "proposed"), "status", DECISION_STATUSES),
                    "supersedes": g("supersedes") or None,
                    "requirements": self._refs(rec, "requirement", g("requirements")),
                    "experiments": self._exp_refs(rec, g("experiments")),
                    "comparisons": self._cmp_refs(rec, g("comparisons"))}
            if item["supersedes"] and not any(d["id"] == item["supersedes"] for d in rec["decisions"]):
                raise EngError(f"no decision {item['supersedes']} to supersede")
        elif kind == "revision":
            params = g("parameters", {})
            if not isinstance(params, dict):
                raise EngError("revision parameters must be an object (for example a model's inputs)")
            try:
                json.dumps(params, allow_nan=False)
            except (TypeError, ValueError):
                raise EngError("revision parameters must be plain JSON with finite numbers") from None
            parent = g("parent") or None
            if parent and not any(r["id"] == parent for r in rec["revisions"]):
                raise EngError(f"no revision {parent}")
            item = {"name": _text(g("name"), "revision name", 120, required=True), "description": _text(g("description"), "description", 2000),
                    "parameters": params, "parent": parent}
        elif kind == "risk":
            item = {"text": _text(g("text"), "risk", 1000, required=True),
                    "likelihood": _choice(g("likelihood", "medium"), "likelihood", RISK_LEVELS),
                    "impact": _choice(g("impact", "medium"), "impact", RISK_LEVELS),
                    "mitigation": _text(g("mitigation"), "mitigation", 1000),
                    "status": _choice(g("status", "open"), "status", RISK_STATUSES)}
        elif kind == "evidence":
            item = {"text": _text(g("text"), "evidence", 1000, required=True),
                    "kind": _choice(g("kind", "document"), "kind", EVIDENCE_KINDS),
                    "ref": _text(g("ref"), "reference", 500),
                    "supports": self._refs(rec, "requirement", g("supports"))}
            if item["kind"] == "hardware" and not item["ref"]:
                raise EngError("hardware evidence needs a reference to the measured data (a hardware experiment id or a file)")
        else:
            raise EngError(f"unknown item kind '{kind}'")
        return item

    def _refs(self, rec: dict, kind: str, ids: Any) -> List[str]:
        ids = [str(i) for i in (ids or [])]
        known = {i["id"] for i in rec[KINDS[kind][0]]}
        bad = [i for i in ids if i not in known]
        if bad:
            raise EngError(f"unknown {kind} {', '.join(bad)}")
        return list(dict.fromkeys(ids))

    def _exp_refs(self, rec: dict, ids: Any) -> List[str]:
        ids = [str(i) for i in (ids or [])]
        known = {e["id"] for e in rec["experiments"]}
        bad = [i for i in ids if i not in known]
        if bad:
            raise EngError(f"experiment {', '.join(bad)} is not linked to this project")
        return list(dict.fromkeys(ids))

    @staticmethod
    def _cmp_refs(rec: dict, ids: Any) -> List[str]:
        ids = [str(i) for i in (ids or [])]
        known = {c["id"] for c in rec.get("comparisons") or []}
        bad = [i for i in ids if i not in known]
        if bad:
            raise EngError(f"no saved comparison {', '.join(bad)} in this project")
        return list(dict.fromkeys(ids))

    def add(self, pid: str, kind: str, data: dict, source: str = "desktop", expected_rev: Optional[int] = None) -> dict:
        if kind not in KINDS:
            raise EngError(f"unknown item kind '{kind}'")
        if not isinstance(data, dict):
            raise EngError("item data must be an object")
        if str(source) in MACHINE_SOURCES:
            raise EngError("the assistant cannot add project facts directly; it can propose them (propose), and a person accepts them")

        def fn(rec):
            item = self._clean_item(kind, rec, data)
            item = {"id": self._next_id(rec, kind), **item, "created_at": _now()}
            rec[KINDS[kind][0]].append(item)
            if kind == "decision" and item["supersedes"] and item["status"] == "accepted":
                for d in rec["decisions"]:
                    if d["id"] == item["supersedes"]:
                        d["status"] = "superseded"
                        d["superseded_by"] = item["id"]
            if kind == "revision" and data.get("make_current", True):
                rec["current_revision"] = item["id"]
            return {"kind": kind, "item": item}
        return self._change(pid, fn, f"added {kind}", source, expected_rev)

    def edit(self, pid: str, kind: str, item_id: str, data: dict, source: str = "desktop", expected_rev: Optional[int] = None) -> dict:
        if kind not in KINDS:
            raise EngError(f"unknown item kind '{kind}'")

        def fn(rec):
            items = rec[KINDS[kind][0]]
            idx = next((i for i, x in enumerate(items) if x["id"] == item_id), None)
            if idx is None:
                raise EngError(f"no {kind} {item_id}")
            before = items[idx]
            item = self._clean_item(kind, rec, data, before)
            items[idx] = {**before, **item, "id": item_id, "edited_at": _now()}
            return {"kind": kind, "id": item_id, "before": before, "after": items[idx]}
        return self._change(pid, fn, f"edited {kind}", source, expected_rev)

    def remove(self, pid: str, kind: str, item_id: str, source: str = "desktop", expected_rev: Optional[int] = None) -> dict:
        """Remove an item; its full content stays in the project history (nothing is lost)."""
        if kind not in KINDS:
            raise EngError(f"unknown item kind '{kind}'")

        def fn(rec):
            items = rec[KINDS[kind][0]]
            item = next((x for x in items if x["id"] == item_id), None)
            if item is None:
                raise EngError(f"no {kind} {item_id}")
            refs = self._references(rec, kind, item_id)
            if refs:
                raise EngError(f"{item_id} is referenced by {', '.join(refs)}; remove or edit those first")
            items.remove(item)
            if kind == "revision" and rec.get("current_revision") == item_id:
                rec["current_revision"] = item.get("parent")
            return {"kind": kind, "removed": item}
        return self._change(pid, fn, f"removed {kind}", source, expected_rev)

    @staticmethod
    def _references(rec: dict, kind: str, item_id: str) -> List[str]:
        refs = []
        if kind == "requirement":
            refs += [d["id"] for d in rec["decisions"] if item_id in d.get("requirements", [])]
            refs += [e["id"] for e in rec["evidence"] if item_id in e.get("supports", [])]
            refs += [x["id"] for x in rec["experiments"] if item_id in x.get("requirements", [])]
        elif kind == "decision":
            refs += [d["id"] for d in rec["decisions"] if d.get("supersedes") == item_id]
        elif kind == "comparison":
            refs += [d["id"] for d in rec["decisions"] if item_id in (d.get("comparisons") or [])]
        elif kind == "revision":
            refs += [r["id"] for r in rec["revisions"] if r.get("parent") == item_id]
            refs += [x["id"] for x in rec["experiments"] if x.get("revision") == item_id]
        return refs

    # ------------------------------------------------------------------ proposals (P4): suggestions that need a person
    @staticmethod
    def _new_id(rec: dict, key: str, prefix: str) -> str:
        n = int(rec.setdefault("counters", {}).get(key, 0))
        n = max(n, *(int(i["id"][len(prefix):]) for i in rec.get(key) or [] if re.fullmatch(prefix + r"[0-9]+", i.get("id", ""))), 0) + 1
        rec["counters"][key] = n
        return f"{prefix}{n}"

    def propose(self, pid: str, kind: str, data: dict, rationale: str = "", source: str = "assistant",
                expected_rev: Optional[int] = None) -> dict:
        """Store a suggested item as a pending proposal. It is checked like the real item (so it can be accepted as is) but
        it is not a requirement, decision, ... of the project, is not assessed and is listed apart until a person accepts it."""
        if kind not in PROPOSAL_KINDS:
            raise EngError(f"only {', '.join(PROPOSAL_KINDS)} can be proposed")
        if not isinstance(data, dict):
            raise EngError("proposal data must be an object")
        why = _text(rationale, "rationale", 2000)

        def fn(rec):
            item = self._clean_item(kind, rec, data)
            if kind == "decision":
                item["status"] = "proposed"   # a proposed decision is never accepted by proposing it
            prop = {"id": self._new_id(rec, "proposals", "P"), "kind": kind, "data": item, "rationale": why,
                    "source": _text(source, "source", 40) or "unknown", "status": "pending", "created_at": _now()}
            rec.setdefault("proposals", []).append(prop)
            return {"proposal": prop}
        return self._change(pid, fn, f"proposed {kind}", source, expected_rev)

    def _decide(self, pid: str, prop_id: str, source: str, expected_rev: Optional[int], accept: bool,
                edits: Optional[dict] = None, reason: str = "") -> dict:
        if str(source) in MACHINE_SOURCES:
            raise EngError("a proposal must be accepted or rejected by a person, not by the assistant that made it")

        def fn(rec):
            prop = next((x for x in rec.get("proposals") or [] if x["id"] == prop_id), None)
            if prop is None:
                raise EngError(f"no proposal {prop_id}")
            if prop["status"] != "pending":
                raise EngError(f"proposal {prop_id} was already {prop['status']}")
            prop["decided_at"], prop["decided_by"] = _now(), _text(source, "source", 40)
            if not accept:
                prop["status"], prop["reason"] = "rejected", _text(reason, "reason", 1000)
                return {"rejected": prop_id, "proposal": prop}
            data = dict(prop["data"])
            if edits:
                if not isinstance(edits, dict):
                    raise EngError("edits must be an object")
                data.update(edits)
            item = self._clean_item(prop["kind"], rec, data)
            item = {"id": self._next_id(rec, prop["kind"]), **item, "created_at": _now(),
                    "origin": {"proposal": prop_id, "proposed_by": prop["source"], "accepted_by": prop["decided_by"],
                               "edited_before_accepting": bool(edits)}}
            rec[KINDS[prop["kind"]][0]].append(item)
            if prop["kind"] == "decision" and item.get("supersedes") and item["status"] == "accepted":
                for d in rec["decisions"]:
                    if d["id"] == item["supersedes"]:
                        d["status"], d["superseded_by"] = "superseded", item["id"]
            prop["status"], prop["item"] = "accepted", item["id"]
            return {"accepted": prop_id, "kind": prop["kind"], "item": item}
        return self._change(pid, fn, "accepted proposal" if accept else "rejected proposal", source, expected_rev)

    def accept_proposal(self, pid: str, prop_id: str, source: str = "desktop", expected_rev: Optional[int] = None,
                        edits: Optional[dict] = None) -> dict:
        return self._decide(pid, prop_id, source, expected_rev, True, edits=edits)

    def reject_proposal(self, pid: str, prop_id: str, reason: str = "", source: str = "desktop",
                        expected_rev: Optional[int] = None) -> dict:
        return self._decide(pid, prop_id, source, expected_rev, False, reason=reason)

    # ------------------------------------------------------------------ saved comparisons (P4): evidence for decisions
    def save_comparison(self, pid: str, comparison: dict, title: str = "", note: str = "", source: str = "desktop",
                        expected_rev: Optional[int] = None) -> dict:
        """Keep a comparison (eng.compare) in the project so a decision can cite it. What is stored is enough to recompute
        and verify it from the experiment records (basis, baseline) plus a summary; the numbers stay in the records."""
        if not isinstance(comparison, dict) or not comparison.get("basis") or not comparison.get("comparison_id"):
            raise EngError("not a comparison (eng.compare) result")
        if not str(comparison.get("schema", "")).startswith("prometheus.comparison/"):
            raise EngError("not a comparison (eng.compare) result")

        def fn(rec):
            linked = {x["id"] for x in rec["experiments"]}
            outside = [b["id"] for b in comparison["basis"] if b.get("id") not in linked]
            if outside:
                raise EngError(f"experiment {', '.join(outside)} is not linked to this project; link it before saving a comparison")
            for c in rec.get("comparisons") or []:
                if c["comparison_id"] == comparison["comparison_id"]:
                    return {"already_saved": c["id"]}
            label = _text(title, "title", 200) or " → ".join(f"{r['id']} {r.get('name') or ''}".strip()
                                                             for r in comparison.get("revisions") or []) or "comparison"
            entry = {"id": self._new_id(rec, "comparisons", "Q"), "title": label, "note": _text(note, "note", 1000),
                     "comparison_id": comparison["comparison_id"], "schema": comparison["schema"],
                     "baseline": int(comparison.get("baseline", 0)), "basis": comparison["basis"],
                     "revisions": comparison.get("revisions") or [], "comparable": bool(comparison.get("comparable")),
                     "notes": list(comparison.get("notes") or [])[:20],
                     "changed_inputs": list(comparison.get("changed_inputs") or [])[:50],
                     "changed_outputs": list(comparison.get("changed_outputs") or [])[:50], "saved_at": _now()}
            rec.setdefault("comparisons", []).append(entry)
            return {"saved": entry["id"], "comparison_id": entry["comparison_id"]}
        return self._change(pid, fn, "saved comparison", source, expected_rev)

    def remove_comparison(self, pid: str, cid: str, source: str = "desktop", expected_rev: Optional[int] = None) -> dict:
        def fn(rec):
            entry = next((c for c in rec.get("comparisons") or [] if c["id"] == cid), None)
            if entry is None:
                raise EngError(f"no saved comparison {cid}")
            refs = self._references(rec, "comparison", cid)
            if refs:
                raise EngError(f"{cid} is cited by {', '.join(refs)}; edit those decisions first")
            rec["comparisons"].remove(entry)
            return {"removed": entry}
        return self._change(pid, fn, "removed comparison", source, expected_rev)

    # ------------------------------------------------------------------ links
    def link_experiment(self, pid: str, experiments, eid: str, revision: Optional[str] = None, requirements: Any = None,
                        note: str = "", source: str = "desktop", expected_rev: Optional[int] = None) -> dict:
        """Link an experiment (read from `experiments`, an ExperimentStore) to the project. The experiment file is not changed;
        a snapshot of its provenance at link time is kept so a later change to the record can be seen."""
        exp = experiments.get(eid)

        def fn(rec):
            if revision is not None and not any(r["id"] == revision for r in rec["revisions"]):
                raise EngError(f"no revision {revision} in this project")
            reqs = self._refs(rec, "requirement", requirements)
            snap = {"title": exp.get("title"), "model": exp.get("model"), "model_version": exp.get("model_version")
                    or ((exp.get("software") or {}).get("eng_model_version")), "input_hash": exp.get("input_hash"),
                    "validation_status": exp.get("validation_status"), "created_at": exp.get("created_at"),
                    "record_sha256": _file_sha256(experiments._path(eid))}
            existing = next((x for x in rec["experiments"] if x["id"] == eid), None)
            link = {"id": eid, "revision": revision, "requirements": reqs, "note": _text(note, "note", 1000), "linked_at": _now(), "snapshot": snap}
            if existing:
                rec["experiments"][rec["experiments"].index(existing)] = link
                return {"relinked": eid, "before": existing, "after": link}
            rec["experiments"].append(link)
            return {"linked": eid, "revision": revision, "requirements": reqs}
        return self._change(pid, fn, "linked experiment", source, expected_rev)

    def unlink_experiment(self, pid: str, eid: str, source: str = "desktop", expected_rev: Optional[int] = None) -> dict:
        def fn(rec):
            link = next((x for x in rec["experiments"] if x["id"] == eid), None)
            if link is None:
                raise EngError(f"experiment {eid} is not linked to this project")
            users = [d["id"] for d in rec["decisions"] if eid in d.get("experiments", [])]
            if users:
                raise EngError(f"{eid} is cited by {', '.join(users)}; edit those decisions first")
            rec["experiments"].remove(link)
            return {"unlinked": link}
        return self._change(pid, fn, "unlinked experiment", source, expected_rev)

    def link_report(self, pid: str, path: str, eng_dir: str, experiment: Optional[str] = None, source: str = "desktop",
                    expected_rev: Optional[int] = None) -> dict:
        """Link a report file inside the engineering data folder (stored relative to it)."""
        real, base = os.path.realpath(path), os.path.realpath(eng_dir)
        if not real.startswith(base + os.sep) or not os.path.isfile(real):
            raise EngError("a linked report must be an existing file in the engineering data folder")
        rel = os.path.relpath(real, base).replace(os.sep, "/")

        def fn(rec):
            if experiment is not None and not any(x["id"] == experiment for x in rec["experiments"]):
                raise EngError(f"experiment {experiment} is not linked to this project")
            if any(r["path"] == rel for r in rec["reports"]):
                return {"already_linked": rel}
            rec["reports"].append({"path": rel, "experiment": experiment, "sha256": _file_sha256(real), "linked_at": _now()})
            return {"linked_report": rel}
        return self._change(pid, fn, "linked report", source, expected_rev)


def _file_sha256(path: str) -> Optional[str]:
    try:
        with open(path, "rb") as f:
            return hashlib.sha256(f.read()).hexdigest()
    except OSError:
        return None


# ---------------------------------------------------------------------- assessment (read only, from stored records)
def _at_path(d: Any, path: str):
    for part in re.findall(r"[A-Za-z0-9_]+|\[[0-9]+\]", path):
        if part.startswith("["):
            i = int(part[1:-1])
            if not isinstance(d, list) or i >= len(d):
                return None, False
            d = d[i]
        else:
            if not isinstance(d, dict) or part not in d:
                return None, False
            d = d[part]
    return d, True


def _output_unit(exp: dict, path: str):
    """The unit of a stored output: from the record (schema /2), else from the model's metadata, said so."""
    top = re.match(r"[A-Za-z0-9_]+", path).group(0)
    rec_units = ((exp.get("units") or {}).get("outputs") or {})
    if top in rec_units and "." not in path and "[" not in path:
        return rec_units[top], "record"
    from .metadata import SPECS
    spec = SPECS.get(exp.get("model") or "")
    out = next((o for o in (spec.outputs if spec else ()) if o.name == top), None)
    if out and out.unit and "." not in path and "[" not in path:
        return out.unit, "model metadata (the record has no output units)"
    return None, None


def _compare(v: float, acc: dict) -> bool:
    t, c = acc["target"], acc["comparator"]
    return {"<=": v <= t, "<": v < t, ">=": v >= t, ">": v > t, "==": math.isclose(v, t, rel_tol=1e-9, abs_tol=1e-12),
            "within": abs(v - t) <= (acc.get("tolerance") or 0.0)}[c]


def assess(project: dict, experiments) -> List[dict]:
    """For each requirement: met / not met / no evidence / inconclusive, from the stored outputs of the experiments linked to
    it. Numbers come from experiment records only; units are converted with eng.units. Nothing is written."""
    from . import units as U
    rank = {"hardware tested": 4, "analytically verified": 3, "numerically verified": 2, "simulation tested": 1, "awaiting physical validation": 0}
    current = project.get("current_revision")
    out = []
    for r in project.get("requirements", []):
        row = {"id": r["id"], "text": r["text"], "priority": r.get("priority"), "criterion": describe_acceptance(r.get("acceptance"))
               or r.get("acceptance_text", ""), "measurable": bool(r.get("acceptance")), "evidence": [], "notes": []}
        if r.get("status") in ("waived", "withdrawn"):
            row["verdict"] = r["status"]
            out.append(row)
            continue
        links = [x for x in project.get("experiments", []) if r["id"] in x.get("requirements", [])]
        docs = [e for e in project.get("evidence", []) if r["id"] in e.get("supports", [])]
        row["other_evidence"] = [{"id": e["id"], "kind": e["kind"], "text": e["text"], "ref": e["ref"]} for e in docs]
        acc = r.get("acceptance")
        for link in links:
            ev = {"experiment": link["id"], "revision": link.get("revision")}
            try:
                exp = experiments.get(link["id"])
            except EngError as e:
                ev.update(result="missing", detail=str(e))
                row["evidence"].append(ev)
                continue
            ev.update(model=exp.get("model"), model_version=exp.get("model_version") or (exp.get("software") or {}).get("eng_model_version"),
                      validation_status=exp.get("validation_status"))
            if (link.get("snapshot") or {}).get("record_sha256") not in (None, _file_sha256(experiments._path(link["id"]))):
                ev["changed_since_linked"] = True
            if not acc:
                ev.update(result="not measurable", detail="the requirement has only a written criterion")
                row["evidence"].append(ev)
                continue
            if acc.get("model") and exp.get("model") != acc["model"]:
                ev.update(result="inconclusive", detail=f"the criterion is for model {acc['model']}, this run is {exp.get('model')}")
                row["evidence"].append(ev)
                continue
            raw, found = _at_path(exp.get("outputs") or {}, acc["output"])
            if not found:
                ev.update(result="inconclusive", detail=f"the run stored no output {acc['output']}")
            elif isinstance(raw, bool) or not isinstance(raw, (int, float)) or not math.isfinite(raw):
                ev.update(result="inconclusive", value=raw, detail=f"{acc['output']} is not a finite number ({raw!r})")
            else:
                unit, unit_src = _output_unit(exp, acc["output"])
                if unit is None:
                    ev.update(result="inconclusive", value=raw, detail=f"no unit is known for {acc['output']}")
                else:
                    try:
                        v = U.convert(float(raw), unit, acc["unit"]) if unit not in ("-", "1") or acc["unit"] not in ("-", "1") else float(raw)
                    except U.UnitError as e:
                        ev.update(result="inconclusive", value=raw, unit=unit, detail=f"cannot compare: {e}")
                    else:
                        ev.update(result="met" if _compare(v, acc) else "not met", value=raw, unit=unit, value_in_criterion_unit=v)
                        if unit_src != "record":
                            ev["unit_source"] = unit_src
            if current and link.get("revision") and link["revision"] != current:
                ev["earlier_revision"] = True
            row["evidence"].append(ev)
        results = [e["result"] for e in row["evidence"]]
        if "not met" in results:
            row["verdict"] = "not met"
        elif "met" in results and all(x in ("met", "not measurable") for x in results):
            row["verdict"] = "met"
            best = max((rank.get(e.get("validation_status"), 0) for e in row["evidence"] if e["result"] == "met"), default=0)
            row["strongest_validation"] = next(k for k, v in rank.items() if v == best)
            if best < 4:
                row["notes"].append("met by model results, not by a physical measurement")
        elif results and any(x in ("inconclusive", "missing") for x in results):
            row["verdict"] = "inconclusive"
        else:
            row["verdict"] = "no evidence" if not docs else "written evidence only"
        if any(e.get("earlier_revision") for e in row["evidence"]):
            row["notes"].append(f"some evidence is from a revision other than the current one ({current})")
        if any(e.get("changed_since_linked") for e in row["evidence"]):
            row["notes"].append("an experiment record changed after it was linked")
        out.append(row)
    return out


def status_summary(project: dict, assessment: List[dict], experiments: List[dict]) -> dict:
    """What is happening with a project, from its own record only: the current revision, requirement verdicts, open risks,
    pending proposals and the latest linked experiment. `spoken` is two or three plain sentences for a voice reply. Nothing
    is computed or run; "met" here means met by stored results, and the summary says when no physical test backs it."""
    verdicts: Dict[str, int] = {}
    for row in assessment:
        verdicts[row.get("verdict", "no evidence")] = verdicts.get(row.get("verdict", "no evidence"), 0) + 1
    active = [r for r in assessment if r.get("verdict") not in ("waived", "withdrawn")]
    met = [r for r in active if r.get("verdict") == "met"]
    not_met = [r for r in active if r.get("verdict") == "not met"]
    hw_met = [r for r in met if r.get("strongest_validation") == "hardware tested"]
    open_risks = [k for k in project.get("risks", []) if k.get("status") == "open"]
    pending = [p for p in project.get("proposals", []) if p.get("status") == "pending"]
    linked = {x.get("id"): x for x in project.get("experiments", [])}
    latest = None
    for e in experiments:                       # newest first, as ExperimentStore.list returns them
        if e.get("id") in linked:
            latest = {"id": e["id"], "title": e.get("title") or e.get("model") or e["id"], "model": e.get("model"),
                      "validation_status": e.get("validation_status"), "created_at": e.get("created_at"),
                      "revision": linked[e["id"]].get("revision")}
            break
    rev = project.get("current_revision")
    title = project.get("title") or project.get("id", "the project")
    lines = [f"{title}" + (f", revision {rev}" if rev else "") + (f": {len(met)} of {len(active)} requirements met"
                                                                  if active else ": no requirements recorded yet") + "."]
    if not_met:
        lines.append("Not met: " + "; ".join(f"{r['id']} {str(r.get('text', ''))[:60]}" for r in not_met[:2])
                     + (f" and {len(not_met) - 2} more" if len(not_met) > 2 else "") + ".")
    if latest:
        lines.append(f"Latest experiment: {latest['title']}" + (f" on {latest['revision']}" if latest.get("revision") else "")
                     + (f" ({latest['validation_status']})" if latest.get("validation_status") else "") + ".")
    if met and not hw_met:
        lines.append("Those results are from models, not physical tests.")
    extras = []
    if open_risks:
        extras.append(f"{len(open_risks)} open risk{'s' if len(open_risks) != 1 else ''}")
    if pending:
        extras.append(f"{len(pending)} proposal{'s' if len(pending) != 1 else ''} waiting for you")
    if extras:
        lines.append(" and ".join(extras).capitalize() + ".")
    return {"project_id": project.get("id"), "title": title, "current_revision": rev,
            "revisions": [v.get("id") for v in project.get("revisions", [])], "requirements": len(active), "met": len(met),
            "not_met": [{"id": r["id"], "text": r.get("text", "")} for r in not_met], "verdicts": verdicts,
            "met_by_hardware_test": len(hw_met), "open_risks": len(open_risks), "pending_proposals": len(pending),
            "latest_experiment": latest, "all_met": bool(active) and len(met) == len(active), "spoken": " ".join(lines)}


# ---------------------------------------------------------------------- export
def export(project: dict, experiments, outdir: str, eng_dir: Optional[str] = None) -> Dict[str, str]:
    """Write a self-contained export: `<id>-export.json` (project, assessment, full linked experiment records with their file
    hashes, linked reports) and `<id>-export.md` (a readable record), plus the experiments' attached data tables."""
    import state_io
    from . import MODEL_VERSION
    from .experiments import _software
    os.makedirs(outdir, exist_ok=True)
    pid = project["id"]
    recs, missing = {}, []
    for link in project.get("experiments", []):
        try:
            recs[link["id"]] = {"record": experiments.get(link["id"]), "file_sha256": _file_sha256(experiments._path(link["id"]))}
        except EngError as e:
            missing.append({"id": link["id"], "error": str(e)})
    data_dir = os.path.join(outdir, f"{pid}-data")
    copied = []
    for eid, r in recs.items():
        for fname in r["record"].get("data_files") or []:
            src = os.path.join(experiments.root, fname)
            if os.path.isfile(src) and re.fullmatch(r"[A-Za-z0-9_.-]+", fname):
                os.makedirs(data_dir, exist_ok=True)
                shutil.copy2(src, os.path.join(data_dir, fname))
                copied.append(fname)
    reports = []
    for rp in project.get("reports", []):
        full = os.path.join(eng_dir, rp["path"]) if eng_dir else None
        reports.append({**rp, "exists": bool(full and os.path.isfile(full)), "sha256_now": _file_sha256(full) if full else None})
    assessment = assess(project, experiments)
    comparisons = verify_comparisons(project, experiments)
    bundle = {"schema": EXPORT_SCHEMA, "exported_at": _now(), "software": {**_software(), "eng_model_version": MODEL_VERSION},
              "project": {k: v for k, v in project.items() if k != "read_only"}, "assessment": assessment,
              "experiments": recs, "missing_experiments": missing, "reports": reports, "data_files": copied,
              "comparisons": comparisons}
    jpath = os.path.join(outdir, f"{pid}-export.json")
    if not state_io.atomic_write_json(jpath, bundle):
        raise EngError("could not write the export")
    mpath = os.path.join(outdir, f"{pid}-export.md")
    if not state_io.atomic_write_text(mpath, markdown(project, assessment, recs, missing, reports, comparisons)):
        raise EngError("could not write the export")
    return {"json": jpath, "md": mpath, "folder": outdir}


def _md(s: Any) -> str:
    return str(s if s is not None else "").replace("|", "\\|").replace("\n", " ")


def verify_comparisons(project: dict, experiments) -> List[dict]:
    """Each saved comparison checked against the stored runs it was computed from (eng.compare.verify)."""
    from . import compare
    out = []
    for c in project.get("comparisons") or []:
        try:
            v = compare.verify({"basis": c["basis"], "baseline": c.get("baseline", 0)}, experiments)
        except EngError as e:
            v = {"reproduced": False, "message": str(e)}
        out.append({"id": c["id"], "comparison_id": c["comparison_id"], **v})
    return out


def _fmt_num(v: Any) -> str:
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return str(v)
    return f"{v:.6g}"


def markdown(project: dict, assessment: List[dict], recs: dict, missing: List[dict], reports: List[dict],
             comparisons: Optional[List[dict]] = None) -> str:
    p = project
    L = [f"# {p['title']}", "", f"Engineering project `{p['id']}` · status {p.get('status')} · record revision {p.get('rev')} · "
         f"exported {_now()}", "", "Numbers in this export come from stored experiment records (model runs), not from measurements, "
         "unless an experiment is a hardware experiment with measured data attached.", "",
         "**How to read this report.** Every number comes from executing a registered model; each is shown with its unit, the "
         "model version and validation class that produced it, and the assumptions it rests on. Text suggested by the assistant "
         "is never mixed in: it appears only under *Assistant proposals (not project facts)*, and items a person accepted from "
         "a proposal are marked *(from proposal P…)*.", ""]
    if p.get("brief"):
        L += ["## Brief", "", p["brief"], ""]
    if p.get("objectives"):
        L += ["## Objectives", ""] + [f"* {o}" for o in p["objectives"]] + [""]
    verdicts = {a["id"]: a for a in assessment}
    L += ["## Requirements", ""]
    if p.get("requirements"):
        L += ["| Id | Requirement | Priority | Acceptance criterion | Assessment |", "|---|---|---|---|---|"]
        for r in p["requirements"]:
            a = verdicts.get(r["id"], {})
            crit = describe_acceptance(r.get("acceptance")) or r.get("acceptance_text", "")
            verdict = a.get("verdict", "")
            if a.get("strongest_validation"):
                verdict += f" ({a['strongest_validation']})"
            mark = f" *(from proposal {r['origin']['proposal']})*" if r.get("origin") else ""
            L.append(f"| {r['id']} | {_md(r['text'])}{mark} | {r.get('priority')} | {_md(crit)} | {_md(verdict)} |")
        L.append("")
        for a in assessment:
            for ev in a["evidence"]:
                val = f"{ev['value']:g} {ev.get('unit', '')}".strip() if isinstance(ev.get("value"), (int, float)) else ev.get("detail", "")
                L.append(f"* {a['id']} ← `{ev['experiment']}`: {ev['result']}, {val}" + (f" [{ev.get('validation_status')}]" if ev.get("validation_status") else "")
                         + (" (earlier revision)" if ev.get("earlier_revision") else "") + (" (record changed since linked)" if ev.get("changed_since_linked") else ""))
            for n in a.get("notes", []):
                L.append(f"* {a['id']}: {n}")
        L.append("")
    else:
        L += ["None recorded.", ""]
    for title, key, fmt in (("Constraints", "constraints", lambda c: f"* {c['id']} ({c['kind']}): {c['text']}"),
                            ("Assumptions", "assumptions", lambda a: f"* {a['id']}: {a['text']}" + (f" (source: {a['source']})" if a.get("source") else ""))):
        L += [f"## {title}", ""] + ([fmt(x) for x in p.get(key, [])] or ["None recorded."]) + [""]
    L += ["## Decisions", ""]
    for d in p.get("decisions", []) or []:
        mark = f" *(from proposal {d['origin']['proposal']})*" if d.get("origin") else ""
        L += [f"### {d['id']} — {d['title']} ({d['status']}){mark}", "", f"**Decision:** {d['decision']}", "", f"**Rationale:** {d['rationale']}", ""]
        if d.get("alternatives"):
            L += ["Alternatives considered: " + "; ".join(d["alternatives"]), ""]
        refs = [f"supersedes {d['supersedes']}"] if d.get("supersedes") else []
        refs += [f"requirements {', '.join(d['requirements'])}"] if d.get("requirements") else []
        refs += [f"experiments {', '.join(d['experiments'])}"] if d.get("experiments") else []
        cver = {c["id"]: c for c in comparisons or []}
        refs += [f"comparison {c}" + (" (reproduced from the stored runs)" if cver.get(c, {}).get("reproduced") else
                                      " (NOT reproduced: the stored runs changed)" if c in cver else "")
                 for c in d.get("comparisons") or []]
        if refs:
            L += ["Links: " + "; ".join(refs), ""]
    if not p.get("decisions"):
        L += ["None recorded.", ""]
    L += ["## Revisions", ""]
    for r in p.get("revisions", []) or []:
        cur = " (current)" if r["id"] == p.get("current_revision") else ""
        runs = [x["id"] for x in p.get("experiments", []) if x.get("revision") == r["id"]]
        L += [f"* **{r['id']} {r['name']}**{cur}" + (f", from {r['parent']}" if r.get("parent") else "") + (f": {r['description']}" if r.get("description") else "")
              + (f" · parameters `{json.dumps(r['parameters'], sort_keys=True)}`" if r.get("parameters") else "") + (f" · runs {', '.join(runs)}" if runs else "")]
    if not p.get("revisions"):
        L += ["None recorded."]
    L += ["", "## Linked experiments and provenance", ""]
    if recs or missing:
        L += ["| Experiment | Title | Model (version) | Revision | Validation | Input hash | Software | Warnings |", "|---|---|---|---|---|---|---|---|"]
        for link in p.get("experiments", []):
            r = (recs.get(link["id"]) or {}).get("record")
            if r is None:
                L.append(f"| `{link['id']}` | **missing** | | {link.get('revision') or ''} | | | | |")
                continue
            sw = r.get("software") or {}
            ver = r.get("model_version") or sw.get("eng_model_version")
            L.append(f"| `{r['id']}` | {_md(r.get('title'))} | {r.get('model')} ({ver}) | {link.get('revision') or ''} | {r.get('validation_status')} | "
                     f"`{(r.get('input_hash') or '')[:12]}` | Prometheus {sw.get('prometheus_version', '?')}" + (f", git {sw['git_commit']}" if sw.get("git_commit") else "")
                     + f" | {len(r.get('warnings') or [])} |")
        L += ["", "Full records (inputs, units, outputs, diagnostics) are in the JSON export."]
    else:
        L += ["None linked."]
    L += ["", "## Results by experiment", "",
          "Outputs as stored by the model run (first 12 numeric values), with the unit recorded for each."]
    for link in p.get("experiments", []):
        r = (recs.get(link["id"]) or {}).get("record")
        if r is None:
            continue
        sw = r.get("software") or {}
        units = (r.get("units") or {}).get("outputs") or {}
        L += ["", f"### `{r['id']}` — {_md(r.get('title'))}", "",
              f"{r.get('model')} v{r.get('model_version') or sw.get('eng_model_version', '?')} · {r.get('validation_status')}"
              + (f" · revision {link['revision']}" if link.get("revision") else "")]
        nums = [(k, v) for k, v in (r.get("outputs") or {}).items() if isinstance(v, (int, float)) and not isinstance(v, bool)][:12]
        if nums:
            L += ["", "| Output | Value | Unit |", "|---|---|---|"]
            L += [f"| {k} | {_fmt_num(v)} | {units.get(k) or ''} |" for k, v in nums]
        if r.get("assumptions"):
            L += ["", "Assumptions: " + "; ".join(_md(a) for a in r["assumptions"][:10])]
        if r.get("warnings"):
            L += ["", f"Warnings ({len(r['warnings'])}): " + "; ".join(_md(w) for w in r["warnings"][:5])]
    L += ["", "## Saved comparisons", ""]
    cver = {c["id"]: c for c in comparisons or []}
    for c in p.get("comparisons") or []:
        v = cver.get(c["id"], {})
        runs = ", ".join(f"`{b['id']}` ({b.get('model')} v{b.get('model_version')})" for b in c["basis"])
        L += [f"* **{c['id']} {c['title']}** · `{c['comparison_id'][:12]}` · runs {runs} · "
              + ("like for like" if c.get("comparable") else "not like for like")
              + (f" · inputs changed: {', '.join(c['changed_inputs'][:8])}" if c.get("changed_inputs") else "")
              + (f" · outputs changed: {len(c.get('changed_outputs') or [])}")
              + (" · reproduced from the stored runs" if v.get("reproduced") else f" · NOT reproduced ({v.get('message', 'not checked')})" if v else "")]
        L += [f"  * note: {n}" for n in c.get("notes") or []]
    if not p.get("comparisons"):
        L += ["None saved."]
    L += ["", "## Assistant proposals (not project facts)", "",
          "Suggestions made by the assistant. They are not requirements, decisions or other facts of this project unless a person "
          "accepted them; accepted ones are listed with the item they became."]
    props = p.get("proposals") or []
    for x in props:
        d = x.get("data") or {}
        head = d.get("text") or d.get("title") or ""
        state = {"accepted": f"accepted as {x.get('item')}", "rejected": "rejected" + (f": {x['reason']}" if x.get("reason") else "")}.get(x["status"], "pending")
        L += [f"* {x['id']} ({x['kind']}, {state}, by {x.get('source')}): {_md(head)}" + (f" — why: {_md(x['rationale'])}" if x.get("rationale") else "")]
    if not props:
        L += ["", "None."]
    L += ["", "## Reports", ""] + ([f"* `{r['path']}`" + ("" if r.get("exists") else " (missing)") for r in reports] or ["None linked."])
    L += ["", "## Risks", ""]
    L += [f"* {k['id']} ({k['likelihood']} likelihood, {k['impact']} impact, {k['status']}): {k['text']}" + (f" Mitigation: {k['mitigation']}" if k.get("mitigation") else "")
          for k in p.get("risks", [])] or ["None recorded."]
    L += ["", "## Validation evidence", ""]
    L += [f"* {e['id']} ({e['kind']}): {e['text']}" + (f" — {e['ref']}" if e.get("ref") else "") + (f" · supports {', '.join(e['supports'])}" if e.get("supports") else "")
          for e in p.get("evidence", [])] or ["None recorded."]
    L += ["", "## History", ""] + [f"* {h['at']} · {h['action']} · {h.get('source')}" for h in p.get("history", [])]
    return "\n".join(L) + "\n"
