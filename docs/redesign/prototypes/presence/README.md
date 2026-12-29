# Presence prototype (Phase A)

Design canvas for Prometheus Presence: the always-available solar orb, voice conversation, conversational
approvals, proactive notifications and the three new settings areas. It is a design reference for Phases B–L,
not running code.

| Board | What it shows |
|---|---|
| `Main.dc.html` (interactive) | The orb and compact overlay over another app; pick any of the 11 states (Dormant, Wake word, Listening, Transcribing, Thinking, Speaking, Interrupted, Working, Approval, Error, Private) |
| `States.dc.html` | Every state with the real event behind it and what the microphone is doing |
| `Conversation.dc.html` | Expanded voice conversation: modes, short spoken reply vs full written answer, interruption |
| `Approval.dc.html` | A spoken approval bound to one exact action, with the risk tiers |
| `Notifications.dc.html` | History with priorities and aggregation, morning brief, quiet hours, a toast |
| `Settings-Presence.dc.html` | Wake word, microphone, talking mode, global shortcut, orb, privacy, diagnostics |
| `Settings-Voice.dc.html` | Voice providers (Piper, Microsoft, optional ElevenLabs), spoken style, routing profiles, optional Anthropic |
| `Settings-Awareness.dc.html` | The three awareness levels and the action risk policy |

Design rules carried into production:

- The sun stays the avatar; gold is the identity, and colour elsewhere only where it carries meaning
  (red capture dot, amber approval, red error).
- A state appears only when the Presence service reports the event behind it.
- The microphone dot is separate from the orb's visibility: hiding the orb never turns the microphone off;
  Private mode closes the device.
- Spoken replies are short and always keep warnings; the full answer is always written.
- Critical actions and arm motion are never approved by voice.

`boards/` holds the check screenshots (rendered at 1440×900; settings boards at 1440×1180). The canvas
was made with Claude's design canvas; `source/canvas.json` is its layout.
