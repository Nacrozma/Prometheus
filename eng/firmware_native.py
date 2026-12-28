"""The arm firmware itself (arduino/arm_controller/arm_controller.ino), compiled for THIS computer and driven on a
virtual clock.

tests/firmware/harness.cpp includes the unmodified sketch together with a stub of the Arduino API
(tests/firmware/stub/) and exposes setup()/loop() through a small C interface. NativeFirmware wraps that library
with the same interface as arm_bridge.FirmwareSim, so arm_bridge.SimTransport, eng.hil.run_bench and the tests
can run against the real C logic.

Evidence class: "firmware logic, host-compiled". It tests the sketch's code paths (state machine, protocol,
watchdog, slew arithmetic) - NOT the AVR build (CI compiles that separately with arduino-cli), timing on a real
board, the UART, the servos, the e-stop wiring or anything physical. AVR-only code (reset cause, the hardware
watchdog) is compiled out here.

Needs a C++ compiler (g++ or clang++); available() says whether one was found. Nothing is installed: the library
is built into the system temporary folder, keyed by the hash of the sources.
"""
import ctypes
import hashlib
import os
import shutil
import subprocess
import tempfile
import threading
import time
from typing import List, Optional

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKETCH = os.path.join(ROOT, "arduino", "arm_controller", "arm_controller.ino")
HARNESS = os.path.join(ROOT, "tests", "firmware", "harness.cpp")
STUB = os.path.join(ROOT, "tests", "firmware", "stub")
EVIDENCE_CLASS = "firmware logic, host-compiled (stubbed Arduino API)"
_lock = threading.Lock()
_counter = 0


def compiler() -> Optional[str]:
    for name in ("g++", "clang++", "c++"):
        path = shutil.which(name)
        if path:
            return path
    return None


def available() -> bool:
    return compiler() is not None and all(os.path.exists(p) for p in (SKETCH, HARNESS, STUB))


def _sources_hash(sketch: str = SKETCH) -> str:
    h = hashlib.sha256(sketch.encode())
    for root, _, files in sorted(os.walk(STUB)):
        for f in sorted(files):
            with open(os.path.join(root, f), "rb") as fh:
                h.update(fh.read())
    for p in (sketch, HARNESS):
        with open(p, "rb") as fh:
            h.update(fh.read())
    return h.hexdigest()[:16]


_built_for: dict = {}
# Windows (MinGW g++): a DLL that links the GCC runtime dynamically needs libstdc++-6.dll and friends on the DLL
# search path, which ctypes does not have, so the runtime is linked in statically. -fPIC is meaningless there.
_WINDOWS = os.name == "nt"
_SUFFIX = ".dll" if _WINDOWS else ".so"
_PLATFORM_FLAGS = ("-static", "-static-libgcc", "-static-libstdc++") if _WINDOWS else ("-fPIC",)
_STALE_S = 3600.0


def _sweep(out_dir: str) -> None:
    """Remove per-instance copies left behind by earlier processes. POSIX deletes a copy right after loading it;
    Windows cannot delete a loaded DLL, so copies stay until a later run removes them (best effort)."""
    now = time.time()
    try:
        names = os.listdir(out_dir)
    except OSError:
        return
    for name in names:
        parts = name.split(".")
        if not name.startswith("armfw-") or len(parts) < 4 or parts[1] == str(os.getpid()):
            continue                                   # the built library itself, or this process's own copies
        path = os.path.join(out_dir, name)
        try:
            if now - os.path.getmtime(path) > _STALE_S:
                os.remove(path)
        except OSError:
            pass


def build(force: bool = False, sketch: Optional[str] = None) -> str:
    """Compile the harness + sketch into a shared library; returns its path. Raises RuntimeError on failure
    (with the compiler output) and when no compiler is available. `sketch` compiles another copy of the
    sketch (the tests use it to prove that a broken firmware is caught)."""
    sketch = os.path.abspath(sketch or SKETCH)
    with _lock:
        if not force and sketch in _built_for and os.path.exists(_built_for[sketch]):
            return _built_for[sketch]
        cxx = compiler()
        if not cxx:
            raise RuntimeError("no C++ compiler (g++/clang++) found")
        out_dir = os.path.join(tempfile.gettempdir(), "prometheus-armfw")
        os.makedirs(out_dir, exist_ok=True)
        _sweep(out_dir)
        lib = os.path.join(out_dir, f"armfw-{_sources_hash(sketch)}{_SUFFIX}")
        if force or not os.path.exists(lib):
            tmp = lib + f".{os.getpid()}.tmp"
            cmd = [cxx, "-std=c++11", "-Wall", "-Wextra", "-Werror", "-O1", "-shared", *_PLATFORM_FLAGS, "-I", STUB,
                   f'-DARM_SKETCH="{sketch}"', HARNESS, "-o", tmp]
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
            if r.returncode != 0:
                raise RuntimeError("the sketch does not compile on the host:\n" + (r.stderr or r.stdout)[-4000:])
            os.replace(tmp, lib)
        _built_for[sketch] = lib
        return lib


def _load_fresh(sketch: Optional[str] = None) -> ctypes.CDLL:
    """Each instance gets its own copy of the library, so the sketch's globals start fresh (a new 'board')."""
    global _counter
    lib = build(sketch=sketch)
    with _lock:
        _counter += 1
        copy = f"{os.path.splitext(lib)[0]}.{os.getpid()}.{_counter}{_SUFFIX}"
    shutil.copyfile(lib, copy)
    try:
        dll = ctypes.CDLL(copy)
    finally:
        try:
            os.remove(copy)                      # POSIX: the loaded image stays mapped; Windows: refused, see _sweep
        except OSError:
            pass
    dll.fw_current.restype = ctypes.c_double
    dll.fw_target.restype = ctypes.c_double
    dll.fw_get_rng.restype = ctypes.c_uint
    dll.fw_set_rng.argtypes = [ctypes.c_uint]
    dll.fw_set_millis.argtypes = [ctypes.c_ulong]
    dll.fw_servo_writes.restype = ctypes.c_ulong
    dll.fw_servo_writes_attached.restype = ctypes.c_ulong
    return dll


class NativeFirmware:
    """Same interface as arm_bridge.FirmwareSim, backed by the compiled sketch."""

    evidence_class = EVIDENCE_CLASS

    def __init__(self, now: float = 0.0, estop_loop_closed: bool = True, rng_seed: Optional[int] = 0x9E3779B9, loop_period_s: float = 0.005,
                 sketch: Optional[str] = None):
        self._dll = _load_fresh(sketch)
        self.period_ms = int(round(loop_period_s * 1000))
        self._ms = int(round(now * 1000))
        self._dll.fw_set_millis(self._ms)
        self._dll.fw_set_estop_open(0 if estop_loop_closed else 1)
        self._dll.fw_set_analog(0, 0)
        self._dll.fw_setup()
        if rng_seed is not None:                  # the board seeds from analog noise; tests pin it for comparison
            self._dll.fw_set_rng(rng_seed & 0xFFFFFFFF)
        self.estop_loop_closed = estop_loop_closed
        self.last_loop_ms = self._ms
        self.out = bytearray()

    # ---------------------------------------------------------------- the FirmwareSim interface
    def _loop_at(self, ms: int, data: bytes = b"") -> None:
        self._dll.fw_set_millis(ms)
        if data:
            buf = (ctypes.c_uint8 * len(data)).from_buffer_copy(data)
            self._dll.fw_rx(buf, len(data))
        self._dll.fw_loop()
        self.last_loop_ms = ms
        self._drain()

    def _drain(self) -> None:
        buf = (ctypes.c_uint8 * 512)()
        while True:
            k = self._dll.fw_tx(buf, 512)
            if k <= 0:
                break
            self.out += bytes(buf[:k])

    def _catch_up(self, until_ms: int, inclusive: bool) -> None:
        t = self.last_loop_ms + self.period_ms
        while t < until_ms or (inclusive and t == until_ms):
            self._loop_at(t)
            t += self.period_ms

    def feed(self, data: bytes, now: float) -> None:
        ms = max(int(round(now * 1000)), self.last_loop_ms)   # millis() never goes backwards
        self._catch_up(ms, inclusive=False)
        self._loop_at(ms, data)

    def tick(self, now: float) -> None:
        self._catch_up(int(round(now * 1000)), inclusive=True)

    def stall(self, seconds: float) -> None:
        self.last_loop_ms += int(round(seconds * 1000))

    def set_estop_loop(self, closed: bool, now: float) -> None:
        self.tick(now)
        self.estop_loop_closed = bool(closed)
        self._dll.fw_set_estop_open(0 if closed else 1)
        self._loop_at(max(int(round(now * 1000)), self.last_loop_ms))

    def read(self) -> bytes:
        self._drain()
        data, self.out = bytes(self.out), bytearray()
        return data

    # ---------------------------------------------------------------- inspection (what the tests look at)
    @property
    def state(self) -> int:
        return self._dll.fw_state()

    @property
    def last_fault(self) -> int:
        return self._dll.fw_last_fault()

    @property
    def rejected(self) -> int:
        return self._dll.fw_rejected()

    @property
    def rejected_commands(self) -> int:
        return self._dll.fw_rejected()

    @property
    def session(self) -> int:
        return self._dll.fw_session()

    @property
    def attached(self) -> bool:
        return bool(self._dll.fw_attached())

    @property
    def rng(self) -> int:
        return self._dll.fw_get_rng()

    @property
    def current(self) -> List[float]:
        return [self._dll.fw_current(i) for i in range(5)]

    @property
    def target(self) -> List[float]:
        return [self._dll.fw_target(i) for i in range(5)]

    @property
    def servo_us(self) -> List[Optional[int]]:
        return [self._dll.fw_servo_us(i) if self._dll.fw_servo_attached(i) else None for i in range(5)]

    def servo_detail(self, i: int) -> dict:
        return {"attached": bool(self._dll.fw_servo_attached(i)), "us": self._dll.fw_servo_us(i),
                "us_at_attach": self._dll.fw_servo_us_at_attach(i), "writes": self._dll.fw_servo_writes(i),
                "writes_while_attached": self._dll.fw_servo_writes_attached(i)}

    def force_state(self, value: int) -> None:
        """Corrupt the state variable (tests: an impossible state must latch a hardware fault)."""
        self._dll.fw_force_state(int(value))

    def pin_mode(self, pin: int) -> int:
        return self._dll.fw_pin_mode(pin)

    @property
    def clamped_commands(self) -> int:
        return 0
