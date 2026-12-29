# Presence voice providers

What speaks Prometheus's replies, what each one sends where, and what has been verified. Status: Phase G
implemented (2026-12-29). Voice *input* (the wake word, voice activity, transcription) always runs on this
computer and is not covered here: see `PRESENCE_PRIVACY.md`.

## The three voices

| | On this computer (default) | Microsoft online | Premium (ElevenLabs) |
|---|---|---|---|
| Engine | sherpa-onnx + a Piper voice (`LocalEngine`) | edge-tts (`MicrosoftEngine`) | ElevenLabs REST API (`PremiumEngine`) |
| What leaves the computer | nothing | the text of each spoken reply, to Microsoft | the text of each spoken reply, to ElevenLabs |
| Account / key | none | none | the owner's own ElevenLabs account and API key |
| Cost | none | none (Microsoft's free service) | billed by ElevenLabs per character on the owner's plan; Prometheus knows no prices and shows only its own character count |
| Chosen how | default for new installs | Settings → Voice, after a disclosure dialog | Settings → Voice, after a disclosure dialog; leaving it withdraws the agreement, choosing it again asks again |
| Used for voice requests with Speak replies off ("Answer voice requests aloud") | yes | no | no |
| When it fails | the reply stays text; the reason is shown | the reply stays text; the reason is shown | the sentence is spoken with the voice on this computer if one is installed, and the reason is shown once; never another online service |

All three feed the same player, so the echo canceller (barge-in) and the orb's level work the same with each.

## Premium voice (ElevenLabs) in detail

* **Request** (one per sentence): `POST https://api.elevenlabs.io/v1/text-to-speech/{voice_id}?output_format=pcm_22050`
  with headers `xi-api-key` and `Content-Type: application/json`, body `{"text", "model_id": "eleven_flash_v2_5"}`,
  plus `voice_settings.speed` (0.7–1.2, the app's speed clamped to that range) when it is not 1.0. The response
  is raw 16-bit little-endian mono PCM at 22.05 kHz. Text is cut at 2,500 characters per request (sentences are
  far shorter). Sources: ElevenLabs API reference (text-to-speech convert, output formats, speed control),
  read through Context7 on 2026-12-29.
* **Voices:** a stock voice from ElevenLabs' own examples (`JBFqnCBsd6RMkjVDRZzb`) by default; "Load my voices"
  calls `GET /v1/voices` (sends only the key) and lists the account's voices. Voice IDs are checked
  (letters and digits, 8–40) before they go into a URL.
* **Key:** saved in the system credential store (Windows Credential Manager) under `ELEVENLABS_API_KEY`, or read
  from the environment / `.env`. Unlike model-provider keys it is not copied into the process environment and is
  not offered as a model provider. It is sent only in the `xi-api-key` header to `api.elevenlabs.io`; it is never
  written to the settings file or logs, and error messages are built from the HTTP status and ElevenLabs'
  `detail.status` code only (checked against `[a-z0-9_]`), never from the key or the raw response.
* **Errors** are sentences: refused key (401), plan characters or rate limit (402/429/quota), unknown voice (404),
  server problem (5xx), unreachable (network). Each falls back to the local voice for that sentence, as above.
* **Usage:** characters sent are counted per calendar month (`speech_premium_usage`), on the GUI thread, and shown
  in Settings → Voice with the note that the ElevenLabs account is what bills.

## What has been verified

| Check | Result |
|---|---|
| The request matches the documented API (URL, method, headers, body, speed clamping), PCM decoding, usage count | `tests/test_speech_premium.py`, with a stand-in HTTPS opener: pass |
| Nothing is sent without the agreement, a key and a valid voice ID | same: pass |
| Error sentences for 401/402/429/404/422/500 and network failure contain neither the key nor unchecked text | same: pass |
| Fallback to the local voice with one message; without a local voice the failure is reported and nothing plays | same, through the real `SpeechService` threads: pass |
| The key goes to the credential store and not the environment; it is not listed as a model provider | same: pass |
| Settings → Voice: premium panel, key save/remove (masked), saved voice kept, status text | same (offscreen Qt) and a screenshot at 1440×900: pass |
| **A real call to ElevenLabs** | **Not done.** `api.elevenlabs.io` is not reachable from the build environment and no ElevenLabs key is available to it; no paid request was made. The first real use is the owner's, with their own key: Settings → Voice → Test voice. |
| Latency (time to first audio) | Not measured (needs a real call). |
