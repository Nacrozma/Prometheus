// Host-side stand-in for the Arduino core, just enough to compile arduino/arm_controller/arm_controller.ino with
// g++ and drive it from tests (tests/firmware/harness.cpp). It models the API the sketch uses, not the board:
// timing, the UART, PWM and the servos themselves are NOT simulated. __AVR__ is not defined, so the AVR-only
// parts of the sketch (reset cause, hardware watchdog) are compiled out here and only checked by the CI build.
#pragma once
#include <stdint.h>
#include <stddef.h>
#include <string.h>
#include <vector>

#define HIGH 1
#define LOW 0
#define INPUT 0
#define OUTPUT 1
#define INPUT_PULLUP 2
#define A0 14
#define A1 15

namespace stub {
extern unsigned long ms;
extern int estop_open;
extern int analog[8];
extern int pin_mode[32];
}

inline unsigned long millis() { return stub::ms; }
inline unsigned long micros() { return stub::ms * 1000UL; }
inline int digitalRead(uint8_t pin) { return (pin == 2) ? (stub::estop_open ? HIGH : LOW) : LOW; }
inline void pinMode(uint8_t pin, uint8_t mode) { stub::pin_mode[pin & 31] = mode; }
inline int analogRead(uint8_t pin) { return stub::analog[(pin - A0) & 7]; }

class StubSerial {
 public:
  std::vector<uint8_t> rx, tx;
  size_t rx_pos = 0;
  bool begun = false;
  void begin(unsigned long) { begun = true; }
  int available() { return (int)(rx.size() - rx_pos); }
  int read() { return rx_pos < rx.size() ? rx[rx_pos++] : -1; }
  size_t write(uint8_t b) { tx.push_back(b); return 1; }
  size_t write(const uint8_t *p, size_t n) { tx.insert(tx.end(), p, p + n); return n; }
};
extern StubSerial Serial;
