# Presence privacy

What Presence listens to, keeps, sends and shows. Status: covers what is implemented (Phases A–H). Later phases
(premium voice, Anthropic, desktop awareness) will add their own sections before they ship.

## The microphone

| Situation | Microphone | What happens to the audio |
|---|---|---|
| Wake word off (default), nothing pressed | **Closed** | Nothing is captured. |
| Talk shortcut or Talk button pressed | Open until you stop speaking (or press again) | Recorded in memory, transcribed on this computer by whisper.cpp, then zeroed. Temporary WAV files are deleted. |
| Wake word on, waiting | **Open**, listening for "Prometheus" | 60 ms blocks are passed to the local keyword spotter and dropped. At most 0.3 s is held in memory (so the first syllable of a shortcut request is not lost), and up to 5 s can wait in the analysis queue if the computer is busy. Nothing is written to disk or sent. |
| Wake word heard | Open until you stop speaking | Your request is recorded and transcribed as above. |
| "Interrupt by talking" on (default **off**), Prometheus speaking | **Open while it speaks** (and 0.6 s after) | Each block has Prometheus's own voice cancelled out and is checked for someone talking over it, then dropped. Nothing is kept unless you do talk over it: then your words (with its voice removed) are recorded and transcribed as above. The wake word is not checked while it speaks. |
| Private mode on | **Closed for everything** | Every recorder (wake word, shortcut, Talk, ORBIT) refuses to open the device. Remembered across restarts. |

You can always see it: the tray tooltip says "listening for “Prometheus”", "listening" or "Private mode:
microphone off"; Settings → Presence says what the wake word is doing; the Companion's sun shows Listening while
your request is recorded, and "Stopped speaking. Listening" when you talked over a reply. With the floating orb on,
its microphone dot is red while your words are recorded, amber while it listens for the wake word or is open so
you can talk over a reply, and grey and crossed in Private mode.

## The floating orb's captions

With the orb on, a caption beside it shows what you said ("“What's on my calendar?”") and what Prometheus says
aloud, **over other apps**. Anyone who can see your screen, or a screen share or recording, can see them too. Set
the orb to "When Prometheus is not in front" or Off in Settings → Presence if that matters; Private mode closes
the microphone but does not hide the orb.

## What is sent where

* Wake-word detection, voice-activity detection, echo cancellation and speech recognition run **on this
  computer**. No audio leaves it.
* To cancel its own voice, Presence keeps a copy of what the speaker played in the last 4 seconds, in memory only
  (overwritten continuously, never written to disk). It contains Prometheus's synthesised voice, not yours.
* A transcribed request is a normal message: when it is sent (hands-free or by you), it goes to the model
  provider you chose in Settings → Providers, like anything you type. Review mode keeps it in the box until you
  send it.
* **Spoken answers to voice requests** ("Answer voice requests aloud", on by default) use only the voice on this
  computer. If you chose the online voice (Microsoft) and Speak replies is off, voice requests are not answered
  aloud, so no reply text is sent to Microsoft without Speak replies being on.
* **Premium voice** (ElevenLabs, off unless you choose it and agree): the text of each spoken reply goes to
  ElevenLabs on your own account and key; nothing from your microphone. Your key stays in the system credential
  store. If it fails, that sentence is spoken with the voice on this computer instead. See
  `PRESENCE_VOICE_PROVIDERS.md`.
* **Paid providers** (Anthropic, off unless you switch them on and agree): a request routed to Anthropic carries
  what any model request carries (system prompt, recalled memory, your messages, tool results) to Anthropic on your
  own account, under its terms and data retention. A transcribed voice request is no different from a typed one.
  The Local profile sends nothing to any online provider.
* The only network use Presence adds is the one-time download of its models (about 18 MB) from the official
  sherpa-onnx releases on github.com, when you turn the wake word on. Nothing about you is sent with it.

## What is stored

* Settings: `presence_*` keys in the desktop settings file (shortcut, wake word on/off, sensitivity, hands-free,
  Private mode, spoken-reply style, orb mode and size, and the optional "Call me" name if you typed one). No
  audio, no transcripts.
* Models in `<data>/presence/models/`. A transcript becomes part of the conversation history only if it is sent,
  exactly like typed text.
* Latency figures are kept in memory for the session only.

## Turning it off

Turn the wake word off in Settings → Presence (the stream closes at once), or turn Private mode on from the tray
menu. Removing the models: delete `<data>/presence/models/`.
