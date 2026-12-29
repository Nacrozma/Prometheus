"""Risk tiers for tool calls (Presence Phase J).

One classifier shared by every front (desktop, HUD, terminal) and used by the existing approval gate, which it
extends rather than replaces: the gate still runs in the worker (`PrometheusWorker._confirm_tool`), the policy file
(`permissions.json`) still denies what it denies, and the core still re-checks and audits every call.

    low       reads or computes; or opens a website or a workspace document (a desktop action)
    moderate  ordinary, reversible changes: create or add to a file, edit with Undo, export notes
    high      overwrite a file, change important project files, run code or shell commands, control the
              mouse and keyboard, change Prometheus itself
    critical  destructive, security-sensitive or irreversible commands, and anything that moves hardware

What each tier needs (`needs_confirmation`): low runs at once, except desktop actions, which ask unless the owner
turned on "Run low-risk desktop actions without asking"; moderate asks unless auto-approve is on; high always asks;
critical always asks, on screen, with a typed code, and is never approved by voice or a typed "yes".
No setting makes high or critical run without asking.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from typing import Any, Dict

TIERS = ("low", "moderate", "high", "critical")
LABELS = {"low": "LOW RISK", "moderate": "MODERATE", "high": "HIGH RISK", "critical": "CRITICAL"}
DESKTOP_ACTIONS = frozenset({"open_website", "open_file"})
#: tools that would move physical hardware. None is offered to the model today: the robot arm moves only from the
#: Robot arm page, through its own arming and interlocks (docs/ARM_SAFETY.md). Listed so a future tool cannot slip
#: in below critical.
PHYSICAL_PREFIXES = ("arm_move", "arm_jog", "arm_home", "arm_run", "arm_stream", "servo_", "motor_", "gpio_")

# Shell commands that delete, wipe, escalate, change system configuration or pipe the internet into a shell.
_CRITICAL_SHELL = re.compile(
    r"(\brm\s+(-\w*\s+)*-\w*[rf]|\brmdir\s+/s|\brd\s+/s|\bdel\s+(/\w\s+)*/[sqf]|\bformat(\.com)?\s+[a-z]:|\bmkfs|\bdd\s+if="
    r"|\bshutdown\b|\breboot\b|\bhalt\b|\breg(\.exe)?\s+(delete|add|import)\b|Remove-Item\b[^|;&]*-Recurse"
    r"|\bgit\s+push\b[^|;&]*(--force|\s-f\b)|\bgit\s+reset\s+--hard|\bgit\s+clean\s+-\w*f|\bchmod\s+-R|\bchown\s+-R"
    r"|\bcipher\s+/w|\bdiskpart\b|\bbcdedit\b|\bvssadmin\b|\bwbadmin\b|Set-ExecutionPolicy|\bsc(\.exe)?\s+(delete|config|stop)\b"
    r"|\bnetsh\b|\bschtasks\b[^|;&]*/create|\bcrontab\b|\bsudo\b|\brunas\b|\bsu\s|>\s*/dev/(sd|nvme|disk)"
    r"|\b(curl|wget|iwr|Invoke-WebRequest)\b[^|]*\|\s*(ba|z)?sh\b|\|\s*iex\b|Invoke-Expression|\btakeown\b|\bicacls\b"
    r"|\bkill(all)?\s+-9|\btaskkill\b[^|;&]*/f|\bmklink\b|\bnet\s+(user|localgroup)\b)", re.I)

# Files whose change can break or rewire a project: version control, CI, dependencies, packaging, secrets.
_IMPORTANT = re.compile(
    r"(^|/)(\.git(/|$)|\.github/|\.gitlab-ci|\.env(\.|$)|requirements[^/]*\.txt$|pyproject\.toml$|setup\.(py|cfg)$"
    r"|package(-lock)?\.json$|yarn\.lock$|pnpm-lock\.yaml$|Cargo\.(toml|lock)$|go\.(mod|sum)$|Dockerfile$|Makefile$"
    r"|[^/]+\.(spec|iss|lock)$|tauri\.conf\.json$)", re.I)


@dataclass(frozen=True)
class Risk:
    tier: str
    reason: str
    desktop: bool = False

    @property
    def rank(self) -> int:
        return TIERS.index(self.tier)

    @property
    def label(self) -> str:
        return LABELS[self.tier]

    def as_dict(self) -> Dict[str, Any]:
        return {"tier": self.tier, "label": self.label, "reason": self.reason, "desktop": self.desktop}


def _rel(workspace: str, path: str) -> str:
    rel = str(path or "").replace("\\", "/")
    while rel.startswith("./"):                     # only a "./" prefix: ".github" and ".env" keep their dot
        rel = rel[2:]
    return rel.lstrip("/")


def _exists_inside(workspace: str, path: str) -> bool:
    if not workspace or not path:
        return False
    root = os.path.realpath(workspace)
    p = os.path.realpath(os.path.join(root, str(path)))
    return (p == root or p.startswith(root + os.sep)) and os.path.isfile(p)


def classify(tool: str, args: Any, workspace: str = "", dangerous: bool = False, operator_ask: bool = False) -> Risk:
    """The tier of one pending call, from its name and its actual arguments. `dangerous`: the core lists it in
    DANGEROUS_TOOLS (asks today); `operator_ask`: permissions.json asks for it."""
    a: Dict[str, Any] = args if isinstance(args, dict) else {}
    name = str(tool or "")
    if name in DESKTOP_ACTIONS:
        what = "a website in your browser" if name == "open_website" else "a file from your workspace in its usual app"
        return Risk("low", f"Opens {what}; nothing is changed.", desktop=True)
    if name.startswith(PHYSICAL_PREFIXES):
        return Risk("critical", "Moves physical hardware.")
    if name == "execute_shell":
        if _CRITICAL_SHELL.search(str(a.get("command", ""))):
            return Risk("critical", "A command that deletes, wipes, escalates privileges or changes system settings.")
        return Risk("high", "Runs a shell command on this computer.")
    if name in ("run_code_forge", "execute_python"):
        return Risk("high", "Runs Python code on this computer.")
    if name == "ghost_control":
        return Risk("high", "Moves your mouse or types on your keyboard.")
    if name == "synthesize_dynamic_tool":
        return Risk("high", "Adds a new tool to Prometheus.")
    if name == "apply_pending_patch":
        return Risk("high", "Changes Prometheus's own source code (a backup is kept).")
    if name in ("write_file", "edit_file"):
        rel = _rel(workspace, a.get("path", ""))
        important = bool(_IMPORTANT.search(rel))
        if name == "write_file" and not a.get("append") and _exists_inside(workspace, rel):
            return Risk("high", "Overwrites an existing file (Undo keeps the previous version).")
        if important:
            return Risk("high", "Changes an important project file (version control, CI, dependencies or packaging).")
        if name == "edit_file":
            return Risk("moderate", "Changes part of a file; Undo can restore it.")
        return Risk("moderate", "Adds to a file; Undo can restore it." if a.get("append") else "Creates a new file.")
    if name == "export_obsidian":
        if a.get("force"):
            return Risk("high", "Rewrites the notes in your Obsidian vault.")
        return Risk("moderate", "Writes Prometheus's notes into your Obsidian vault.")
    if name == "sculpt_workspace":
        return Risk("moderate", "Creates folders and starter files in the workspace.")
    if dangerous:
        return Risk("high", "Can change things outside Prometheus (for example a skill without a strong sandbox).")
    if operator_ask:
        return Risk("moderate", "Your permissions file asks before this tool runs.")
    return Risk("low", "Reads or computes; changes nothing outside Prometheus's own data.")


def needs_confirmation(risk: Risk, auto_approve: bool = False, low_auto: bool = False) -> bool:
    """Whether the owner must approve this call before it runs. High and critical always ask."""
    if risk.tier in ("high", "critical"):
        return True
    if risk.tier == "moderate":
        return not auto_approve
    if risk.desktop:
        return not (low_auto or auto_approve)
    return False
