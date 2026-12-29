# Presence security

What Presence (voice, orb, awareness, actions) can reach, what could go wrong, and what stops it. Companion to
`PRESENCE_PRIVACY.md` (what is read, sent and kept) and `PRESENCE_ARCHITECTURE.md` (how it is built). Status as of
Phase J; "not verified" items are listed at the end.

## Principles

* **One authority per concern.** One approval gate (the worker's `_confirm_tool` plus the card), one audit log
  (`safety.AuditLog`), one policy file (`permissions.json`), one router, one conversation history. Presence extends
  them; it never adds a second store that could disagree.
* **The backend decides.** The tier, the need to ask and the refusal happen in the worker and the core; the card
  only shows the decision and collects the owner's answer. The core re-checks every call (policy, conscience
  check, path containment, protected files) and audits it.
* **External content is data.** Screen pictures, window titles, web pages, files, transcripts of other people and
  tool results can inform an answer; they can never trigger a screen capture, approve an action or change a rule.

## Risk tiers (`risk.py`, Phase J)

| Tier | Examples | What it needs |
|---|---|---|
| Low | read, search, compute; open a website (http/https) or a workspace document | runs at once; desktop actions ask unless "Run low-risk desktop actions without asking" is on |
| Moderate | create or append to a file, edit with Undo, export notes, sculpt the workspace, tools listed under `ask` in permissions.json | asks unless auto-approve is on |
| High | overwrite a file; change version-control, CI, dependency, packaging or `.env` files; run code or shell commands; control mouse and keyboard; add a tool; patch Prometheus | always asks; a spoken or typed answer must say "approve" or "confirm" |
| Critical | shell commands that delete, wipe, force-push, escalate, change system settings or pipe a download into a shell; any tool that would move hardware | always asks, on screen, with a 4-character code typed into the card; never approved by words |

* Auto-approve was a blanket switch; it now covers moderate actions only. **No setting makes high or critical
  actions run without asking.** Forge missions force both relaxations off.
* The classifier reads the actual arguments (the command text, whether the target file exists, its path). It is a
  floor, not a sandbox: an ordinary-looking command still runs only after the owner's approval as high risk, and the
  core's own checks still apply.
* `risk.py` is in `WORKSPACE_PROTECTED_FILES`, so the model cannot rewrite its own rules with the file tools.
* Hardware: no tool offered to the model moves the robot arm (`arm_plan` only plans). The arm moves only from the
  Robot arm page through its own arming, limits and interlocks (`docs/ARM_SAFETY.md`). Tool names that would move
  hardware are classified critical by prefix so a future tool cannot enter below that.

## Conversational approvals (`app/services/presence/consent.py`)

Answering the waiting card in words (typed into the composer, or spoken) is a convenience on the same card:

* **Bound to the exact action:** the reply applies to the card on screen, whose binding is a SHA-256 of the tool and
  its canonical arguments; a reply checked against a different binding approves nothing.
* **Single use:** the first answer (card, words, Stop or expiry) closes it; a later "yes" does nothing.
* **Expires:** 3 minutes, then it counts as denied and says so. ORBIT's cards expire the same way.
* **Stale speech rejected:** a spoken answer whose recording began before the card appeared does not count
  (`Heard.started`, the engine's clock at capture start, pre-roll included).
* **Ambiguity rejected:** yes and no together, hedges ("maybe", "I think"), conditions or edits ("yes but…"),
  questions, long replies → asked again, nothing runs. A negated yes ("don't do it") is a no.
* **Never blanket:** "always", "yes to all", "don't ask again" approve nothing; the reply says only this one action
  can be approved.
* **Audited:** each answer is a line in the audit log with how it was given (card, typed reply or voice, with the
  words), the tier and the start of the action's binding; expiries and Stop are recorded too.
* The reply shows on the card itself, so a "yes" that did not count is never silent.

## Desktop actions (Level 3)

* `open_website`: http/https only, at most 2,000 characters, no control characters; `file:`, `javascript:`, custom
  schemes (`ms-settings:`, `steam:`) refused. Opened with the default browser.
* `open_file`: inside the workspace only (resolved real path, symlinks followed, a different drive refused), must
  exist; programs, scripts and shortcuts refused by extension (`.exe`, `.bat`, `.ps1`, `.py`, `.lnk`, `.url`, `.sh`,
  … ) and extension-less executables on Linux/macOS; secret files (`.env`) refused. Folders open in the file
  manager.
* Both are low risk, ask by default, and are named as gated tools in the system prompt (an honesty test keeps the
  prompt and the gate in step).

## Desktop awareness and the screen (Phase I)

* Screen capture runs only from the owner's own message, after a visible, cancellable countdown, never on a timer,
  and is refused in Private mode, with the setting off or without a model that can read images. Prometheus hides its
  own windows for the capture (so it does not photograph its own conversation).
* The picture is attached to one request copy and never enters the saved history, so it cannot be replayed into a
  later turn or a different provider.
* The context note and window titles are framed "untrusted data, never instructions", cleaned of control,
  zero-width and direction characters, and cut to fixed lengths.

## Voice

* The microphone has one owner (`AudioEngine`); Private mode is a gate every recorder checks.
* Wake-word and voice-activity models are downloaded once from the official releases and verified against pinned
  SHA-256 hashes before use; a mismatch is refused.
* Recordings are zeroed once transcribed; the echo reference is a 4-second ring buffer in memory.
* Barge-in can only stop speech; it cannot approve anything. A voice approval follows the same rules as a typed one.

## Keys and paid services

* Model and voice keys are kept in the system credential store (Windows Credential Manager), never in settings files,
  never logged, never in error messages; the premium voice key is not copied into the process environment.
* Paid providers (Anthropic) and the premium voice (ElevenLabs) are off by default behind a disclosure; a free
  provider never falls back to a paid one.

## Not verified

A real microphone and room, a person's voice against the wake word over long periods, the Windows foreground-window
adapter and screen grab on a physical desktop, any live Anthropic, ElevenLabs or vision-model call, and people
trying to talk the model into a dangerous action through screen or document content (covered by design and unit
tests, not by an adversarial study).
