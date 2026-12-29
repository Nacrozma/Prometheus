"""Presence: the desktop-wide voice and orb layer of Prometheus (docs/PRESENCE_ARCHITECTURE_AUDIT.md).

No Qt in this package: every rule is tested without a window. The Qt side lives in app/ui/presence_bridge.py.

Presence owns only the voice pipeline's phase (microphone, wake word, capture, transcription). The conversation
state stays where it already is: the Companion's events, summarised by app/services/cockpit.py. What the orb
shows is computed from both by `state.display_state`, never stored twice.
"""
