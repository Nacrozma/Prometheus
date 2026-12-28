// arm_controller.ino - firmware for the Prometheus hobby arm, protocol version 2 (P5, 2026-12-28).
//
// *** NOT COMPILED OR RUN ON A BOARD BY ITS AUTHOR. Bring-up and validation: docs/hardware/ARM_BRINGUP.md ***
// What has been verified, and how: docs/hardware/ARM_SAFETY.md and docs/hardware/ARM_VALIDATION_REPORT.md.
//   * CI compiles this sketch for the Arduino Uno and Nano with arduino-cli (avr-gcc): it builds, nothing more;
//   * tests/test_arm_firmware_native.py compiles THIS FILE on the host with a stub of the Arduino API
//     (tests/firmware/) and runs the safety scenarios and a differential comparison against the Python model
//     (arm_bridge.FirmwareSim). That tests the C logic, not the board, the servos or the wiring.
// Servos need their OWN 5-6 V supply with a common ground; never power them from the Arduino's 5V pin.
//
// Safety design (state machine and transition table: docs/hardware/ARM_SAFETY.md):
//   * boots DISARMED with the servos DETACHED (no pulses): the firmware commands no position at power-up;
//   * motion needs a deliberate arm: HELLO (new session) -> ARM_REQUEST (fresh single-use challenge) ->
//     ARM_CONFIRM (echoes the challenge within ARM_WINDOW_MS). No single frame, stale or replayed, can arm;
//   * motion frames carry the session id and a strictly increasing sequence number: frames from an older
//     session, duplicates, replays and out-of-order frames are refused;
//   * watchdog: while ARMED, no accepted motion frame for WATCHDOG_MS -> COMM_FAULT, latched. The session is
//     destroyed, so nothing sent before the fault can be accepted later. Reconnecting, valid frames, repeated
//     frames: none of them clears it. Clearing needs a new session (HELLO), ACK_FAULT, then the arm handshake;
//   * software ESTOP (any session, always accepted) and the hardware e-stop loop latch ESTOP;
//   * HW_FAULT latches on a watchdog/brown-out reset (when the bootloader preserves the reset cause), a stalled
//     control loop or an impossible internal state;
//   * out-of-range angles are REFUSED (the whole frame), never clamped; joint speed is slew limited;
//   * every refusal answers with RSP_REFUSED (command, reason) so the operator can see why.
// ESTOP, DISARMED and the faults stop MOTION: once attached, servos stay powered and HOLD their last
// commanded pose (an IEC 60204-1 category 2 stop). Only the e-stop contact on the servo supply removes power
// (category 0). Servo positions are open loop: reported angles are what the firmware COMMANDS, not a measurement.

#include <Servo.h>
#if defined(__AVR__)
#include <avr/wdt.h>
#endif

const uint8_t SOF = 0xA5;
const uint8_t MAX_PAYLOAD = 16;
const uint8_t PROTOCOL_VERSION = 2;
const uint16_t FIRMWARE_BUILD = 200;                              // bump on every change to this file
const uint8_t CRC_POLY = 0x07;
const uint8_t NUM_JOINTS = 5;

// host -> arm
const uint8_t CMD_SET_ANGLES = 0x01;    // session u16, seq u32, 5 x u16 (0.1 deg)
const uint8_t CMD_HEARTBEAT = 0x02;     // session u16, seq u32
const uint8_t CMD_ESTOP = 0x03;         // empty; always accepted
const uint8_t CMD_CLEAR_ESTOP = 0x04;   // RETIRED (protocol 1 single-frame arm): always refused
const uint8_t CMD_GET_STATUS = 0x05;    // empty; read-only, does not feed the watchdog
const uint8_t CMD_HELLO = 0x06;         // empty; opens a new session
const uint8_t CMD_ARM_REQUEST = 0x07;   // session u16
const uint8_t CMD_ARM_CONFIRM = 0x08;   // session u16, challenge u16
const uint8_t CMD_ACK_FAULT = 0x09;     // session u16
const uint8_t CMD_DISARM = 0x0A;        // empty; always accepted
// arm -> host
const uint8_t RSP_STATUS = 0x85;        // state, flags, last_fault, rejected, 5 x u16
const uint8_t RSP_REFUSED = 0x86;       // cmd, reason
const uint8_t RSP_HELLO = 0x87;         // version, session u16, reset_cause, build u16
const uint8_t RSP_CHALLENGE = 0x88;     // session u16, challenge u16
const uint8_t RSP_ACK = 0x89;           // cmd

const unsigned long WATCHDOG_MS = 500;
const unsigned long ARM_WINDOW_MS = 3000;
const unsigned long MIN_CMD_INTERVAL_MS = 10;
const unsigned long ESTOP_CLEAR_STABLE_MS = 100;
const unsigned long LOOP_STALL_MS = 100;
const float MAX_SLEW_DPS = 90.0;
#define USE_ESTOP_INPUT 1                                         // 1: hardware e-stop loop required (fail-safe default)
#define USE_HW_WATCHDOG 1                                         // AVR watchdog: a hung loop resets the board (boots disarmed)
const uint8_t ESTOP_PIN = 2;                                      // NC contact between this pin and GND; open loop = stop

const uint8_t PINS[NUM_JOINTS] = {3, 5, 6, 9, 10};              // yaw, shoulder, elbow, wrist, gripper (PWM-capable pins)
const int LIMIT_MIN[NUM_JOINTS] = {0, 0, 0, 0, 10};
const int LIMIT_MAX[NUM_JOINTS] = {180, 180, 180, 180, 100};
const float REST_DEG[NUM_JOINTS] = {90, 90, 90, 90, 40};        // the pose commanded at the FIRST arm: place the arm there

enum State : uint8_t { STATE_ARMED = 0, STATE_COMM_FAULT = 1, STATE_ESTOP = 2, STATE_DISARMED = 3, STATE_HW_FAULT = 4 };
enum Fault : uint8_t { FAULT_NONE = 0, FAULT_WATCHDOG = 1, FAULT_SESSION_REPLACED = 2, FAULT_SOFTWARE_ESTOP = 3,
                       FAULT_ESTOP_LOOP = 4, FAULT_BROWNOUT_RESET = 5, FAULT_WATCHDOG_RESET = 6, FAULT_LOOP_STALL = 7,
                       FAULT_INTERNAL = 8 };
enum Reason : uint8_t { R_NO_SESSION = 1, R_WRONG_SESSION = 2, R_STALE_SEQ = 3, R_NOT_ARMED = 4, R_ESTOP_ACTIVE = 5,
                        R_ESTOP_LOOP_OPEN = 6, R_FAULT_LATCHED = 7, R_NO_CHALLENGE = 8, R_BAD_CHALLENGE = 9,
                        R_CHALLENGE_EXPIRED = 10, R_OUT_OF_RANGE = 11, R_BAD_LENGTH = 12, R_RATE_LIMIT = 13,
                        R_UNKNOWN_COMMAND = 14, R_OBSOLETE_COMMAND = 15, R_NOT_FAULTED = 16, R_ALREADY_ARMED = 17 };
const uint8_t FLAG_MOVING = 0x01, FLAG_ATTACHED = 0x02, FLAG_LOOP_OPEN = 0x04, FLAG_CHALLENGE = 0x08, FLAG_SESSION = 0x10;

Servo servos[NUM_JOINTS];
float current[NUM_JOINTS];
float target[NUM_JOINTS];
State state = STATE_DISARMED;                                    // nothing moves until the deliberate arm
uint8_t lastFault = FAULT_NONE;
uint8_t resetCause = 0;                                           // raw MCUSR at boot (0 when the bootloader cleared it)
bool attached = false;
uint16_t session = 0;                                             // 0 = no session
uint32_t lastSeq = 0;
uint16_t challenge = 0;                                           // 0 = none outstanding
unsigned long challengeMs = 0;
unsigned long lastMotionMs = 0;
unsigned long lastAnglesMs = 0;
bool anglesSeen = false;
unsigned long lastTickMs = 0;
unsigned long loopLastOpenMs = 0;                                // last time the e-stop loop read open (debounce)
uint8_t rejected = 0;
uint32_t rngState = 0x9E3779B9UL;

uint8_t buf[MAX_PAYLOAD + 4];
uint8_t n = 0;

bool estopInputOpen();                                            // prototypes (the Arduino IDE would generate them)
void latch(State s, uint8_t fault);

uint8_t crc8(const uint8_t *data, uint8_t len) {
  uint8_t crc = 0;
  for (uint8_t i = 0; i < len; i++) {
    crc ^= data[i];
    for (uint8_t b = 0; b < 8; b++) {
      crc = (crc & 0x80) ? (uint8_t)((crc << 1) ^ CRC_POLY) : (uint8_t)(crc << 1);
    }
  }
  return crc;
}

uint16_t rnd16() {                                                // xorshift32; ids need to differ, not to be secret
  uint16_t v = 0;
  while (v == 0) {
    rngState ^= rngState << 13;
    rngState ^= rngState >> 17;
    rngState ^= rngState << 5;
    v = (uint16_t)(rngState >> 8);
  }
  return v;
}

uint16_t rd16(const uint8_t *p) { return (uint16_t)p[0] | ((uint16_t)p[1] << 8); }
uint32_t rd32(const uint8_t *p) { return (uint32_t)rd16(p) | ((uint32_t)rd16(p + 2) << 16); }

void sendFrame(uint8_t cmd, const uint8_t *payload, uint8_t len) {
  uint8_t body[2 + MAX_PAYLOAD];
  body[0] = len;
  body[1] = cmd;
  for (uint8_t i = 0; i < len; i++) body[2 + i] = payload[i];
  Serial.write(SOF);
  Serial.write(body, len + 2);
  Serial.write(crc8(body, len + 2));
}

void refuse(uint8_t cmd, uint8_t reason) {
  if (rejected < 255) rejected++;
  uint8_t p[2] = {cmd, reason};
  sendFrame(RSP_REFUSED, p, 2);
}

void ack(uint8_t cmd) { sendFrame(RSP_ACK, &cmd, 1); }

void writeServo(uint8_t i, float deg) {
  servos[i].writeMicroseconds(500 + (int)(deg * 2000.0 / 180.0 + 0.5));
}

bool moving() {
  for (uint8_t i = 0; i < NUM_JOINTS; i++) {
    float d = target[i] - current[i];
    if (d > 0.05 || d < -0.05) return true;
  }
  return false;
}

void sendStatus() {
  uint8_t p[4 + NUM_JOINTS * 2];
  p[0] = state;
  p[1] = (moving() ? FLAG_MOVING : 0) | (attached ? FLAG_ATTACHED : 0) | (estopInputOpen() ? FLAG_LOOP_OPEN : 0) |
         (challenge ? FLAG_CHALLENGE : 0) | (session ? FLAG_SESSION : 0);
  p[2] = lastFault;
  p[3] = rejected;
  for (uint8_t i = 0; i < NUM_JOINTS; i++) {
    uint16_t tenths = (uint16_t)(current[i] * 10.0 + 0.5);
    p[4 + i * 2] = tenths & 0xFF;
    p[5 + i * 2] = tenths >> 8;
  }
  sendFrame(RSP_STATUS, p, sizeof(p));
}

void holdHere() {
  for (uint8_t i = 0; i < NUM_JOINTS; i++) target[i] = current[i];
}

bool estopInputOpen() {
#if USE_ESTOP_INPUT
  return digitalRead(ESTOP_PIN) == HIGH;                          // pull-up: a closed loop reads LOW
#else
  return false;
#endif
}

// Every way into a latched fault goes through here: hold the pose, drop any challenge, record why.
void latch(State s, uint8_t fault) {
  state = s;
  lastFault = fault;
  challenge = 0;
  holdHere();
  if (s == STATE_COMM_FAULT) {                                    // nothing from the old session may count again
    session = 0;
    lastSeq = 0;
  }
}

bool sessionOk(uint8_t cmd, const uint8_t *payload, uint8_t len, uint8_t need) {
  if (len != need) { refuse(cmd, R_BAD_LENGTH); return false; }
  if (session == 0) { refuse(cmd, R_NO_SESSION); return false; }
  if (rd16(payload) != session) { refuse(cmd, R_WRONG_SESSION); return false; }
  return true;
}

uint8_t notArmedReason() {
  if (state == STATE_ESTOP) return R_ESTOP_ACTIVE;
  if (state == STATE_COMM_FAULT || state == STATE_HW_FAULT) return R_FAULT_LATCHED;
  return R_NOT_ARMED;
}

void handleMotion(uint8_t cmd, const uint8_t *payload, uint8_t len, unsigned long now) {
  uint8_t need = (cmd == CMD_SET_ANGLES) ? 6 + NUM_JOINTS * 2 : 6;
  if (!sessionOk(cmd, payload, len, need)) return;
  uint32_t seq = rd32(payload + 2);
  if (seq <= lastSeq) { refuse(cmd, R_STALE_SEQ); return; }      // duplicate, replay or out of order
  lastSeq = seq;
  if (state != STATE_ARMED) { refuse(cmd, notArmedReason()); return; }
  if (cmd == CMD_HEARTBEAT) { lastMotionMs = now; return; }
  if (anglesSeen && now - lastAnglesMs < MIN_CMD_INTERVAL_MS) { refuse(cmd, R_RATE_LIMIT); return; }
  float deg[NUM_JOINTS];
  for (uint8_t i = 0; i < NUM_JOINTS; i++) {
    deg[i] = rd16(payload + 6 + i * 2) / 10.0;
    if (deg[i] < LIMIT_MIN[i] || deg[i] > LIMIT_MAX[i]) { refuse(cmd, R_OUT_OF_RANGE); return; }   // the firmware does not trust the host
  }
  for (uint8_t i = 0; i < NUM_JOINTS; i++) target[i] = deg[i];
  lastAnglesMs = now;
  anglesSeen = true;
  lastMotionMs = now;
}

void handleFrame(uint8_t cmd, const uint8_t *payload, uint8_t len, unsigned long now) {
  switch (cmd) {
    case CMD_SET_ANGLES:
    case CMD_HEARTBEAT:
      handleMotion(cmd, payload, len, now);
      break;
    case CMD_ESTOP:                                               // the safe direction is never refused
      if (state != STATE_ESTOP) latch(STATE_ESTOP, FAULT_SOFTWARE_ESTOP);
      ack(cmd);
      break;
    case CMD_DISARM:
      if (state == STATE_ARMED) { state = STATE_DISARMED; holdHere(); }
      challenge = 0;
      ack(cmd);
      break;
    case CMD_GET_STATUS:
      sendStatus();
      break;
    case CMD_HELLO: {
      if (state == STATE_ARMED) latch(STATE_COMM_FAULT, FAULT_SESSION_REPLACED);   // another (or a restarted) host
      uint16_t s = rnd16();
      while (s == session) s = rnd16();
      session = s;
      lastSeq = 0;
      challenge = 0;
      uint8_t p[6] = {PROTOCOL_VERSION, (uint8_t)(session & 0xFF), (uint8_t)(session >> 8), resetCause,
                      (uint8_t)(FIRMWARE_BUILD & 0xFF), (uint8_t)(FIRMWARE_BUILD >> 8)};
      sendFrame(RSP_HELLO, p, 6);
      break;
    }
    case CMD_ARM_REQUEST:
      if (!sessionOk(cmd, payload, len, 2)) return;
      if (state == STATE_ARMED) { refuse(cmd, R_ALREADY_ARMED); return; }
      if (state != STATE_DISARMED) { refuse(cmd, notArmedReason()); return; }
      if (estopInputOpen()) { refuse(cmd, R_ESTOP_LOOP_OPEN); return; }
      {
        challenge = rnd16();
        challengeMs = now;
        uint8_t p[4] = {(uint8_t)(session & 0xFF), (uint8_t)(session >> 8), (uint8_t)(challenge & 0xFF), (uint8_t)(challenge >> 8)};
        sendFrame(RSP_CHALLENGE, p, 4);
      }
      break;
    case CMD_ARM_CONFIRM:
      if (!sessionOk(cmd, payload, len, 4)) return;
      if (state != STATE_DISARMED) { refuse(cmd, state == STATE_ARMED ? (uint8_t)R_ALREADY_ARMED : notArmedReason()); return; }
      if (challenge == 0) { refuse(cmd, R_NO_CHALLENGE); return; }
      if (now - challengeMs > ARM_WINDOW_MS) { challenge = 0; refuse(cmd, R_CHALLENGE_EXPIRED); return; }
      if (rd16(payload + 2) != challenge) { challenge = 0; refuse(cmd, R_BAD_CHALLENGE); return; }   // single use, even when wrong
      if (estopInputOpen()) { challenge = 0; refuse(cmd, R_ESTOP_LOOP_OPEN); return; }
      challenge = 0;
      if (!attached) {                                            // first arm since boot: start driving at the rest pose
        for (uint8_t i = 0; i < NUM_JOINTS; i++) {
          current[i] = target[i] = REST_DEG[i];
          writeServo(i, current[i]);                              // set the pulse BEFORE attach: no default 1500 us pulse
          servos[i].attach(PINS[i]);
        }
        attached = true;
      }
      holdHere();                                                 // arming never resumes an old target
      state = STATE_ARMED;
      lastFault = FAULT_NONE;
      lastMotionMs = now;
      anglesSeen = false;
      ack(cmd);
      break;
    case CMD_ACK_FAULT:
      if (!sessionOk(cmd, payload, len, 2)) return;
      if (state != STATE_COMM_FAULT && state != STATE_ESTOP && state != STATE_HW_FAULT) { refuse(cmd, R_NOT_FAULTED); return; }
      if (estopInputOpen() || now - loopLastOpenMs < ESTOP_CLEAR_STABLE_MS) { refuse(cmd, R_ESTOP_LOOP_OPEN); return; }
      state = STATE_DISARMED;                                     // still not armed: the handshake is next
      ack(cmd);
      break;
    case CMD_CLEAR_ESTOP:
      refuse(cmd, R_OBSOLETE_COMMAND);
      break;
    default:
      refuse(cmd, R_UNKNOWN_COMMAND);
      break;
  }
}

void shift(uint8_t k) {
  if (k >= n) { n = 0; return; }
  memmove(buf, buf + k, n - k);
  n -= k;
}

void parse(unsigned long now) {
  while (true) {
    uint8_t i = 0;
    while (i < n && buf[i] != SOF) i++;
    if (i > 0) shift(i);
    if (n < 2) return;
    uint8_t len = buf[1];
    if (len > MAX_PAYLOAD) { shift(1); continue; }
    if (n < len + 4) return;
    if (crc8(buf + 1, len + 2) == buf[len + 3]) {
      uint8_t frame[MAX_PAYLOAD + 4];
      memcpy(frame, buf, len + 4);
      shift(len + 4);
      handleFrame(frame[2], frame + 3, len, now);
    } else {
      shift(1);                                                   // bad checksum: resynchronise on the next start byte
    }
  }
}

void setup() {
#if defined(__AVR__)
  resetCause = MCUSR;                                             // Optiboot may already have cleared it (reads 0)
  MCUSR = 0;
  wdt_disable();
#endif
  Serial.begin(115200);
#if USE_ESTOP_INPUT
  pinMode(ESTOP_PIN, INPUT_PULLUP);
#endif
  for (uint8_t i = 0; i < NUM_JOINTS; i++) current[i] = target[i] = REST_DEG[i];   // NOT attached: no pulse, no motion
  rngState ^= ((uint32_t)analogRead(A0) << 16) ^ ((uint32_t)analogRead(A1) << 8) ^ (uint32_t)micros();
  if (rngState == 0) rngState = 0x9E3779B9UL;
  unsigned long now = millis();
  lastTickMs = lastMotionMs = loopLastOpenMs = now;
#if defined(__AVR__)
  if (resetCause & (1 << BORF)) latch(STATE_HW_FAULT, FAULT_BROWNOUT_RESET);
  else if (resetCause & (1 << WDRF)) latch(STATE_HW_FAULT, FAULT_WATCHDOG_RESET);
#endif
#if USE_HW_WATCHDOG && defined(__AVR__)
  wdt_enable(WDTO_250MS);
#endif
}

void loop() {
#if USE_HW_WATCHDOG && defined(__AVR__)
  wdt_reset();
#endif
  unsigned long now = millis();
  while (Serial.available() > 0) {
    if (n >= sizeof(buf)) n = 0;                                  // cannot happen (parse() drains); belt and braces
    buf[n++] = (uint8_t)Serial.read();
    parse(now);
  }
  if (estopInputOpen()) {
    loopLastOpenMs = now;
    if (state != STATE_ESTOP) latch(STATE_ESTOP, FAULT_ESTOP_LOOP);
  } else if (now - loopLastOpenMs > 60000UL) {
    loopLastOpenMs = now - 60000UL;                               // stays "stable" across the 49-day millis() wrap
  }
  if (state > STATE_HW_FAULT) latch(STATE_HW_FAULT, FAULT_INTERNAL);
  if (state == STATE_ARMED && now - lastMotionMs > WATCHDOG_MS) latch(STATE_COMM_FAULT, FAULT_WATCHDOG);
  if (now - lastTickMs >= 10) {
    if (state == STATE_ARMED && now - lastTickMs > LOOP_STALL_MS) latch(STATE_HW_FAULT, FAULT_LOOP_STALL);
    float step = MAX_SLEW_DPS * (now - lastTickMs) / 1000.0;
    lastTickMs = now;
    for (uint8_t i = 0; i < NUM_JOINTS; i++) {
      float delta = target[i] - current[i];
      if (delta > step) delta = step;
      if (delta < -step) delta = -step;
      current[i] += delta;
      if (attached) writeServo(i, current[i]);
    }
  }
}
