"""Engineering events for proactive notices (Presence Phase L).

Turns the result of a tool that has really run into a notice: a test run or a build that finished, an experiment that
was recorded, a project whose requirements are now all met. It reads only the tool's own arguments and returned
result. Anything it does not recognise gives no notice, so nothing is reported that did not happen.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Dict, Optional

# a runner at command position: the start, or after ; && || | ( , optionally after VAR=value assignments
_AT = r"(?:^|[;&|(])\s*(?:[A-Za-z_][A-Za-z0-9_]*=\S*\s+)*"
_END = r"(?=\s|$|[;&|)])"
_TEST = re.compile(_AT + r"(python[0-9.]*\s+-m\s+pytest|pytest|py\.test|cargo\s+test|npm\s+(run\s+)?test|"
                   r"pnpm\s+(run\s+)?test|yarn\s+test|npx\s+vitest|vitest|jest|go\s+test|ctest|"
                   r"python[0-9.]*\s+-m\s+unittest|dotnet\s+test|mvn\s+test|gradle\w*\s+test)" + _END, re.I)
_BUILD = re.compile(_AT + r"(cargo\s+build|npm\s+run\s+build|pnpm\s+(run\s+)?build|yarn\s+build|make|cmake\s+--build|"
                    r"pyinstaller|python[0-9.]*\s+-m\s+build|tauri\s+build|go\s+build|dotnet\s+build|mvn\s+package|"
                    r"gradle\w*\s+(build|assemble)|platformio\s+run|pio\s+run|idf\.py\s+build)" + _END, re.I)
# the summary line a runner prints, e.g. "12 passed, 1 failed in 3.2s" or "test result: FAILED. 3 passed; 1 failed"
_SUMMARY = re.compile(r"(=+ .*\b(passed|failed|error)\b.* =+|test result: .*|Tests?:\s+.*\b(passed|failed)\b.*|"
                      r"^(FAILED|OK)( \(.*\))?$|^ok\s+\S+.*|^FAIL\s+\S+.*)", re.I | re.M)


@dataclass(frozen=True)
class EngEvent:
    title: str
    body: str
    priority: str          # low | normal | urgent
    tone: str
    key: str
    category: str = "engineering"
    source: str = "Engineering"


def _summary(result: Dict[str, Any]) -> str:
    text = f"{result.get('stdout') or ''}\n{result.get('stderr') or ''}"
    found = _SUMMARY.findall(text)
    if not found:
        return ""
    return re.sub(r"\s+", " ", found[-1][0].strip("= ").strip())[:140]


def classify(tool: str, args: Dict[str, Any], result: Dict[str, Any], mission: Optional[dict] = None) -> Optional[EngEvent]:
    if not isinstance(args, dict) or not isinstance(result, dict):
        return None
    status = str(result.get("status") or "")
    if tool == "execute_shell" and status in ("success", "nonzero_exit") and "returncode" in result:
        cmd = str(args.get("command") or "")
        rc = result.get("returncode")
        where = f" · Forge {mission.get('discipline', '')} mission" if mission else ""
        if _TEST.search(cmd):
            line = _summary(result)
            if rc == 0:
                return EngEvent("Tests passed", (line or cmd[:100]) + where, "low", "ok", f"tests:{cmd[:80]}:ok")
            return EngEvent("Tests failed", (line or f"exit code {rc}: {cmd[:90]}") + where, "normal", "err", f"tests:{cmd[:80]}:fail")
        if _BUILD.search(cmd):
            if rc == 0:
                return EngEvent("Build finished", cmd[:120] + where, "normal", "ok", f"build:{cmd[:80]}:ok")
            return EngEvent("Build failed", f"exit code {rc}: {cmd[:110]}" + where, "normal", "err", f"build:{cmd[:80]}:fail")
        return None
    if tool == "engineering_lab" and status == "success":
        act = str(args.get("action") or "")
        eid = str(result.get("experiment_id") or "")
        if act == "run" and eid:
            vs = str(result.get("validation_status") or "")
            where = f" · {result['project_id']}{' ' + str(result.get('revision')) if result.get('revision') else ''}" if result.get("project_id") else ""
            return EngEvent("Experiment recorded", f"{eid} · {args.get('model') or ''}" + (f" · {vs}" if vs else "") + where,
                            "low", "info", f"exp:{eid}")
        if act in ("project_status",) and result.get("all_met") and result.get("project_id"):
            hw = int(result.get("met_by_hardware_test") or 0)
            n = int(result.get("requirements") or 0)
            rev = result.get("current_revision") or ""
            body = (f"{result.get('title', '')}{' ' + rev if rev else ''}: all {n} requirements met"
                    + ("" if hw == n else " by model results (not physical tests)"))
            return EngEvent("Project milestone", body, "normal", "ok", f"milestone:{result['project_id']}:{rev}:all_met")
        if act == "project_assess" and result.get("project_id"):
            rows = [r for r in result.get("requirements") or [] if r.get("verdict") not in ("waived", "withdrawn")]
            if rows and all(r.get("verdict") == "met" for r in rows):
                rev = result.get("current_revision") or ""
                hw = all(r.get("strongest_validation") == "hardware tested" for r in rows)
                return EngEvent("Project milestone", f"{result['project_id']}{' ' + rev if rev else ''}: all {len(rows)} requirements met"
                                + ("" if hw else " by model results (not physical tests)"), "normal", "ok",
                                f"milestone:{result['project_id']}:{rev}:all_met")
    return None
