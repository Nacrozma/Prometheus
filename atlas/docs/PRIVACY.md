# Privacy

**Stored on this computer** (in the app data folder shown in Settings → About):
conversations, memories, projects, settings, task history, tool step inputs/outputs (secrets redacted),
usage counts, and a content-free activity log. Delete them from within the app, or remove the folder.

**Stored in your OS credential store:** API keys (Keychain, Windows Credential Manager, or Secret Service).

**Sent to an AI provider when you send a message:** your message, the conversation history that fits the
model's context, Atlas's system prompt (identity, your companion preferences, the active project's
instructions), the local time, relevant memories (only those that match, plus ones you pinned), and the
descriptions of the tools that are enabled. Tool results produced during the turn are sent back to the same
provider. Nothing is sent to any other party.

**Local processing:** with Ollama, messages stay on this machine (unless your Ollama is configured to use a
remote server).

**Never sent anywhere:** API keys, memories that are not relevant, files you have not asked Atlas to read,
telemetry. Atlas has no analytics.

**Microphone and Private mode (Presence):** the microphone is used only while Atlas shows "Microphone on"
(the talk button, the talk shortcut or a summon set to listen). Before capturing, the window asks the core,
which refuses while **Private mode** is on (Settings → Presence or the tray menu); the core also refuses to
transcribe anything while Private mode is on, and turning it on closes a microphone that is open. Recordings
are transcribed in memory and discarded. Private mode changes are recorded in the activity log (on/off only).
Typed requests work as usual.

**Wake word “ATLAS” (off by default):** only when you turn it on (Settings → Presence, or the tray) does
Atlas keep the microphone open to listen for its name, and the ear in the side rail shows it the whole time
(one click turns it off). Detection runs on this computer with a small downloaded model; no audio is sent
anywhere, stored or logged. Short blocks of audio are analysed in memory and dropped, and at most the last
second is held so the start of a request is not lost. Only counts are kept (wakes, ignored wakes, timings),
in memory, until Atlas restarts. Private mode stops it at once, and the core refuses wake audio while
Private mode is on. Turning the wake word on or off is recorded in the activity log.

**Voice modes:** Hands-free, Push-to-talk and Review only decide whether a recognised request is sent at once or
waits in the message box; recognition stays on this computer in every mode. Before recognition, Atlas checks
the recording for speech in memory; a recording with no speech is dropped without being recognised. Only the
chosen mode and the fact that it changed are recorded in the activity log, never what was said.

**Web search:** only the search query is sent to Tavily, after your approval (by default).

**Exports and backups** exclude keys. Diagnostics reports contain no message content and are saved only when
you choose to.

**Retention:** optional automatic deletion of old conversations and activity-log entries (Settings → Data).
