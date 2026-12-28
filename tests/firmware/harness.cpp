// Compiles the REAL sketch (included below, unmodified) into a shared library with a C API, so the Python tests
// can drive setup()/loop() on a virtual clock (eng/firmware_native.py). Build: see eng/firmware_native.py.
#include "Arduino.h"

namespace stub {
unsigned long ms = 0;
int estop_open = 0;
int analog[8] = {0, 0, 0, 0, 0, 0, 0, 0};
int pin_mode[32] = {0};
}
StubSerial Serial;

#ifndef ARM_SKETCH                               // tests pass -DARM_SKETCH=... to compile a deliberately broken copy
#define ARM_SKETCH "../../arduino/arm_controller/arm_controller.ino"
#endif
#include ARM_SKETCH

extern "C" {
void fw_set_millis(unsigned long v) { stub::ms = v; }
void fw_set_estop_open(int open) { stub::estop_open = open ? 1 : 0; }
void fw_set_analog(int a0, int a1) { stub::analog[0] = a0; stub::analog[1] = a1; }
void fw_setup() { setup(); }
void fw_loop() { loop(); }
void fw_rx(const uint8_t *data, int len) { Serial.rx.insert(Serial.rx.end(), data, data + len); }
int fw_tx(uint8_t *out, int max) {
  int k = (int)Serial.tx.size() < max ? (int)Serial.tx.size() : max;
  for (int i = 0; i < k; i++) out[i] = Serial.tx[i];
  Serial.tx.erase(Serial.tx.begin(), Serial.tx.begin() + k);
  return k;
}
int fw_state() { return (int)state; }
int fw_last_fault() { return (int)lastFault; }
int fw_rejected() { return (int)rejected; }
int fw_session() { return (int)session; }
int fw_attached() { return attached ? 1 : 0; }
double fw_current(int i) { return (double)current[i]; }
double fw_target(int i) { return (double)target[i]; }
int fw_servo_attached(int i) { return servos[i].is_attached ? 1 : 0; }
int fw_servo_us(int i) { return servos[i].us; }
int fw_servo_us_at_attach(int i) { return servos[i].us_at_attach; }
unsigned long fw_servo_writes(int i) { return servos[i].writes; }
unsigned long fw_servo_writes_attached(int i) { return servos[i].writes_while_attached; }
unsigned int fw_get_rng() { return (unsigned int)rngState; }
void fw_set_rng(unsigned int v) { rngState = v; }
void fw_force_state(int v) { state = (State)v; }
int fw_pin_mode(int pin) { return stub::pin_mode[pin & 31]; }
int fw_serial_begun() { return Serial.begun ? 1 : 0; }
}
