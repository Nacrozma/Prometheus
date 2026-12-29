"""Private mode's microphone gate: one process-wide switch that every recorder checks before it opens the
microphone (Presence capture, the Companion's Talk button, ORBIT, the wake-word stream).

Hiding the orb never touches this; only Private mode does. The gate refuses to open a device; it cannot close a
stream another part already holds, so turning Private mode on also tells each owner to stop (see
app/ui/presence_bridge.py)."""

from __future__ import annotations

import threading
from typing import Tuple

REFUSAL = "Private mode is on: the microphone stays off until you turn Private mode off."


class MicGate:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._private = False

    @property
    def private(self) -> bool:
        return self._private

    def set_private(self, on: bool) -> None:
        with self._lock:
            self._private = bool(on)

    def check(self) -> Tuple[bool, str]:
        """(allowed, reason). Called by a recorder right before it opens the device."""
        with self._lock:
            return (False, REFUSAL) if self._private else (True, "")


GATE = MicGate()
