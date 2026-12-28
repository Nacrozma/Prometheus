"""Upgrade gate: prove that real user data written by the PREVIOUS published release survives an
upgrade to this build.

The installer CI (.github/workflows/prometheus-desktop.yml) installs the previous release's real
installer, then runs this file through that release's own Prometheus.exe (its child-Python mode,
`Prometheus.exe -I upgrade_gate.py ...`), so the data is written by the old release's own code into
the real per-user data folder. After the upgrade the same file runs through the NEW Prometheus.exe,
which reads everything back with the new code.

    seed   MANIFEST           old exe: write realistic data, record what was written and file hashes
    files  MANIFEST REPORT    any Python: every seeded file is byte-identical (the installer touched nothing)
    verify MANIFEST REPORT    new exe: the new code reads every seeded item back with the same content
    kept   MANIFEST REPORT    any Python, after uninstall: the seeded files are still there, unchanged

Only APIs present in every release since 2.6.0 are used (the oldest this gate upgrades from), so the
same file works on both sides. Engineering projects (eng/projects.py) are newer: they are seeded only when the
seeding release has them, and verify always checks that the new code opens the data folder's project store
(empty when an older release seeded it) without reporting or creating anything. Each step writes a JSON report and exits non-zero on any failure,
because a windowed executable has no console to print to.
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
import traceback

# What the gate writes. Text is distinctive so a match cannot be a coincidence.
FACTS = [
    ("The operator's bench power supply is limited to 3 A on the arm rail.", "fact"),
    ("The operator prefers SI units with engineering notation in reports.", "preference"),
    ("Upgrade-gate fact to be archived: the old test rig used a 9 V battery.", "fact"),
]
CONVERSATION = [
    {"role": "user", "content": "Upgrade gate: what preload does an M10 8.8 bolt take?"},
    {"role": "assistant", "content": "Upgrade gate reply: about 75 % of proof load, roughly 34 kN for M10 8.8."},
]
SESSION_HISTORY = [
    {"role": "user", "content": "Upgrade gate terminal session: plan the nozzle test."},
    {"role": "assistant", "content": "Upgrade gate terminal reply: start at expansion ratio 8."},
]
EXPERIMENTS = [
    ("bolted_joint", {"d": 0.010, "pitch": 0.0015, "grip": 0.02, "load_per_bolt": 5000, "property_class": "8.8"}),
    ("expansion_fan", {"M1": 2.0, "turn_deg": 10, "gamma": 1.4}),
    ("standard_atmosphere_1976", {"altitude_m": 11000}),   # its outputs grew in model 1.1.0: old records must still reproduce
]
TABLE_ROWS = [{"t_s": 0.0, "force_N": 0.0}, {"t_s": 0.5, "force_N": 4980.5}, {"t_s": 1.0, "force_N": 5001.25}]
REMINDER = "Upgrade gate reminder: recalibrate the load cell"
SETTINGS = {"first_run_done": True, "reduced_motion": True, "orbit_silence": 1.7, "home_hidden": ["upgrade-gate"]}


def _sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(65536), b""):
            h.update(block)
    return h.hexdigest()


def _write(path: str, data: dict) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, default=str)


def _open_like_the_app():
    """Resolve the data folder exactly as the desktop app does, then import the core."""
    if not getattr(sys, "frozen", False):  # from a source checkout (local runs of this gate)
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        if root not in sys.path:
            sys.path.insert(0, root)
    from app import bootstrap
    from app.platform import current
    from app.settings import DesktopSettings

    platform = current()
    first = bootstrap.resolve_paths(platform)
    paths = bootstrap.resolve_paths(platform, DesktopSettings(first.data_dir).get("workspace"))
    bootstrap.apply(paths)
    import prometheus as p  # after apply(): the core reads PROMETHEUS_HOME at import

    return p, paths


def _version() -> str:
    try:
        from app import __version__

        return __version__
    except Exception:
        return "unknown"


def seed(manifest_path: str) -> dict:
    p, paths = _open_like_the_app()
    from app.services.conversations import ConversationStore
    from app.settings import DesktopSettings

    data = paths.data_dir
    m: dict = {"seeded_by_version": _version(), "data_dir": data, "facts": [], "experiments": []}

    # Memory through the desktop's own owner actions (add, confirm, forget), as the Memory page does.
    from app.services.core import Core
    from app.services.memory_ops import MemoryOps

    ops = MemoryOps(Core())
    for text, kind in FACTS:
        if ops.add(text, kind=kind).get("status") != "success":
            raise RuntimeError(f"could not add the fact {text!r}")
        fact = next(f for f in p.memory_graph.list_facts(limit=10000) if f.get("text") == text)
        m["facts"].append({"id": fact["id"], "text": text, "kind": kind})
    if ops.confirm(m["facts"][0]["id"]).get("status") != "success":
        raise RuntimeError("could not confirm the seeded fact")
    m["facts"][0]["confirmed"] = True
    forgotten = m["facts"][-1]
    if ops.forget(forgotten["id"]).get("status") != "success":
        raise RuntimeError("could not forget the seeded fact")
    forgotten["archived"] = True

    store = ConversationStore(data)
    conv = store.create(messages=[dict(x) for x in CONVERSATION], title="Upgrade gate conversation")
    m["conversation"] = {"id": conv["id"], "title": conv.get("title"), "messages": CONVERSATION}

    sess = p.new_session_record("Upgrade gate session")
    sess["history"] = [dict(x) for x in SESSION_HISTORY]
    if not p.save_session_record(sess):
        raise RuntimeError("could not save the terminal session")
    m["session"] = {"id": sess["id"], "history": SESSION_HISTORY}

    for model, params in EXPERIMENTS:  # through the tool dispatcher, as the app does (audited)
        out = p.dispatch_tool("engineering_lab", {"action": "run", "model": model, "params": params, "record": True,
                                                  "title": f"Upgrade gate {model}"})
        if out.get("status") != "success":
            raise RuntimeError(f"experiment {model} failed: {out}")
        m["experiments"].append({"id": out["experiment_id"], "model": model, "inputs": params, "outputs": out["results"]})
    from eng.experiments import ExperimentStore

    exp_dir = os.path.join(p.ENG_DIR, "experiments")
    first_exp = m["experiments"][0]
    table = ExperimentStore(exp_dir).attach_table(first_exp["id"], "bench", TABLE_ROWS)
    first_exp["table"] = table

    try:   # engineering projects exist only in releases that have eng/projects.py
        from eng import projects as eng_prj
    except ImportError:
        eng_prj = None
    if eng_prj is not None:
        exps = ExperimentStore(exp_dir)
        store = eng_prj.ProjectStore(os.path.join(p.ENG_DIR, "projects"))
        prj = store.create("Upgrade gate project", brief="Joint for the arm base", objectives=["hold 5 kN per bolt"])
        prj = store.add(prj["id"], "revision", {"name": "Baseline", "parameters": EXPERIMENTS[0][1]})
        prj = store.add(prj["id"], "requirement", {"text": "Joint separation factor at least 2", "priority": "must",
                                                   "acceptance": {"output": "n_separation", "comparator": ">=", "target": 2, "unit": "-",
                                                                  "model": "bolted_joint"}})
        prj = store.add(prj["id"], "requirement", {"text": "Preload at least 20 kN", "priority": "should",
                                                   "acceptance": {"output": "preload_N", "comparator": ">=", "target": 20, "unit": "kN"}})
        prj = store.add(prj["id"], "decision", {"title": "Bolt size", "decision": "M10 8.8", "rationale": "meets R1 and R2",
                                                "requirements": ["R1", "R2"], "status": "accepted"})
        prj = store.link_experiment(prj["id"], exps, first_exp["id"], revision="V1", requirements=["R1", "R2"])
        m["project"] = {"id": prj["id"], "rev": prj["rev"], "requirements": prj["requirements"], "decisions": prj["decisions"],
                        "revisions": prj["revisions"], "experiments": [x["id"] for x in prj["experiments"]],
                        "verdicts": [a["verdict"] for a in eng_prj.assess(prj, exps)]}
        if m["project"]["verdicts"] != ["met", "met"]:
            raise RuntimeError(f"seeded project assessment: {m['project']['verdicts']}")

    job = p.scheduler_engine.add_job("once_in", "48h", REMINDER)
    if job.get("status") != "success":
        raise RuntimeError(f"reminder not scheduled: {job}")
    m["reminder"] = {"id": job["job"]["id"], "text": REMINDER}

    settings = DesktopSettings(data)
    for k, v in SETTINGS.items():
        settings.set(k, v)
    m["settings"] = SETTINGS

    ok, why = p.audit_log.verify()
    m["audit_ok_before"] = [bool(ok), str(why)]
    try:
        p.scheduler_engine.stop()
        p.tool_stats.flush()
    except Exception:
        pass

    # Every file the seed wrote or changed, by hash, for the byte-identical check across the installer.
    hashes = {}
    for root, _dirs, names in os.walk(data):
        for n in names:
            full = os.path.join(root, n)
            rel = os.path.relpath(full, data)
            if n.endswith((".log", ".tmp", ".lock")) or rel.startswith("__"):
                continue
            hashes[rel] = _sha256(full)
    m["hashes"] = hashes
    m["key_files"] = sorted(r for r in hashes if r.startswith(("memory", "sessions", "conversations", "schedule", "desktop_settings",
                                                                os.path.relpath(exp_dir, data), os.path.relpath(os.path.join(p.ENG_DIR, "projects"), data))))
    _write(manifest_path, m)
    return {"ok": True, "facts": len(m["facts"]), "experiments": len(m["experiments"]), "files": len(hashes)}


def files_unchanged(manifest_path: str) -> dict:
    with open(manifest_path, encoding="utf-8") as f:
        m = json.load(f)
    problems = []
    for rel, digest in m["hashes"].items():
        full = os.path.join(m["data_dir"], rel)
        if not os.path.exists(full):
            problems.append(f"missing: {rel}")
        elif _sha256(full) != digest:
            problems.append(f"changed: {rel}")
    return {"ok": not problems, "checked": len(m["hashes"]), "problems": problems}


def key_files_kept(manifest_path: str) -> dict:
    with open(manifest_path, encoding="utf-8") as f:
        m = json.load(f)
    missing = [r for r in m["key_files"] if not os.path.exists(os.path.join(m["data_dir"], r))]
    return {"ok": bool(m["key_files"]) and not missing, "checked": len(m["key_files"]), "missing": missing}


def verify(manifest_path: str) -> dict:
    with open(manifest_path, encoding="utf-8") as f:
        m = json.load(f)
    p, paths = _open_like_the_app()
    from app.services.conversations import ConversationStore
    from app.settings import DesktopSettings
    from eng.experiments import ExperimentStore

    checks: dict = {}

    def check(name: str, ok: bool, detail: str = "") -> None:
        checks[name] = {"ok": bool(ok), "detail": detail}

    check("same data folder", os.path.normcase(paths.data_dir) == os.path.normcase(m["data_dir"]), paths.data_dir)

    facts = {f["id"]: f for f in p.memory_graph.list_facts(limit=100000)}
    for item in m["facts"]:
        got = p.memory_graph.get_fact(item["id"])
        if item.get("archived"):
            check(f"memory fact archived {item['id']}", bool(got) and got.get("text") == item["text"] and got.get("status") == "archived",
                  str(got and got.get("status")))
        else:
            check(f"memory fact {item['id']}", item["id"] in facts and (not item.get("confirmed") or bool((got or {}).get("confirmed"))) and facts[item["id"]].get("text") == item["text"]
                  and facts[item["id"]].get("kind") == item["kind"], str(facts.get(item["id"], {}).get("text")))
    recalled = p.memory_graph.recall("bench power supply arm rail", top_k=5)
    check("memory recall finds the fact", any(m["facts"][0]["text"] == r.get("text") for r in recalled),
          f"{len(recalled)} results")
    flat = p.load_memory().get("facts", [])
    check("flat memory file keeps the kept facts and not the forgotten one",
          all((x["text"] in flat) != bool(x.get("archived")) for x in m["facts"]))

    conv = ConversationStore(paths.data_dir).get(m["conversation"]["id"])
    got_msgs = [{"role": x.get("role"), "content": x.get("content")} for x in (conv or {}).get("messages", [])]
    check("desktop conversation", got_msgs == m["conversation"]["messages"], f"{len(got_msgs)} messages")

    sess = p.load_session_record(m["session"]["id"])
    check("terminal session", bool(sess) and sess.get("history") == m["session"]["history"])
    check("terminal session listed", any(s["id"] == m["session"]["id"] for s in p.list_sessions()))

    store = ExperimentStore(os.path.join(p.ENG_DIR, "experiments"))
    listed = {e["id"] for e in store.list()}
    for e in m["experiments"]:
        rec = store.get(e["id"])
        check(f"experiment record {e['id']}", e["id"] in listed and rec["model"] == e["model"] and rec["inputs"] == e["inputs"]
              and rec["outputs"] == e["outputs"])
        rr = store.rerun(e["id"])
        check(f"experiment reproduces with the new code {e['id']}", rr.get("reproduced") is True and rr.get("input_hash_matches") is True,
              json.dumps(rr, default=str))
        if e.get("table"):
            path = os.path.join(store.root, e["table"])
            check(f"experiment table {e['table']}", os.path.exists(path) and e["table"] in rec.get("data_files", [])
                  and _sha256(path) == m["hashes"].get(os.path.relpath(path, paths.data_dir)))

    try:   # P3: records written by the previous release can be compared by the new code, reproducibly and without a model run
        from eng import compare as eng_cmp
        ids = [e["id"] for e in m["experiments"]][:2]
        cmp = eng_cmp.compare_experiments(store, ids)
        check("old records compare with the new code", eng_cmp.verify(cmp, store)["reproduced"] is True
              and all(r["model_version"] for r in cmp["runs"]) and len(cmp["outputs"]) > 0, cmp["comparison_id"][:12])
    except ImportError:
        pass

    from eng import projects as eng_prj
    prj_root = os.path.join(p.ENG_DIR, "projects")
    existed = os.path.isdir(prj_root)
    listing = eng_prj.ProjectStore(prj_root).list()
    check("project store opens the data folder", listing["unreadable"] == [] and os.path.isdir(prj_root) == existed,
          f"{len(listing['projects'])} projects, {len(listing['unreadable'])} unreadable")
    if m.get("project"):
        want = m["project"]
        got = eng_prj.ProjectStore(prj_root).get(want["id"])
        check("engineering project", got["rev"] == want["rev"] and got["requirements"] == want["requirements"] and got["decisions"] == want["decisions"]
              and got["revisions"] == want["revisions"] and [x["id"] for x in got["experiments"]] == want["experiments"] and not got.get("read_only"),
              f"rev {got.get('rev')}")
        check("engineering project links resolve", all(store.get(eid)["id"] == eid for eid in want["experiments"]))
        check("engineering project assessment", [a["verdict"] for a in eng_prj.assess(got, store)] == want["verdicts"], str(want["verdicts"]))
        if hasattr(eng_prj.ProjectStore, "propose"):   # P4, on a copy: the user's project file is never changed by the gate
            import shutil
            import tempfile
            with tempfile.TemporaryDirectory() as tmp:
                copy_root = os.path.join(tmp, "projects")
                os.makedirs(copy_root)
                shutil.copy2(os.path.join(prj_root, want["id"] + ".json"), copy_root)
                cs = eng_prj.ProjectStore(copy_root)
                cs.propose(want["id"], "assumption", {"text": "upgrade-gate proposal"}, source="assistant")
                after = cs.accept_proposal(want["id"], "P1", source="upgrade-gate")
                md = open(eng_prj.export(after, store, os.path.join(tmp, "export"))["md"], encoding="utf-8").read()
                check("old project takes proposals and exports the technical report",
                      after["assumptions"][-1]["origin"]["proposal"] == "P1" and "## Assistant proposals (not project facts)" in md
                      and "## Results by experiment" in md and after["requirements"] == want["requirements"])

    jobs = {j["id"]: j for j in p.scheduler_engine.list_jobs()}
    job = jobs.get(m["reminder"]["id"])
    check("reminder still scheduled", bool(job) and job.get("text") == m["reminder"]["text"] and job.get("status") == "scheduled",
          str(job and job.get("status")))

    settings = DesktopSettings(paths.data_dir)
    check("settings readable", not settings.load_error, settings.load_error)
    for k, v in m["settings"].items():
        check(f"setting {k}", settings.get(k) == v, repr(settings.get(k)))

    ok, why = p.audit_log.verify()
    check("audit chain intact", bool(ok), str(why))
    try:
        p.scheduler_engine.stop()
    except Exception:
        pass
    return {"ok": all(c["ok"] for c in checks.values()), "seeded_by_version": m["seeded_by_version"], "verified_by_version": _version(),
            "checks": checks}


def main(argv) -> int:
    if len(argv) < 2 or argv[0] not in ("seed", "files", "verify", "kept"):
        print(__doc__)
        return 2
    cmd, manifest = argv[0], argv[1]
    report = argv[2] if len(argv) > 2 else manifest + f".{cmd}.json"
    try:
        result = {"seed": seed, "files": files_unchanged, "verify": verify, "kept": key_files_kept}[cmd](manifest)
    except Exception:
        result = {"ok": False, "error": traceback.format_exc()}
    _write(report, result)
    print(json.dumps(result, indent=2, default=str))
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
