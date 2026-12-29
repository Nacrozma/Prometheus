# Presence: owner direction for the next milestone

**Recorded:** 2026-12-29 · **Status:** direction only. Nothing here is implemented yet. Decisions marked OPEN are the
owner's to make.

## Why

The owner has used Prometheus on a real PC and says it is "very extremely solid". However, it "still doesn't give the
feel Jarvis does or Ultron does when you talk to them on your PC". The gap is **presence**, not capability. That means:
* one always-visible avatar you talk to;
* hands-free voice;
* work you can *see* happening;
* awareness of what is on screen;
* acting where the user is.

## What the owner asked for (their words, kept)

* "for Jarvis/ultron there's always a window displaying their avatars"
* "when asked something like research multiple animations fly out"
* Reference video: "a JARVIS that actually works" (Ken Kai, 2026-11-08, <https://youtu.be/bl9646MVDA4>), an open-source
  project called Roamies. The owner: "U see the stuff in the video i want something like that".

## What the reference shows

This was read from the video's page and transcript. The video itself was not watched frame by frame.

* An on-screen character that lives over any app (in a browser, inside another app, "randomly out of nowhere"). It has
  three sizes: default, small, and one that follows the cursor.
* Talked to by name, by voice or by text. A text-only quiet mode is available.
* **Visual explanations:** "visually explain how a black hole works" produces an animated explanation, not a wall of
  text.
* **Screen awareness:** "what's this animal here", "visually explain this page".
* **Acting in other apps:**
  * sets a width and height in an editor;
  * scales a layer to 200 % ("I can't find where the controls are"), showing where the control is;
  * types a reply into a comment box;
  * plays music on YouTube.
* Short spoken replies with character: "On it.", "Got it.", "Bear with.", "Done. I'll nudge you about the gym in 3
  hours."
* Reminders and nudges, memory, many models.
* Five characters with their own voices (Fish Audio text-to-speech). The author reports about $2 spent in two weeks.
* Onboarding: look and size, then permissions, then AI provider and voice key.

**Use as a design reference only.** Copy no code, assets or characters (the project's licence was not checked).
Prometheus keeps its own identity: the avatar is **the sun**, not "Jarvis". Constitution §2, §4, §9.

## What Prometheus already has to build on

* **The solar avatar:** `SolarAvatar` GL shader with a painted fallback, plus avatar states.
* **The floating orb window** (`app/ui/orb_window.py`): frameless, on top, positioned per screen. It is off by default
  and does not yet do voice.
* **Voice:**
  * local whisper.cpp transcription. The words go into a box and are **never sent by themselves**;
  * local Piper or edge-tts speech, split into sentences;
  * no wake word;
  * no global hotkey (Ctrl+Shift+Space works only inside the window);
  * no barge-in.
* **Research and work tools that could drive fly-out panels with real events:**
  * `web_search` (Tavily, needs `TAVILY_API_KEY`);
  * `synthetic_council` (five personas: Systems Architect, Risk Analyst, Optimization Engineer, Tactician, Critic);
  * `engineering_lab`, memory recall, reminders.
* **Desktop control exists but is blind:** `ghost_control` (pyautogui move, click, type, press, screenshot). It is in
  `DANGEROUS_TOOLS` and needs approval each time. It has no visual grounding: it does not know what is on screen.
* **Activity signals** (from the Cockpit work): `tool_started`, `tool_result`, `approval`, `reply_text`, `audio_level`.

## The experience to build (proposal)

1. **Presence window.** The sun is always there:
   * a borderless avatar window over the desktop;
   * sizes: full, compact, and a small one that follows the cursor;
   * a global hotkey;
   * it reacts to your voice and to its own speech level.
2. **Hands-free conversation:**
   * a local wake word ("Prometheus") with a visible mic indicator; nothing leaves the PC before the wake word;
   * speech sent automatically;
   * the reply starts aloud within about 1.5 s of you finishing;
   * barge-in by voice.
   The current "check the words first" mode stays as an option.
3. **Fly-out work.** Research and multi-step tasks become visible:
   * each real event animates out of the sun as its own panel: a search, a source read, a council persona, a
     calculation, a memory recalled;
   * panels connect back to the sun and fill in as results arrive;
   * then they collapse into the answer.
   Driven only by real tool events (constitution §9: no state without a real event). Reduced motion gives a still
   layout.
4. **Visual explanations.** "Visually explain X":
   * the model returns a structured scene description (shapes, labels, steps, timings);
   * Prometheus renders and animates it with its own engine, in solar style;
   * no code from the model is executed.
5. **Spoken persona.** A short, confident voice style that uses the owner's name and says "On it." before working.
   The full written answer still lands in the conversation.
6. **Screen awareness, only when asked.** "What's this?" / "Explain this page" takes one screenshot, shows that it did,
   and sends it to a vision-capable model. Never continuous.
7. **Acting in other apps.** Last, and only after a decision:
   * vision-grounded control: it sees the target, shows the pointer, then acts;
   * risk tiers: opening an app, a site or music happens instantly; typing, clicking or changing a document is
     confirmed by voice ("Shall I set it to 200 %?" "Yes");
   * a visible stop at all times.
   This replaces blind `ghost_control` use.
8. **Proactive lines.** Finished builds, failed tests, due reminders, a morning brief, with quiet hours.

Process, as for the Cockpit: a high-fidelity mockup of every state first (avatar sizes, listening, research fly-out,
visual explanation, action pointer, voice confirmation), then production matching it, then parity screenshots.

## OPEN decisions (owner)

1. **Always-listening local wake word** (processed on the PC only, with a visible indicator).
2. **Premium voice.** A cloud neural voice (Fish Audio, ElevenLabs or similar). Paid; the reply text is sent out.
   Otherwise stay with local Piper.
3. **A stronger model.** For example, add Anthropic (Claude) to the router. Paid. This raises wit, judgement, tool use
   and vision.
4. **Screen capture to a vision model on request.** Screenshots leave the PC for the provider.
5. **Acting in other apps** (vision-grounded control with voice confirmation). This changes a security boundary;
   constitution §13 and §23 require explicit authorisation.

Items 1–3 and 5 of "The experience to build" can be done locally and for free without decisions 2–5. The look and feel
of the reference depends a lot on 2 and 3.
