# Robot arm: validation report (P5)

**Date:** 2026-12-28 · **Firmware:** protocol 2, build 200 · **Physical validation: NOT PERFORMED.**

This report separates what was verified, by which kind of evidence, from what was not. No row here is evidence
about the physical arm: no board has run this firmware for this project, no servo has been powered, nothing has been
measured. The physical sequence still to be performed, with its acceptance criteria, is
[`ARM_VALIDATION_SEQUENCE.md`](ARM_VALIDATION_SEQUENCE.md).

## Evidence classes

| Class | What it exercises | What it cannot show |
|---|---|---|
| Software test | host logic, protocol framing, the desktop link and view, scoring | anything about the firmware or the arm |
| Firmware model | `arm_bridge.FirmwareSim`, a line-by-line Python port of the sketch | that the C code does the same |
| Firmware logic, host-compiled | the sketch itself, compiled with g++ `-Wall -Wextra -Werror` against a stub of the Arduino API (`tests/firmware/`) | AVR-only code (reset-cause register, hardware watchdog), timing on the board, the Servo library's real pulses |
| AVR compile | the sketch builds for the Uno and Nano with the Arduino AVR core (CI job `firmware-avr`) | that it runs |
| Bench HIL | the firmware on the board, servo supply disconnected (`python -m eng.hil --port …`) | motion, servo power, the e-stop power contact — **not run** |
| Physical | the assembled arm with power and instruments | — **not run** |
| Qualified inspection | the electrical installation | — **not run** |

## Results

| Area | Evidence | Result | Where |
|---|---|---|---|
| Boot disarmed, no servo pulses, pulse written before attach | model; host-compiled | PASS | `tests/arm_scenarios.py`, `tests/test_arm_firmware_native.py::NativeBoot` |
| Resume vulnerability (valid frames after a watchdog fault) | model; host-compiled; **mutation test** (the protocol-1 behaviour compiled back into the sketch is caught by the scenario and by the bench) | PASS | `test_valid_frames_after_a_watchdog_fault_never_resume`, `Mutants` |
| Reconnect, stale, delayed, duplicated, out-of-order, other-session frames | model; host-compiled | PASS | shared scenarios (36 per firmware) |
| Deliberate arm: challenge single use, wrong/expired/replayed refused, operator required | model; host-compiled; software | PASS | shared scenarios, `Host` |
| E-stop latch (software and hardware loop), 0.1 s loop debounce, ack refused while open | model; host-compiled | PASS | shared scenarios |
| Hardware fault: stalled loop, impossible state | model; host-compiled | PASS | shared scenarios |
| Hardware fault: brown-out / watchdog reset cause | model only (AVR register compiled out on the host) | PASS (model) | `ModelOnly` |
| Out-of-range refused not clamped; malformed frames; rate limit; slew limit | model; host-compiled | PASS | shared scenarios |
| Every transition-table row (22) | model; host-compiled | PASS | `ModelConformance`, `NativeConformance` |
| Model and compiled sketch agree byte for byte on random traffic (12 seeds × 400 steps) | differential | PASS | `Differential` |
| Bench harness, 34 checks | model 34/34; host-compiled 34/34 | PASS | `python -m eng.hil --sim`, `--native` |
| Bench harness catches broken firmware (no watchdog, boots armed, resume bug, fast slew, servos at boot) | model; host-compiled | caught | `tests/test_eng_mechatronics.py`, `Mutants` |
| Host enforcement: fresh status, host watchdog, refusal latching, epochs, validation (NaN, inf, types, names) | software | PASS | `tests/test_arm_bridge.py::Host`, scenarios |
| Command paths: CLI (piped ARM refused before a port opens), benchmark execute, assistant tools | software | PASS | `tests/test_arm_safety_boundaries.py`, `tests/test_eng_arm_dynamics.py` |
| Desktop link and view: states from real replies, dead man, audit, dialogs, latch survives reconnect | software (offscreen Qt) + screenshots on the simulated controller | PASS | `tests/test_arm_controller_panel.py`, `docs/screenshots/arm-safety/` |
| Validation sequence: no evidence never passes; UNVERIFIED never passes | software | PASS | `tests/test_arm_validation.py` |
| AVR build for Uno and Nano | CI compile | see the `firmware-avr` job of the commit's `prometheus-tests` run | `.github/workflows/prometheus-tests.yml` |
| Firmware on a real board | bench HIL | **NOT RUN** (no hardware available to this project) | `ARM_BRINGUP.md` §9–10 |
| Motion, stopping, power isolation, measurements | physical | **NOT RUN** | `ARM_VALIDATION_SEQUENCE.md` V01–V13 |
| Electrical installation | qualified inspection | **NOT RUN** | `ARM_BRINGUP.md` §5 |

Test counts on 2026-12-28 (Linux, Python 3.13, g++ 13.3): `test_arm_bridge` 59, `test_arm_firmware_native` 42
(+44 subtests), `test_arm_safety_boundaries` 9, `test_arm_controller_panel` 13, `test_arm_validation` 14 (+13),
`test_arm_gesture` 18, `test_eng_mechatronics` 14, `test_eng_arm_dynamics` 23. The host-compiled tests skip (with the
reason) where no C++ compiler is installed.

## Known limits of this evidence

* The stub's `millis()` is driven by the test; the board's real loop timing, interrupt load and serial buffering are
  not modelled. The loop-stall and watchdog tests prove the logic, not the board's timing.
* The stub's Servo records pulse widths; whether a given servo holds, drifts or jumps at attach is **UNVERIFIED**.
* The AVR reset-cause path (`MCUSR`) and the 250 ms hardware watchdog are compiled only on the AVR build; no test
  executes them.
* The simulated controller in the desktop is the Python model in real time: screenshots of it show the interface,
  not an arm.

## Release readiness

Software and firmware logic: complete and tested at the levels above. Physical: **not validated**; the arm must not be
described as safe, tested on hardware or validated until the [P] and [Q] steps have PASS records.
