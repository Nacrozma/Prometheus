// Records what the sketch asks of each servo: whether it is attached (pulses on its pin) and the last pulse width.
#pragma once
#include <stdint.h>

class Servo {
 public:
  int pin = -1;
  bool is_attached = false;
  int us = 0;                 // last pulse width written (microseconds)
  int us_at_attach = -1;      // pulse width set when attach() was called (-1: none written first)
  unsigned long writes = 0;
  unsigned long writes_while_attached = 0;
  uint8_t attach(int p) { pin = p; is_attached = true; us_at_attach = writes ? us : -1; return 0; }
  void detach() { is_attached = false; }
  bool attached() { return is_attached; }
  void writeMicroseconds(int v) { us = v; writes++; if (is_attached) writes_while_attached++; }
};
