"""The owner-run PHYSICAL validation sequence for the robot arm (P5 section 10), its record format, and its scoring.

Nothing in this module has been performed. It defines what to measure, how, with what, in which unit, how many
times, and what counts as a pass, so that a person with the arm and the instruments can produce evidence that
means something. It builds on eng.calibration (the measured parameters) and eng.arm_benchmark (accuracy and
repeatability); it does not replace them.

Acceptance criteria carry their own status:
    design      follows from a constant the firmware or host enforces (e.g. the 0.5 s watchdog); the
                measurement checks that the built arm really behaves that way.
    proposed    an engineering target with a stated rationale; the owner confirms or changes it BEFORE testing.
    UNVERIFIED  no basis exists in this project (no datasheet, no requirement); the owner must set it first.
                A step whose criterion is UNVERIFIED can never score PASS: it scores "NO CRITERION".

Scoring (score()): a record with no measurements is NOT RUN; missing repeats make it INCOMPLETE; only a complete
record against a design/proposed criterion can PASS or FAIL. No evidence is never shown as a pass.

    python -m eng.arm_validation --write-templates docs/hardware      regenerate the sequence doc and templates
    python -m eng.arm_validation --check docs/hardware                fail if they are out of date (CI / tests)
    python -m eng.arm_validation --score record.json                  score a filled record
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import math
import os
import sys
from dataclasses import asdict, dataclass, field
from typing import Dict, List, Optional, Sequence

import arm_bridge as br

from . import EngError
from .calibration import PARAMETERS

EVIDENCE_PHYSICAL = "physical measurement on the assembled arm (servo power on)"
EVIDENCE_INSPECTION = "inspection by a qualified person (electrical installation)"
CRITERION_STATUSES = ("design", "proposed", "UNVERIFIED")
RESULTS = ("PASS", "FAIL", "NOT RUN", "INCOMPLETE", "NO CRITERION")


@dataclass
class Criterion:
    """quantity <comparator> limit (unit), applied to `statistic` of the measurements."""
    statistic: str                    # "max", "mean", "all", "each" (each trial), "abs_max", "max_minus_min"
    comparator: str                   # "<=", ">=", "==", "within"
    limit: Optional[float]
    unit: str
    status: str                       # design | proposed | UNVERIFIED
    basis: str                        # where the limit comes from, or why there is none
    tolerance: Optional[float] = None  # for "within": |value - limit| <= tolerance

    def text(self) -> str:
        if self.status == "UNVERIFIED" or self.limit is None:
            return f"UNVERIFIED — {self.basis}"
        lim = f"{self.limit:g} ± {self.tolerance:g}" if self.comparator == "within" else f"{self.comparator} {self.limit:g}"
        return f"{self.statistic} {lim} {self.unit} ({self.status}: {self.basis})"


@dataclass
class Step:
    id: str
    title: str
    purpose: str
    prerequisites: List[str]
    method: List[str]
    equipment: List[str]
    quantity: str                      # what one measurement is
    unit: str
    repeats: int
    columns: List[str]                 # CSV columns of the measurement sheet (one row per trial)
    criterion: Criterion
    evidence: str = EVIDENCE_PHYSICAL
    safety: List[str] = field(default_factory=list)
    calibration: List[str] = field(default_factory=list)   # eng.calibration parameters this step measures
    per: str = ""                      # what the repeats are grouped by (e.g. "per joint")


def _u(name: str) -> str:
    return PARAMETERS[name][1]


COMMON_COLS = ["trial", "value", "unit", "instrument", "instrument_resolution", "notes"]
_W = br.WATCHDOG_S
_LIM = br.LIMITS_DEG
_HOLD_FRAMES = 15        # arm_gesture.GestureController(hold_lost_frames=15) default; tests/test_arm_validation.py checks it

STEPS: List[Step] = [
    Step("V01", "Link dimensions", "Replace the provisional link lengths of the kinematic model with measured ones.",
         ["Servo supply OFF and unplugged", "Arm assembled at the rest pose"],
         ["Measure L0 (table to shoulder axis), L1 (shoulder to elbow axis), L2 (elbow to wrist axis), L3 (wrist axis to "
          "closed-gripper tip) between servo output-shaft centres.", "Each length 5 times, re-seating the calliper each time.",
          "Enter the mean and the standard uncertainty with eng.calibration.Calibration.set_measured()."],
         ["Digital calliper (0.01 mm resolution), or a steel rule for L0"], "length", "mm", 5,
         ["parameter", *COMMON_COLS],
         Criterion("max_minus_min", "<=", 1.0, "mm", "proposed",
                   "spread of repeated readings within 1 mm; tighter is not meaningful for shaft-centre estimates on hobby servos"),
         calibration=["L0", "L1", "L2", "L3"], per="per parameter"),
    Step("V02", "Masses", "Measured masses for the holding-torque model.",
         ["Parts removed from the arm where possible"],
         ["Weigh each part on its own: upper arm, forearm, elbow servo with horn, wrist servo with horn, gripper with servo.",
          "3 readings each, re-placing the part. Record the scale's resolution."],
         ["Scale, 0.1 g resolution (kitchen or lab)"], "mass", "g", 3, ["parameter", *COMMON_COLS],
         Criterion("max_minus_min", "<=", 0.5, "g", "proposed", "repeat readings agree within 0.5 g (5 x a 0.1 g scale's resolution)"),
         calibration=["m_link1", "m_link2", "m_elbow_servo", "m_wrist_servo", "m_tool"], per="per parameter"),
    Step("V03", "Centres of mass", "Measured CoM positions (fraction of the link length from the proximal axis).",
         ["V01 done (the link lengths are needed)"],
         ["Balance each link on a knife edge (or a thin rod); mark the balance point; measure it from the proximal axis.",
          "3 balances each; record as a fraction of the link length."],
         ["Knife edge or 3 mm rod", "Calliper"], "CoM fraction", "-", 3, ["parameter", *COMMON_COLS],
         Criterion("max_minus_min", "<=", 0.02, "-", "proposed", "repeat balances agree within 2 % of the link length"),
         calibration=["com_link1", "com_link2", "com_tool"], per="per parameter"),
    Step("V04", "Servo stall torque and no-load speed", "Replace the datasheet servo figures with values at YOUR supply voltage.",
         ["V05 done (supply characterised)", "One servo, out of the arm, clamped", "E-stop within reach, person at it"],
         ["Torque: a lever of known radius on the horn; increase a hanging mass (or read a force gauge) until the servo stalls; "
          "torque = m g r. Hold stall for at most 2 s (servos overheat).",
          "Speed: film a 60 degree commanded move at a known frame rate; speed = angle / time.",
          "3 trials each; record the supply voltage at the servo during the trial."],
         ["Force gauge or calibrated masses", "Lever with marked radius", "Camera with known frame rate", "Multimeter at the servo connector"],
         "torque or speed", "N m; rad/s", 3, ["parameter", "supply_voltage_v", *COMMON_COLS],
         Criterion("mean", ">=", None, "N m", "UNVERIFIED",
                   "no torque requirement has been derived yet; compare the result with the static torque the planned poses need "
                   "(eng.arm_dynamics) and set the margin before testing"),
         safety=["Never stall a servo longer than 2 s", "Keep fingers off the horn and lever"],
         calibration=["servo_stall_torque", "servo_no_load_speed"], per="per quantity"),
    Step("V05", "Servo power supply", "The supply holds its voltage when servos start and stall, so the board does not brown out.",
         ["Supply rating known", "Fuse fitted", "Bulk capacitor fitted at the servo bus"],
         ["Measure the bus voltage at the servo end: idle, all servos holding, one servo stalled (2 s max).",
          "With an oscilloscope, record the minimum voltage during a simultaneous start of all joints.",
          "Watch the Arduino: a reset (HELLO with reset cause brown-out, shown as 'Hardware fault' in the desktop) is a FAIL.",
          "3 trials per condition."],
         ["Multimeter", "Oscilloscope (for the dip)", "Clamp meter or supply current display"], "minimum bus voltage", "V", 3,
         ["condition", "bus_voltage_v", "current_a", *COMMON_COLS],
         Criterion("each", ">=", None, "V", "UNVERIFIED",
                   "set from the servos' minimum rated voltage (datasheet of the servos actually fitted); the board must never reset"),
         safety=["Supply OFF while connecting probes", "Stall at most 2 s"], per="per condition"),
    Step("V06", "Joint limits", "The firmware's angle limits keep every joint clear of its hard stops, the table, the cables and itself.",
         ["V01 done", "MAX_SLEW_DPS lowered to 30 for this step (firmware and arm_bridge.py)", "Person at the e-stop"],
         ["For each joint, command slow moves towards each firmware limit (LIMIT_MIN / LIMIT_MAX) in 5 degree steps.",
          "At each limit, measure the clearance to the nearest hard stop or obstacle with a feeler gauge or rule.",
          "Firmware limits (deg): " + ", ".join(f"{n} {lo}..{hi}" for n, (lo, hi) in zip(br.JOINT_NAMES, _LIM)) + ".",
          "Once per limit, repeated 3 times."],
         ["Feeler gauge or steel rule", "Protractor or phone inclinometer"], "clearance at the limit", "mm", 3,
         ["joint", "limit", "commanded_deg", *COMMON_COLS],
         Criterion("each", ">=", 5.0, "mm", "proposed", "5 mm clearance absorbs the open-loop servo's overshoot and horn slack"),
         safety=["Slow slew only", "Stop immediately at any contact"], per="per joint limit"),
    Step("V07", "Positioning accuracy", "How far the real tip lands from where the model says (ISO 9283 pose accuracy AP).",
         ["V01-V03 entered in the calibration", "V06 passed"],
         ["Plan with eng.arm_benchmark.make_plan(); export the sheet with to_csv().",
          "Move to each waypoint (supervised, eng.arm_benchmark.execute asks before every move); measure the tip.",
          "Analyse with eng.arm_benchmark.analyse(read_csv(...)): accuracy_AP_worst_m."],
         ["Printed grid + calliper, dial indicator, or a camera with a calibrated scale"], "AP per waypoint", "mm", 1,
         ["waypoint", *COMMON_COLS],
         Criterion("max", "<=", None, "mm", "UNVERIFIED", "no accuracy requirement exists for this arm; set one from the intended task"),
         per="per waypoint"),
    Step("V08", "Repeatability", "Scatter of the tip when the same pose is commanded repeatedly (ISO 9283 RP).",
         ["V07 setup"],
         ["Command the same waypoint 30 times from alternating directions; measure the tip each time.",
          "eng.arm_benchmark.analyse gives repeatability_RP_m (l_mean + 3 S_l)."],
         ["As V07"], "RP", "mm", 30, ["waypoint", *COMMON_COLS],
         Criterion("max", "<=", None, "mm", "UNVERIFIED", "no repeatability requirement exists; set one from the intended task"),
         per="per waypoint"),
    Step("V09", "Payload", "Holding under load: sag, current and servo temperature.",
         ["V04 and V05 done", "Payload masses weighed"],
         ["Payload steps 0, 20, 50 g (change to suit; never above the torque margin from V04).",
          "At each step hold for 60 s at the most demanding planned pose; measure tip sag, bus current, servo case temperature.",
          "3 trials per payload."],
         ["Calibrated masses", "Clamp meter", "Contact or IR thermometer", "Calliper or dial indicator for sag"], "tip sag", "mm", 3,
         ["payload_g", "current_a", "servo_temp_c", *COMMON_COLS],
         Criterion("max", "<=", None, "mm", "UNVERIFIED", "set from the intended task; the servo case temperature limit comes from its datasheet"),
         safety=["Stop at any servo buzzing or smell", "Payload secured so it cannot fall on hands"], per="per payload"),
    Step("V10", "Communication loss (watchdog) with servo power", "When the host goes silent, motion stops and stays stopped, and nothing resumes on reconnect.",
         ["Bench checks (python -m eng.hil --port ... --servo-power-disconnected) all PASS first", "Person at the e-stop"],
         ["Start a slow move. Pull the USB cable (or kill the host program). Film at >= 120 fps with the cable and a joint in view.",
          f"Measure the time from the last frame (cable out) to the last visible joint motion. Firmware watchdog: {_W:g} s.",
          "Reconnect the cable and restart the host program: the arm must not move, the desktop must show 'Watchdog fault'.",
          "10 trials."],
         ["Camera >= 120 fps", "Stopwatch or the video's timestamps"], "stop time after the last frame", "s", 10,
         ["trial_kind", "stop_time_s", "moved_on_reconnect", *COMMON_COLS],
         Criterion("max", "<=", _W + 0.1, "s", "design",
                   f"firmware watchdog {_W:g} s plus 0.1 s for one control period, servo response and the video's frame time; "
                   "any motion on reconnect is a FAIL regardless of time"),
         safety=["Slow slew only", "Clear work area"]),
    Step("V11", "Emergency stop", "Pressing the e-stop removes servo power, the firmware latches ESTOP, and releasing it restarts nothing.",
         ["E-stop wired with contact A in the servo supply and contact B on D2 (docs/hardware/ARM_BRINGUP.md, inspection step)",
          "Person at the e-stop"],
         ["During a slow move, press the e-stop. Measure the time from press to servo bus voltage < 1 V (oscilloscope, trigger on contact B).",
          "Check the desktop shows 'Emergency stop' with the hardware loop OPEN.",
          "Release the button: nothing moves; the controller stays in ESTOP until acknowledged AND armed again.",
          "Record what the arm does when it goes limp (falls? how far?). 10 trials."],
         ["Oscilloscope (2 channels: contact B, servo bus)", "Camera"], "time to servo bus < 1 V", "ms", 10,
         ["stop_time_ms", "restarted_on_release", "arm_drop_mm", *COMMON_COLS],
         Criterion("max", "<=", None, "ms", "UNVERIFIED",
                   "no stopping-time requirement exists; restart on release or loss of the ESTOP latch is a FAIL regardless"),
         safety=["The arm may drop when power is cut: keep hands out from under it"]),
    Step("V12", "Servo power isolation", "With the e-stop pressed and with the main switch off, no hazardous energy remains at the servos.",
         ["V11 done"],
         ["E-stop pressed: measure the voltage at every servo connector (red to brown). Expected 0 V.",
          "Main supply switch off: same measurement; check the bulk capacitor discharges (time to < 1 V).",
          "List what stays energised (USB 5 V to the board, the board's own regulator) in the record.",
          "3 trials per condition."],
         ["Multimeter"], "residual servo voltage", "V", 3, ["condition", "connector", *COMMON_COLS],
         Criterion("each", "<=", 0.5, "V", "proposed", "below 0.5 V a servo cannot move; any higher reading means the isolation path is incomplete"),
         evidence=EVIDENCE_INSPECTION,
         safety=["Measure with the probes' insulated parts only", "Mains wiring (if any) is inspected by a qualified person"]),
    Step("V13", "Gesture control under lighting", "Hand tracking stays safe in the lighting where it will be used: a lost hand never moves the arm.",
         ["V06 passed", "python arm_demo.py --camera --dry-run works (no port opened)"],
         ["Measure the illuminance at the hand (lux) for three conditions: dim (~50 lx), office (~300-500 lx), bright/backlit.",
          "For each, 3 sessions of 60 s with --dry-run: count frames with a hand, commands sent, and commands whose TARGET "
          "changed while no hand was tracked (the dry-run log prints every frame).",
          f"Expected by design: after the hand is lost the controller re-sends the held pose for at most "
          f"{_HOLD_FRAMES} frames (so a one-frame dropout does not fault the link), then sends nothing.",
          "With the arm connected (supervised), repeat the bright/backlit case and remove the hand abruptly: the arm must hold, "
          "then stop receiving commands (the firmware's watchdog latches)."],
         ["Lux meter or phone light meter", "Camera used for tracking"], "commands with a changed target and no hand tracked", "count", 3,
         ["condition", "lux", "frames_with_hand", "commands_sent", "held_frames_after_loss", *COMMON_COLS],
         Criterion("each", "==", 0.0, "count", "design",
                   f"arm_gesture.GestureController only re-sends the held pose without a hand, for at most {_HOLD_FRAMES} frames; "
                   "any changed target without a tracked hand is a FAIL"),
         safety=["Gesture motion only after V10 and V11 pass", "Person at the e-stop"]),
]

STEP_IDS = [s.id for s in STEPS]


def get(step_id: str) -> Step:
    for s in STEPS:
        if s.id == step_id:
            return s
    raise EngError(f"no validation step {step_id!r} (known: {', '.join(STEP_IDS)})")


# ------------------------------------------------------------------ records
def record_template(step_id: str) -> dict:
    s = get(step_id)
    return {"schema": "prometheus.arm_validation/1", "step": s.id, "title": s.title, "evidence_class": s.evidence,
            "operator": "", "date": "", "location": "", "arm_identity": {"board": "", "board_revision": "", "servo_models": "",
                                                                          "power_supply": "", "firmware_build": br.FIRMWARE_BUILD,
                                                                          "host_commit": ""},
            "equipment": [{"name": e, "serial_or_id": "", "calibration_date": ""} for e in s.equipment],
            "conditions": {"ambient_c": None, "supply_voltage_v": None},
            "criterion": asdict(s.criterion), "criterion_confirmed_by_owner": s.criterion.status == "design",
            "measurements": [], "evidence_files": [], "result": "NOT RUN", "notes": ""}


def sheet_csv(step_id: str) -> str:
    s = get(step_id)
    buf = io.StringIO()
    csv.writer(buf, lineterminator="\n").writerow(s.columns)
    return buf.getvalue()


def _stat(values: List[float], name: str) -> float:
    if name in ("max", "each"):
        return max(values)
    if name == "mean":
        return sum(values) / len(values)
    if name == "abs_max":
        return max(abs(v) for v in values)
    if name == "max_minus_min":
        return max(values) - min(values)
    if name == "min":
        return min(values)
    raise EngError(f"unknown statistic {name}")


def _compare(value: float, c: Criterion) -> bool:
    if c.comparator == "<=":
        return value <= c.limit
    if c.comparator == ">=":
        return value >= c.limit
    if c.comparator == "==":
        return math.isclose(value, c.limit, abs_tol=1e-12)
    if c.comparator == "within":
        return abs(value - c.limit) <= (c.tolerance or 0.0)
    raise EngError(f"unknown comparator {c.comparator}")


def score(record: dict) -> dict:
    """PASS / FAIL only for a complete record against a confirmed criterion; otherwise NOT RUN, INCOMPLETE or NO CRITERION."""
    s = get(record.get("step", ""))
    c = Criterion(**record["criterion"]) if record.get("criterion") else s.criterion
    rows = [m for m in record.get("measurements") or [] if isinstance(m.get("value"), (int, float)) and math.isfinite(m["value"])]
    groups: Dict[str, List[float]] = {}
    for m in rows:
        groups.setdefault(str(m.get("group", "")), []).append(float(m["value"]))
    out = {"step": s.id, "title": s.title, "evidence_class": s.evidence, "criterion": c.text(), "measurements": len(rows), "groups": {}}
    if not rows:
        return {**out, "result": "NOT RUN", "why": "no measurements recorded"}
    if not (record.get("operator") or "").strip() or not (record.get("date") or "").strip():
        return {**out, "result": "INCOMPLETE", "why": "who measured and when must be recorded"}
    short = {g: len(v) for g, v in groups.items() if len(v) < s.repeats}
    if short:
        return {**out, "result": "INCOMPLETE", "why": f"{s.repeats} repeats required; have " +
                ", ".join(f"{g or 'all'}: {n}" for g, n in short.items())}
    if c.status == "UNVERIFIED" or c.limit is None:
        return {**out, "result": "NO CRITERION", "why": "the acceptance criterion is UNVERIFIED: the owner must set it before a result can pass"}
    if c.status == "proposed" and not record.get("criterion_confirmed_by_owner"):
        return {**out, "result": "NO CRITERION", "why": "the proposed criterion has not been confirmed by the owner"}
    flags = [m for m in record.get("measurements") or [] if m.get("fail_flag")]
    ok = True
    for g, vals in groups.items():
        v = _stat(vals, c.statistic)
        passed = _compare(v, c) if c.statistic != "each" else all(_compare(x, c) for x in vals)
        out["groups"][g or "all"] = {"n": len(vals), c.statistic: v, "passed": passed}
        ok = ok and passed
    if flags:
        ok = False
        out["fail_flags"] = [f.get("fail_flag") for f in flags]
    return {**out, "result": "PASS" if ok else "FAIL"}


def record_to_store(record: dict, store) -> dict:
    """Store a scored record as an experiment. Only a PASS on physical evidence is 'hardware tested'; everything else
    stays 'awaiting physical validation', with the result in its outputs."""
    sc = score(record)
    status = "hardware tested" if sc["result"] == "PASS" else "awaiting physical validation"
    rec = store.create(f"Arm validation {sc['step']}: {sc['title']}", "hardware",
                       objective=get(sc["step"]).purpose, outputs={"result": sc["result"], **{f"{g}_passed": v["passed"] for g, v in sc["groups"].items()}},
                       assumptions=[f"Evidence class: {sc['evidence_class']}.", f"Criterion: {sc['criterion']}."],
                       validation_status="awaiting physical validation", evidence=sc["evidence_class"], tags=["arm", "validation", "p5", sc["step"]])
    rec["arm_validation"] = {"record": record, "score": sc}
    store.save(rec)
    rows = [{k: m.get(k, "") for k in ("group", "trial", "value", "unit", "instrument", "notes")} for m in record.get("measurements") or []]
    if rows:
        store.attach_table(rec["id"], "measurements", rows)
    if status == "hardware tested":
        store.set_status(rec["id"], status, sc["evidence_class"])
    return store.get(rec["id"])


# ------------------------------------------------------------------ generated documentation
def sequence_markdown() -> str:
    out = ["# Robot arm: physical validation sequence (owner-run)", "",
           "<!-- generated by `python -m eng.arm_validation --write-templates docs/hardware`; do not edit by hand -->", "",
           "**Status: NOT PERFORMED.** No step below has been carried out. Software, firmware-model, host-compiled-firmware "
           "and bench (servo power disconnected) evidence is described in `ARM_VALIDATION_REPORT.md`; none of it substitutes for "
           "these measurements.", "",
           "Each step has a measurement sheet (`templates/<step>.csv`, one row per trial) and a record "
           "(`templates/<step>.json`: operator, date, equipment with calibration dates, conditions, measurements, evidence files). "
           "Score a filled record with `python -m eng.arm_validation --score <record.json>`; store it with "
           "`eng.arm_validation.record_to_store`.", "",
           "Acceptance criteria are **design** (follows from a constant the firmware or host enforces), **proposed** (a target "
           "with its rationale; confirm or change it before testing) or **UNVERIFIED** (no basis yet; set it first). A record "
           "without measurements scores NOT RUN, missing repeats INCOMPLETE, an unconfirmed or UNVERIFIED criterion NO CRITERION. "
           "Only a complete record against a confirmed criterion can PASS.", "",
           "Order matters: every step lists its prerequisites. Any FAIL stops the sequence until the cause is fixed and the step "
           "is repeated.", "", "| Step | Title | Unit | Repeats | Criterion status |", "|---|---|---|---|---|"]
    for s in STEPS:
        out.append(f"| {s.id} | {s.title} | {s.unit} | {s.repeats}{' ' + s.per if s.per else ''} | {s.criterion.status} |")
    for s in STEPS:
        out += ["", f"## {s.id} — {s.title}", "", s.purpose, "", f"*Evidence class:* {s.evidence}.", "", "**Prerequisites**", ""]
        out += [f"- {p}" for p in s.prerequisites]
        out += ["", "**Method**", ""] + [f"{i}. {m}" for i, m in enumerate(s.method, 1)]
        out += ["", "**Equipment:** " + "; ".join(s.equipment) + ".", "",
                f"**Measurement:** {s.quantity}, in {s.unit}; {s.repeats} repeat{'s' if s.repeats != 1 else ''}{' ' + s.per if s.per else ''}.",
                "", f"**Acceptance:** {s.criterion.text()}", ""]
        if s.calibration:
            out.append("**Feeds the calibration:** " + ", ".join(f"`{p}` ({_u(p)})" for p in s.calibration) + ".")
            out.append("")
        if s.safety:
            out += ["**Safety:**", ""] + [f"- {x}" for x in s.safety] + [""]
        out.append(f"Sheet: `templates/{s.id}.csv` · record: `templates/{s.id}.json`")
    return "\n".join(out).rstrip() + "\n"


def generated_files() -> Dict[str, str]:
    files = {"ARM_VALIDATION_SEQUENCE.md": sequence_markdown()}
    for s in STEPS:
        files[f"templates/{s.id}.csv"] = sheet_csv(s.id)
        files[f"templates/{s.id}.json"] = json.dumps(record_template(s.id), indent=2) + "\n"
    return files


def write_templates(root: str) -> List[str]:
    written = []
    for rel, text in generated_files().items():
        path = os.path.join(root, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        written.append(rel)
    return written


def check_templates(root: str) -> List[str]:
    """Files that are missing or differ from what this module generates."""
    bad = []
    for rel, text in generated_files().items():
        path = os.path.join(root, rel)
        try:
            with open(path, encoding="utf-8") as f:
                if f.read() != text:
                    bad.append(rel)
        except OSError:
            bad.append(rel)
    return bad


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--write-templates", metavar="DIR")
    g.add_argument("--check", metavar="DIR")
    g.add_argument("--score", metavar="RECORD_JSON")
    a = ap.parse_args(argv)
    if a.write_templates:
        for rel in write_templates(a.write_templates):
            print("wrote", rel)
        return 0
    if a.check:
        bad = check_templates(a.check)
        for rel in bad:
            print("out of date:", rel)
        return 1 if bad else 0
    with open(a.score, encoding="utf-8") as f:
        print(json.dumps(score(json.load(f)), indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
