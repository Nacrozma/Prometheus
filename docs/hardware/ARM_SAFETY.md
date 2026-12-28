# Robot arm: safety architecture (P5)

**Status (2026-12-28).** Implemented and tested in software only. Nothing described here has run on a board, moved
a servo or been measured. This is not a certified or safety-rated system: the controller is a hobby
microcontroller (Arduino Uno/Nano, no safety integrity level), the servos are open-loop hobby servos, and the
software stops described below are *functional* stops, not safety functions in the sense of ISO 13849 or IEC 62061.
The only stop that removes energy is the physical e-stop contact in the servo supply. What has and has not been
verified is listed per evidence class in [`ARM_VALIDATION_REPORT.md`](ARM_VALIDATION_REPORT.md); the physical
sequence still to be performed is [`ARM_VALIDATION_SEQUENCE.md`](ARM_VALIDATION_SEQUENCE.md); bring-up is
[`ARM_BRINGUP.md`](ARM_BRINGUP.md).

## 1. What changed in P5, and why

The protocol-1 firmware had a resume vulnerability: after the watchdog stopped the arm (`STATE_LINK_LOST`),
the next valid frame of any kind set the state back to OK, so a reconnecting host, a delayed frame in a buffer
or even a status poll restarted motion toward the last target. The old test `test_link_recovers_after_a_watchdog_stop`
asserted that behaviour as a feature. Other weaknesses found in the assessment:

| Weakness (protocol 1) | Where | Fixed by |
|---|---|---|
| Any valid frame after link loss resumed motion | `handleFrame` (`if (state == STATE_LINK_LOST) state = STATE_OK;`) and `FirmwareSim.feed` | latched COMM_FAULT; session destroyed; HELLO + ACK_FAULT + arm handshake (T10, T16–T18) |
| Servos attached and driven to `REST_DEG` in `setup()`: a jump at every power-up | `setup()` | boot DISARMED, servos detached, no pulses (T01) |
| Out-of-range angles silently clamped | `handleFrame` | the whole frame is refused with `out_of_range` (T09) |
| `GET_STATUS` fed the watchdog | `handleFrame` | read-only; only accepted motion frames feed it |
| `CLEAR_ESTOP` was a one-frame arm | protocol | retired, always refused (T22); arming is a 3-step handshake |
| No sessions or sequence numbers: stale, duplicated or replayed frames were valid | protocol | session id + strictly increasing sequence (T09, T16) |
| `arm_demo.py` accepted a piped "ARM" | `arm_demo.py` | an interactive terminal and a typed name are required |
| The host never noticed the controller leaving ARMED | `ArmBridge` | fresh-status rule, host watchdog, latched host fault, motion epochs |

## 2. Layers, from the one that cuts power to the one that asks

| Layer | What it does | Stop category (IEC 60204-1) | Implemented | Verified |
|---|---|---|---|---|
| Physical e-stop, contact A in the servo supply | removes servo power | 0 (uncontrolled stop by removal of power) | wiring design in `ARM_BRINGUP.md` §5 | **no** (as-built wiring unknown) |
| Hardware e-stop loop, contact B on D2 (NC to GND, `INPUT_PULLUP`) | firmware latches ESTOP; refuses ACK while open and until closed 0.1 s | 2 (pose held, power on) | firmware | model, compiled sketch; not on a board |
| Firmware state machine | boot disarmed, sessions, challenge, watchdog, latches, limits, slew | 2 | `arduino/arm_controller/arm_controller.ino` | model, compiled sketch, AVR compile in CI |
| AVR hardware watchdog (`WDTO_250MS`) | resets a hung board; after the reset it boots into HARDWARE FAULT (if the bootloader keeps the cause) | — | firmware, AVR only | compile only |
| Host (`arm_bridge.ArmBridge`) | refuses motion without a fresh ARMED status; host watchdog; latches its own fault; epochs | 2 | `arm_bridge.py` | model, compiled sketch |
| Desktop (Robot arm → Controller link) | shows the real state; E-STOP, Disarm, Acknowledge, deliberate Arm; **no motion**; dead man | — | `app/services/arm_link.py`, `app/ui/pages/arm_controller.py` | offscreen tests, screenshots on the simulated controller |
| Assistant | no tool can connect, arm, acknowledge or move; shell is approval-gated and arming needs a terminal | — | `prometheus.py` | `tests/test_arm_safety_boundaries.py` |

A software e-stop (desktop button, `CMD_ESTOP`) is **not** power isolation: the servos keep holding their pose with
power applied, so a jammed finger stays jammed. Treat the arm as energised whenever the servo supply is on.

## 3. States

| Firmware state | Code | Desktop label | Meaning | Leaves by |
|---|---|---|---|---|
| (no link) | — | **Disconnected** | no controller status; the arm's state is unknown | connect |
| DISARMED | 3 | **Connected · Disarmed** | motion refused; servos detached since boot, or holding the last pose | deliberate arm |
| DISARMED, challenge out | 3 + flag | **Arming** | a single-use challenge is valid for 3 s | ARM_CONFIRM, expiry, wrong answer |
| ARMED | 0 | **Armed · Idle** / **Moving** | accepts motion from the current session; slew limited | DISARM, ESTOP, watchdog, faults |
| COMM_FAULT | 1 | **Watchdog fault** | latched: no accepted motion frame for 0.5 s, or a new session while armed; pose held; session destroyed | HELLO + ACK_FAULT → DISARMED (re-arm required) |
| ESTOP | 2 | **Emergency stop** | latched: software ESTOP or the hardware loop opened; pose held | loop closed 0.1 s + ACK_FAULT → DISARMED |
| HW_FAULT | 4 | **Hardware fault** | latched: brown-out/watchdog reset, control loop stalled > 0.1 s, impossible state | ACK_FAULT after inspection → DISARMED |
| DISARMED after a fault | 3 | **Re-arm required** | the latch was acknowledged; nothing moves until a person arms deliberately | deliberate arm |
| host fault | — | **Re-arm required** | the host latched its own fault (link silence, refusal, controller left ARMED, frozen window) | ACK_FAULT (host) + arm |

Every label comes from `arm_bridge.describe_state`, computed only from what the host has actually received. No
state is shown in "OK" green: armed is solar amber (energised, a hazard), disarmed is neutral, faults are red.
Every explanation ends with "Servo power is not measured".

### Transition table

Both the Python model and the compiled sketch are checked against every row
(`tests/test_arm_firmware_native.py`, `_Conformance`); adding a row without a test fails the suite.

<!-- BEGIN TRANSITIONS (generated from arm_bridge.TRANSITIONS; do not edit by hand) -->
| # | From | Event | To | Condition | Who |
|---|---|---|---|---|---|
| T01 | boot | power-up or reset | **disarmed** | servos detached; the reset cause is not a brown-out or watchdog reset | - |
| T02 | boot | power-up or reset | **hardware fault** | the board reports a brown-out or watchdog reset (AVR, if the bootloader keeps the cause) | - |
| T03 | disarmed | HELLO | **disarmed** | a new session; older frames are void | host |
| T04 | disarmed | ARM_REQUEST | **disarmed** | valid session and e-stop loop closed: a single-use challenge is issued (arming) | person via host |
| T05 | disarmed | ARM_CONFIRM with the fresh challenge | **armed** | within 3 s, e-stop loop closed; holds the current pose (first arm: rest pose) | person via host |
| T06 | disarmed | ARM_CONFIRM with a wrong, old or expired challenge | **disarmed** | refused; the challenge is void | - |
| T07 | disarmed | SET_ANGLES / HEARTBEAT | **disarmed** | refused (not armed) | - |
| T08 | armed | SET_ANGLES within limits | **armed** | moving toward the target at the slew limit | host |
| T09 | armed | SET_ANGLES out of range / too fast / stale / other session | **armed** | refused; the target is unchanged | - |
| T10 | armed | no accepted motion frame for 0.5 s | **communication fault** | latched; pose held; session destroyed | - |
| T11 | armed | HELLO | **communication fault** | latched (a restarted or second host) | - |
| T12 | armed | DISARM | **disarmed** | pose held | host or person |
| T13 | any | ESTOP | **e-stop** | latched; pose held; always accepted | host or person |
| T14 | any | hardware e-stop loop opens | **e-stop** | latched; pose held | person or wiring fault |
| T15 | armed | control loop stalled > 0.1 s | **hardware fault** | latched; pose held | - |
| T16 | communication fault | any frame of the old session | **communication fault** | refused (no session) | - |
| T17 | communication fault | HELLO | **communication fault** | a new session; still latched | host |
| T18 | communication fault | ACK_FAULT in the new session | **disarmed** | re-arm required: the arm handshake is next | person via host |
| T19 | e-stop | SET_ANGLES / HEARTBEAT / ARM_REQUEST | **e-stop** | refused | - |
| T20 | e-stop | ACK_FAULT | **disarmed** | only with the hardware loop closed for 0.1 s; re-arm required | person via host |
| T21 | hardware fault | ACK_FAULT | **disarmed** | after inspection; re-arm required | person via host |
| T22 | any | CLEAR_ESTOP (protocol 1) | **unchanged** | refused (retired) | - |
<!-- END TRANSITIONS -->

## 4. Protocol 2

Framing is unchanged from protocol 1: `0xA5 | LEN | CMD | payload | CRC-8` (poly 0x07 over LEN, CMD and payload),
115200 baud, at most 16 payload bytes. The command and reply list is in the `arm_bridge.py` docstring; constants
are checked against the sketch by `tests/test_arm_bridge.py::SketchParity`.

* **Session.** `HELLO` returns a new random 16-bit session id (xorshift32, seeded from two floating analog inputs and
  `micros()` at boot). Motion, `ARM_REQUEST`, `ARM_CONFIRM` and `ACK_FAULT` carry it. A COMM_FAULT sets the session to
  0, so no frame sent before the fault can ever be accepted again.
* **Sequence.** Motion frames carry a 32-bit sequence number that must strictly increase within the session:
  duplicates, replays and out-of-order frames are refused (`stale_seq`).
* **Deliberate arm.** `ARM_REQUEST` → a single-use 16-bit challenge, valid 3 s → `ARM_CONFIRM` echoing it. A wrong
  answer voids the challenge. The host requires a named operator; the desktop also requires a checklist and the
  typed word ARM. The challenge protects against stale and accidental frames, **not** against an attacker with
  access to the serial port (who could simply answer it): physical access to the USB port is trusted.
* **Freshness.** The host refuses to send motion unless it holds a controller status younger than 0.5 s that says
  ARMED, and it mirrors the firmware watchdog (no motion frame sent for 0.5 s → host fault).
* **Rate.** Motion frames faster than one per 10 ms are refused (`rate_limit`).
* **Refusals** always answer with `REFUSED (command, reason)`:


<!-- BEGIN REASONS (generated from arm_bridge.REASON_TEXT; do not edit by hand) -->
| Code | Name | What the operator is told |
|---|---|---|
| 1 | `no_session` | no session: send HELLO first (a communication fault destroys the session) |
| 2 | `wrong_session` | the frame belongs to another session (stale or from another host) |
| 3 | `stale_seq` | duplicate, replayed or out-of-order frame (sequence number not newer) |
| 4 | `not_armed` | the arm is not armed |
| 5 | `estop_active` | the e-stop is latched: acknowledge it, then arm deliberately |
| 6 | `estop_loop_open` | the hardware e-stop loop is open (button pressed or wire broken), or closed for less than 0.1 s |
| 7 | `fault_latched` | a fault is latched: acknowledge it, then arm deliberately |
| 8 | `no_challenge` | no arm challenge outstanding: request one first |
| 9 | `bad_challenge` | wrong challenge (it is now void): request a new one |
| 10 | `challenge_expired` | the challenge expired (3 s): request a new one |
| 11 | `out_of_range` | an angle is outside the joint limits; the whole command was refused |
| 12 | `bad_length` | malformed frame (wrong payload length) |
| 13 | `rate_limit` | angle commands arrive faster than one per 10 ms |
| 14 | `unknown_command` | unknown command |
| 15 | `obsolete_command` | protocol 1 command (single-frame arm) is retired |
| 16 | `not_faulted` | nothing to acknowledge |
| 17 | `already_armed` | already armed |
<!-- END REASONS -->

## 5. E-stop and power review (P5 §4)

What exists is a *design* (`ARM_BRINGUP.md` §5, unchanged in principle since it was written). The as-built wiring of
the owner's arm is not known to this project and has not been inspected: every "verified" column below is **no**.

| Element | Design | Fail-safe? | Verified |
|---|---|---|---|
| Software e-stop (desktop button, `CMD_ESTOP`) | latches ESTOP; pose held, servos powered | no — needs a working link and firmware | model + compiled sketch only |
| Firmware e-stop (hardware loop on D2) | NC contact B to GND with the internal pull-up: a press **or a broken wire** reads HIGH → ESTOP | yes for open circuits; **no** for a short across D2–GND (masks a press) | model + compiled sketch only |
| Physical e-stop circuit | 2-NC mushroom-head e-stop; contact A in series with the servo +6 V (or a contactor coil rated for it) | yes: opening the contact removes power, wire breaks remove power | **no** |
| Servo power isolation | contact A; fuse on the supply output | — | **no** (V11, V12) |
| Main isolation | the supply's own switch / mains plug | — | **no** |
| What stays energised with the e-stop pressed | the Arduino (USB 5 V), its regulator and the e-stop loop; the bulk capacitor until it discharges | — | **no** (V12 measures it) |

Assessment of the NC loop as designed: contact B gives the software a second, independent indication of the
physical stop and makes a cut wire stop the arm, which is the right failure direction. It is single-channel and
unmonitored: a short between D2 and GND, a welded contact or a wrong `USE_ESTOP_INPUT` setting would hide a
pressed button from the firmware. That is acceptable only because contact A, not the firmware, is the stop that
removes energy. With `USE_ESTOP_INPUT 1` and no loop wired, the arm never arms (fail-safe default).

Unresolved, to be closed by the owner (each is a step in `ARM_VALIDATION_SEQUENCE.md`): contact A actually cuts
the servo supply (V11, V12); stopping time and arm drop when power is cut (V11); supply holds up under stall
without resetting the board (V05); the bulk capacitor's discharge time (V12); the bootloader preserves the reset
cause (AVR `MCUSR`; Optiboot may clear it, so a brown-out may then boot as plain DISARMED — HELLO reports the raw
cause so it can be checked during bring-up).

## 6. Startup and servo behaviour (P5 §5)

* **Boot:** DISARMED, servos detached: no pulse on any servo pin until the first arm. An analog hobby servo
  without pulses does not hold; a digital servo may hold its last position or not — **UNVERIFIED** for the servos
  actually fitted.
* **First arm after boot:** the firmware writes the rest-pose pulse width first, then attaches (no default 1500 µs
  pulse in between, tested). The servo then moves from wherever it physically is to `REST_DEG` **at its own speed,
  not slew limited**, because an open-loop servo's position is unknown to the firmware. Mitigation: place the arm
  at the rest pose by hand with the servo supply off before the first arm (bring-up §11). No auto-homing exists.
* **Later arms** hold the current commanded pose: nothing moves at arm time, and nothing planned before a fault
  resumes (the pre-fault target is discarded, tested).
* **Ranges** (`LIMITS_DEG`, degrees, servo frame): yaw 0–180, shoulder 0–180, elbow 0–180, wrist 0–180, gripper 10–100.
  These are the servos' electrical range, **not** measured mechanical limits of the arm: **UNVERIFIED** until V06.
* **Validation:** the host rejects NaN, ±inf, booleans, strings, wrong counts and out-of-range values before
  encoding (`check_angles`, `ValueError`); the wire format (unsigned tenths of a degree) cannot carry NaN; the
  firmware refuses any out-of-range joint and the whole frame with it.
* **Slew:** 90 °/s per joint, applied every 10 ms. A property of the commanded signal: the servo's real speed,
  overshoot and load behaviour are **UNVERIFIED** (V04, V09).
* **Open loop:** reported angles are what the firmware commands. Nothing measures joint position, servo current or
  supply voltage, so no software layer can detect a stall, a collision, a slipped horn or a dropped arm.

## 7. Command paths (P5 §6)

| Path | Can arm? | Can move? | Enforcement |
|---|---|---|---|
| `arm_demo.py --port` (gesture or synthetic) | yes, with an interactive terminal, typed ARM and a name | yes, through `ArmBridge` | stops for good on any `ArmSafetyError`, never re-arms; e-stops on exit (`tests/test_arm_safety_boundaries.py`) |
| `eng.arm_benchmark.execute` | no (needs an armed bridge) | yes, one supervised move per confirmation | refuses loudly on an unarmed or faulted bridge; e-stops at the end (`tests/test_eng_arm_dynamics.py`) |
| `python -m eng.hil --port` | yes, as part of the bench | small test moves | only with `--servo-power-disconnected`; e-stops at the end |
| Desktop → Controller link | yes: checklist + ARM + name, audited | **no motion command exists** | dead man: a frozen window stops heartbeats → watchdog fault (`tests/test_arm_controller_panel.py`) |
| Desktop → Simulation studio | no | no (simulation only) | never opens a port |
| Assistant tools | no | no | no arm tool exists; `engineering_lab hil_simulation` runs the model only |
| Assistant `execute_shell` | approval required for each command; a piped ARM is refused (no terminal) | — | `DANGEROUS_TOOLS`; arm files are workspace-protected |

## 8. Residual risks

1. The controller is not safety-rated; every software stop depends on firmware correctness and a working board.
2. A held pose is powered: pinch points stay closed under software stops (only contact A releases them).
3. The first arm after power-up moves each joint to the rest pose at full servo speed (section 6).
4. Removing power may drop the arm (V11 measures how far).
5. The e-stop loop is single-channel and unmonitored (section 5).
6. Supply sag can reset the board mid-motion; whether that is detected depends on the bootloader (section 5).
7. Open-loop servos: collisions and stalls are invisible to the software.
8. The serial port is trusted: anything with access to it can drive the protocol.
