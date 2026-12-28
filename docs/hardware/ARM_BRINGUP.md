# Robot arm: bring-up procedure (protocol 2, P5)

**Status (2026-12-28): no step in this document has been performed.** The firmware has been compiled for the Uno and
Nano in CI and its logic has been tested on a computer (see [`ARM_VALIDATION_REPORT.md`](ARM_VALIDATION_REPORT.md)); it
has never run on a board, and no servo has been powered by this project. Safety architecture and state machine:
[`ARM_SAFETY.md`](ARM_SAFETY.md). Measurements with acceptance criteria: [`ARM_VALIDATION_SEQUENCE.md`](ARM_VALIDATION_SEQUENCE.md).

Work through the sections in order. **Any FAIL stops the procedure** until the cause is understood, fixed, recorded
and the step repeated. Never bypass, bridge or disable an interlock (the e-stop, the e-stop loop, `USE_ESTOP_INPUT`,
the watchdog, the limits) to get past a step: a step that only passes with an interlock defeated has failed.

### Test classes used below

| Mark | Class | Who / what | Proves |
|---|---|---|---|
| **[S]** | Software test | `python -m pytest tests -q`, no hardware | host logic, protocol, desktop behaviour |
| **[F]** | Firmware simulation | `python -m eng.hil --sim` (Python model) and `--native` (the sketch compiled for this computer) | the firmware's C logic on a computer |
| **[H]** | Bench HIL | `python -m eng.hil --port … --servo-power-disconnected`, the board on USB, servo supply **unplugged** | the firmware on the real board, without motion |
| **[P]** | Physical test | the owner, servo power on, with instruments | the assembled arm's real behaviour |
| **[Q]** | Qualified inspection | a person qualified for the electrical work involved (mains supply, enclosure) | the installation |

Only [P] and [Q] results are evidence about the physical arm. [S], [F] and [H] never are.

Hazards throughout: pinch points at every joint and in the gripper; the first arm after power-up moves each joint to
the rest pose at full servo speed; a held pose stays powered under every software stop; the arm may drop when power
is cut; high current in the servo supply (hot wires, burnt connectors). Keep hands, hair and loose objects out of
reach whenever the servo supply is on.

---

## 1. Hardware inventory

Record each item in the bench record (`python -m eng.hil … --board … --servo-models … --power-supply …`) and in the
validation records (`docs/hardware/templates/*.json`, `arm_identity`).

| Item | Expected (design) | Record |
|---|---|---|
| Controller | Arduino Uno R3 or Nano (ATmega328P, 5 V), bootloader version if known | board, revision, serial number |
| Servos | yaw, shoulder, elbow, wrist, gripper; design assumes MG996R-class for shoulder/elbow, smaller for the gripper | model and supplier of each, date code |
| Servo supply | regulated, within the servos' rated voltage (typically 4.8–6.0 V), sized per §7 | make, model, rating |
| E-stop | mushroom-head, latching, 2 normally-closed contacts | make, model, contact rating |
| Fuse | slow-blow, on the supply output | rating |
| Bulk capacitor | 1000–2200 µF low-ESR across the servo bus at the servos | value, voltage rating |
| Wiring | 18 AWG (0.75–1 mm²) or heavier for the servo bus; connectors rated for the current | |
| Host | computer, OS, Prometheus commit (`git rev-parse HEAD`) | |

## 2. Tools and instruments

Multimeter (continuity, DC volts); clamp meter or a supply with a current display; oscilloscope (V05 supply dip, V11
stopping time); digital calliper; scale (0.1 g); camera ≥ 120 fps; feeler gauges or a steel rule; inclinometer or
protractor; insulated screwdrivers; a timer. Record each instrument's identity and calibration date in the records.

## 3. Pre-power inspection  [P]

With nothing connected to power:

- [ ] Arm unloaded; **all servo horns removed** (servos turn freely without moving the arm).
- [ ] No bare conductors, no stray strands, connectors fully seated, polarity marked on the servo bus.
- [ ] Every servo lead goes to its pin: yaw D3, shoulder D5, elbow D6, wrist D9, gripper D10 (`PINS` in the sketch).
- [ ] Servo +V and GND go to the **servo supply bus**, never to the Arduino 5 V pin.

## 4. Mechanical inspection  [P]

- [ ] Every joint moves by hand over its range without binding; note where the hard stops are.
- [ ] Fasteners tight; no cracked parts; cables cannot be pinched or wound up by any joint.
- [ ] The base is clamped or weighted so the arm cannot tip at full reach.

## 5. Electrical inspection  [P] / [Q]

The design (the as-built wiring must be checked against it, not assumed):

```
            USB (data + 5 V for the microcontroller only)
  PC ───────────────────────────────── Arduino Uno/Nano (5 V logic)
                                           │  D3 D5 D6 D9 D10  ── servo signal wires
                                           │  D2 ── e-stop loop (NC contact B) ── GND
                                           │  GND ────────────────┐   common ground (mandatory)
                                                                  │
  Supply ── fuse ── E-STOP (NC contact A) ── servo power bus (+V) ── servo red wires
                                       └──────────── servo power bus (GND) ── servo brown/black wires
                              bulk capacitor across the servo bus at the servos
```

- [ ] Supply **unplugged**: continuity of the common ground (servo GND to Arduino GND).
- [ ] No short between +V and GND on the servo bus (resistance reading recorded).
- [ ] Fuse present and of the recorded rating.
- [ ] If the supply is mains-powered and not a closed, certified unit (open-frame supply, own enclosure, own mains
      wiring): **[Q] inspection by a qualified person before it is plugged in.** Do not work on mains wiring yourself
      unless you are qualified to.

## 6. E-stop inspection  [P]

Supply **unplugged**, multimeter on continuity:

- [ ] Contact A: closed when released, **open when pressed**, in series with the servo +V (or the coil of a contactor
      rated for the servo current).
- [ ] Contact B: closed when released, **open when pressed**, between D2 and GND.
- [ ] The button latches when pressed and needs a deliberate twist/pull to release.
- [ ] Release does not close anything else: nothing in the circuit restarts motion.

## 7. Power supply sizing and first check  [P]

Fill in from the datasheets of **your** servos, then measure (V05):

| Servo (joint) | Datasheet stall current at your voltage | Typical running current | Your value |
|---|---|---|---|
| MG996R-class (shoulder, elbow) | ~2.5 A (commonly published; check yours) | 0.5–0.9 A | |
| wrist, yaw | per datasheet | | |
| gripper | per datasheet | | |

- [ ] Supply rating ≥ the sum of the running currents + one joint at stall, with margin.
- [ ] Supply on, **servos unplugged from the bus**: open-circuit voltage within the servos' rating; record it.
- [ ] Supply off again.

## 8. Firmware flashing  [H]

- [ ] Servo supply **unplugged**. Board on USB only.
- [ ] In `arduino/arm_controller/arm_controller.ino` check `PINS`, `LIMIT_MIN/MAX`, `REST_DEG` match your arm and
      `USE_ESTOP_INPUT` is 1 (with 1 and no loop wired the arm never arms: fail-safe). Keep `arm_bridge.py` identical
      (`tests/test_arm_bridge.py` checks it). Any change: bump `FIRMWARE_BUILD` and run `python -m pytest tests -q`.
- [ ] Upload with the Arduino IDE or `arduino-cli compile --upload --fqbn arduino:avr:uno -p <port> arduino/arm_controller`.
- [ ] Record the toolchain version, board, any warnings, and the build number HELLO reports (§10).

## 9. Boot-disarmed verification  [H]

- [ ] Run `python -m eng.hil --port <port> --servo-power-disconnected --operator "<name>" --board "<board>" --json bench.json`.
- [ ] Expected: every automatic check PASS (34 on the model; the manual e-stop-button checks are asked for at the
      prompt). Any FAIL or NOT RUN is not a pass.
- [ ] With a scope or a logic probe on D3: **no pulses** after reset until the bench arms.

## 10. Serial communication verification  [H]

- [ ] The bench report's identity block shows protocol 2 and the firmware build you flashed.
- [ ] HELLO's reset cause after a plain USB reset; then after pressing the board's reset button. Record both. (If the
      bootloader clears `MCUSR`, the cause reads 0 and a brown-out will boot as plain DISARMED: note it, see ARM_SAFETY §5.)
- [ ] Unplug the USB cable mid-bench and reconnect: the board boots DISARMED again.

## 11. No-motion startup verification  [P]

- [ ] Servo supply **off**. Move every joint **by hand** to the rest pose (`REST_DEG`: yaw 90°, shoulder 90°, elbow 90°,
      wrist 90°, gripper 40° in servo degrees). The first arm will drive every servo there at full speed.
- [ ] Person at the e-stop. Servo supply on. **Nothing may move** (servos are detached; an analog servo is limp).
      If anything moves, press the e-stop: FAIL — investigate before going on.
- [ ] Desktop → Robot arm → Controller link → connect: "Connected · Disarmed", servo output "not driven since boot".

## 12. Individual servo verification  [P]

Horns still **removed**.

- [ ] Arm deliberately (checklist, ARM, your name). Each servo goes to its rest angle — expected.
- [ ] One joint at a time, 2–5° moves with `ArmBridge` from a Python prompt (`connect()`, `arm(operator=…)`,
      `move_joints({...})` with `keepalive()` at ≥ 4 Hz): the right servo turns.
- [ ] E-stop: press → servo power drops (servos go limp), desktop shows "Emergency stop", hardware loop OPEN.

## 13. Direction verification  [P]

- [ ] For each joint, a +5° command turns it in the direction the kinematic model expects (`arm_sim.py`). Fix a
      reversed joint in the mounting or in `arm_sim.to_servo_angles`, never by editing limits.

## 14. Range verification  [P]  (V06)

- [ ] Servo supply off. Fit the horns so each joint sits at its rest angle; fasten.
- [ ] Lower `MAX_SLEW_DPS` to 30 in the sketch **and** in `arm_bridge.py` for this and the next sections; re-flash.
- [ ] Each joint, slow 5° steps towards each firmware limit; measure the clearance to its hard stop or any obstacle
      (V06). Too little clearance: narrow `LIMIT_MIN/MAX` (both files), re-flash, repeat.

## 15. Speed and repeatability checks  [P]  (V04, V08)

- [ ] V04 on one servo out of the arm (torque, no-load speed at your supply voltage).
- [ ] V08 repeatability at one waypoint (30 repeats), only after §14 passes.

## 16. Watchdog disconnection test  [P]  (V10)

- [ ] Slow move, then pull the USB cable: motion stops within 0.6 s (filmed at ≥ 120 fps); the arm holds.
- [ ] 10 trials, recorded in `templates/V10.json`.

## 17. Reconnection and deliberate re-arm  [P]  (V10)

- [ ] Reconnect the cable and start the host again: **nothing moves**; the desktop shows "Watchdog fault".
- [ ] Try to arm: refused. Acknowledge (your name): "Re-arm required", still nothing moves.
- [ ] Arm deliberately: the arm holds its current pose; the pre-fault target is **not** resumed.

## 18. Emergency-stop test  [P]  (V11)

- [ ] During a slow move press the e-stop: servo power drops; record the stopping time (scope on contact B and the bus)
      and what the arm does when it goes limp (drop distance).
- [ ] Release: nothing moves; the controller stays in ESTOP; acknowledging needs the loop closed for 0.1 s; then a
      deliberate arm. 10 trials.

## 19. Servo power isolation  [P] / [Q]  (V12)

- [ ] E-stop pressed: 0 V at every servo connector. Main supply off: 0 V, and the capacitor's discharge time.
- [ ] Write down what stays energised (USB 5 V to the board and the e-stop loop).

## 20. Controlled movement test  [P]  (V07, V09)

- [ ] Full range of each joint inside its limits, then combined moves, no load, `MAX_SLEW_DPS` 30.
- [ ] Watch for binding, cable snag, collisions with the base or table.
- [ ] Payload steps (V09) only after V04 shows the torque margin.
- [ ] Accuracy (V07) with `eng.arm_benchmark` (plan → sheet → supervised `execute` → measure → `analyse`).
- [ ] Gesture control last (V13): `python arm_demo.py --camera --dry-run` first, then `--camera --port <port>`.
- [ ] Restore `MAX_SLEW_DPS` only after everything above passes, and repeat §16–18 at the restored speed.

## 21. Data recording

- [ ] Every bench run: `--json` report + `--record <experiments dir>` (stored as "awaiting physical validation" for the
      arm — nothing moved).
- [ ] Every physical step: fill `docs/hardware/templates/<step>.json` (operator, date, instruments with calibration dates,
      conditions, measurements, evidence files such as videos and scope captures), score it with
      `python -m eng.arm_validation --score`, store it with `eng.arm_validation.record_to_store`. Only a PASS against a
      confirmed criterion becomes "hardware tested".
- [ ] Measured parameters into `eng.calibration` with method, equipment, uncertainty and date.

## 22. Fault recovery

For every latched fault: **stop, find the cause, then acknowledge, then arm deliberately.**

| Desktop shows | Likely cause | Before acknowledging |
|---|---|---|
| Watchdog fault | host stopped, cable, USB power saving, frozen window (dead man) | find why the host went silent |
| Emergency stop (loop OPEN) | button pressed, broken loop wire | release / repair the loop; it must read closed |
| Emergency stop (software) | someone pressed E-STOP | find out why |
| Hardware fault — brown-out | supply sagged (stall, undersized supply, bad connection) | check V05 before going on |
| Hardware fault — loop stalled | firmware bug or a blocking call | do not re-arm; report it |
| Re-arm required (host) | the host latched a refusal or a stale status | read the activity log for the reason |

Never acknowledge repeatedly to "make it work".

## 23. Safe shutdown

- [ ] Disarm (or press the e-stop), support the arm if it will drop, switch the servo supply off, then disconnect.
- [ ] Unplug the servo supply when leaving the arm unattended.

## 24. Validation sign-off

The arm may be described as validated for a stated use only when **every** step in `ARM_VALIDATION_SEQUENCE.md` that
applies has a PASS record against a criterion the owner confirmed, the e-stop and isolation steps passed, and the
records are stored. Sign-off record:

| Item | Value |
|---|---|
| Operator | |
| Date | |
| Board / revision / firmware build | |
| Servos | |
| Power supply | |
| Host commit | |
| Steps passed (V01–V13) | |
| Steps not applicable (and why) | |
| Open issues | |
| Signature | |

Until then `docs/VALIDATION.md` keeps the arm at "awaiting physical validation".
