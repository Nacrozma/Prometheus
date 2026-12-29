# Presence — user guide

Presence lets you talk to Prometheus from anywhere on your desktop, hear it answer, interrupt it by talking, and get
told about things that matter without being interrupted for things that do not. Everything is off or local by
default; every online service is opt-in and named where you switch it on.

What has and has not been tested is in `docs/PRESENCE_VALIDATION_REPORT.md`. In short: the engine is tested on
recorded and synthetic speech, in simulated rooms and on Windows CI machines without a microphone; **it has not yet
been checked with a person at a real microphone and speakers on a physical Windows desktop.**

## 1. Set up voice

1. **Settings → Voice → Set up voice input…** downloads a speech-recognition engine and model (whisper.cpp,
   checked by SHA-256) so your words are turned into text on this computer.
2. **Settings → Voice** — choose how Prometheus speaks: *On this computer* (Piper voice, default, nothing leaves
   the computer), *Microsoft online* (free; the text of each spoken reply goes to Microsoft) or *Premium
   (ElevenLabs)* (your own ElevenLabs account and key, billed by ElevenLabs per character; see
   `docs/PRESENCE_VOICE_PROVIDERS.md`). Both online voices ask for your agreement first.
3. **Settings → Presence → Wake word “Prometheus”** — turning it on downloads the wake-word spotter and voice
   detector once (about 18 MB, from the official sherpa-onnx releases on GitHub, checked by SHA-256). Listening for
   the wake word happens on this computer; no audio leaves it and none is stored.

## 2. Talk to it

* **Say “Prometheus”**, then your request. The orb and the window show LISTENING; when you stop, it sends the
  request by itself if it sounds complete (*After you speak*: “Send it by itself…”), or puts it in the box for you to
  check (“Put it in the box for me to check”).
* **Talk shortcut: Ctrl+Shift+Space** — press to talk without the wake word. *Works from any app* shows whether
  the shortcut is system-wide on your computer (Windows and Linux X11; not on Wayland or macOS yet).
* **Interrupt by talking** — start speaking while it answers; it stops and listens (measured in simulated rooms at
  a median of 115 ms). Press Esc (or Stop) to stop without a new request.
* **Answer voice requests aloud / Short spoken replies** — a voice request gets a spoken answer; long answers are
  shortened aloud (“The rest is on screen.”), the written answer is always complete. *Call me* sets the name it
  uses now and then.
* **Private mode** (tray menu or Settings → Presence) turns the microphone off completely: no wake word, no
  shortcut capture, no screen look, until you turn it off.

## 3. The floating orb

*Floating orb*: Off, *When Prometheus is not in front*, or *Always, over every app*. It shows the real state —
listening, thinking, working, speaking, an approval waiting, an error — with a microphone dot while it listens and
a caption of what it heard and says. Click it to come back to the window. *Orb size* changes how big it is.

## 4. Models and providers

Settings → Models & providers. Free providers (OpenRouter, Groq, Cerebras) and Ollama on your own computer work as
before. **Anthropic (Claude)** is optional and **paid**, on your own key: tick *Use paid providers (Anthropic, your
own key)* to allow it. Routing profiles:

| Profile | Free order | With paid on |
|---|---|---|
| Fast | Groq, Cerebras, OpenRouter, then the rest | Claude Haiku, low effort, first |
| Standard | your provider priority | Claude Sonnet, medium effort, first |
| Heavy | your provider priority | Claude Opus, high effort, first |
| Local | Ollama only, nothing online | — |
| Manual | exactly your priority and model choices | Anthropic only where you listed it |

A free provider never falls back to a paid one. Costs are billed by Anthropic on your account; Prometheus shows its
own token counts in Usage, not prices.

## 5. What Prometheus may know about your desktop

* *What you're doing in Prometheus* (on): the time, your workspace's name, up to three files changed there today and
  your next reminder go with each request, so “what was I working on?” has an answer.
* *The app you were using* (off): the last app you used outside Prometheus, optionally with its window title (which
  can contain document names or email subjects). Read only when you switch away, wake Prometheus or send a message.
* *Look at my screen when asked* (on): only when your own message asks (“look at my screen”, “what's on my
  screen?”), a short countdown you can cancel, then one picture sent with that message only and not kept. It needs a
  model that can read images; Private mode blocks it.

## 6. Actions and approvals

Every consequential tool is classified LOW, MODERATE, HIGH or CRITICAL (`docs/PRESENCE_SECURITY.md`). The approval
card shows the tier, the exact action and when it expires (3 minutes).

* Answer on the card, by typing “yes”/“no”, or by voice. Vague answers (“maybe”, “I guess”) and blanket ones (“yes to
  everything”) are asked again; an answer you started saying before the card appeared does not count.
* HIGH needs an explicit yes; CRITICAL needs the 4-character code shown on the card, typed — never by voice.
* An approval is for that one action only: if the action changes, a new approval is asked; it is used once, expires,
  and is written to the audit log (Trust & safety).
* *Run low-risk desktop actions without asking* (off) and *Auto-approve moderate actions too (not recommended)*
  (Settings → Privacy & autonomy) never cover HIGH or CRITICAL actions, and are off inside Forge missions. The robot arm's interlocks are never bypassed.

## 7. Notices

Notices come from things that really happened: a reminder came due, a reply finished or failed while you were away,
an approval is waiting, a test run or build finished, an experiment was recorded, a project's requirements are all
met.

* In front of Prometheus: a toast in the window. Away (window hidden, minimised or in the background): the orb's
  caption and the system tray (if *Show system notifications for due reminders* is on in Settings → Desktop). Low-priority notices (tests passed, experiments
  recorded) only go to Activity (the bell).
* *Quiet hours*: only urgent notices (your reminders, an approval holding up work) come through; the rest wait in
  Activity and in the morning brief. Nothing is spoken during quiet hours.
* *Which notices may interrupt*: untick replies, failures, approvals or engineering; they still go to Activity.
  Reminders always come through.
* *Say urgent notices aloud* (off): reminders and waiting approvals are spoken.
* Repeats within 10 minutes are counted (×2) instead of shown again; several tray messages in two minutes fold into
  one.
* *Morning brief* (off): once a day at the time you choose — today's reminders, what arrived during quiet hours,
  files changed in your workspace since yesterday, an approval still waiting. Made on this computer; nothing is sent.
* Activity keeps notices for 14 days (at most 200) in `notifications.json` in your data folder; *Clear notices*
  deletes them.

## 8. Engineering by voice

* “Prometheus, what's happening with my engineering project?” — Prometheus reads your most recently changed project
  (or the one you name): current revision, requirements met, what is not met, the latest experiment and its
  validation class, open risks and proposals waiting for you. If something is met only by model results it says so.
* “Compare the latest experiment with the previous revision.” — uses the existing comparison of stored runs; nothing
  is re-run.
* A model result is never presented as a measurement, and nothing counts as hardware-tested unless a record says so.

## Troubleshooting

| Problem | What to check |
|---|---|
| Wake word never triggers | Settings → Presence: wake word on and downloaded, Private mode off, *Sensitivity* higher, the right microphone is the system default |
| Wakes by itself | *Sensitivity* lower; report how often in a day |
| Says nothing | Settings → Voice: a voice is installed, or the online voice's agreement given; the reply shows why it was not spoken |
| “Works from any app: no” | Another app holds Ctrl+Shift+Space, or the desktop (Wayland, macOS) does not allow system-wide shortcuts; use the shortcut inside the window |
| Screen look refused | Private mode, the setting, or the model cannot read images — the message says which |
| No Claude | *Use paid providers* ticked, key saved and tested in Models & providers, profile not Local |
| Too many pop-ups | Quiet hours, *Which notices may interrupt*, or turn system notifications off in Settings → Desktop |
