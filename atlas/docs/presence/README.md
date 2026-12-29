# ATLAS Presence — visual prototype (Phase A)

Design prototype for the owner-approved "ATLAS Co-Pilot — Presence Evolution" programme. **Nothing here is wired to
the app**; every value on screen is sample content. The audit it rests on is
[`../PRESENCE_ARCHITECTURE_AUDIT.md`](../PRESENCE_ARCHITECTURE_AUDIT.md).

## How it is built

`prototype/index.html` + `main.tsx` + `presence.css`, served by the app's own Vite. It reuses production code so it
cannot drift from ATLAS's identity:

* the floating orb's particle sphere, `src/orb/draw.ts`, drawn exactly as the orb window draws it;
* the ATLAS emblem, `src/components/Emblem.tsx`;
* the design tokens, `src/styles/tokens.css`, and the app's fonts and lucide icons.

No new brand colour is introduced and gold is not used. Amber appears only as the existing "waiting for approval"
status colour (`--warn`), as in production today.

Run it: `pnpm exec vite`, then open `/docs/presence/prototype/index.html?board=<name>`. It typechecks under the app's
strict `tsconfig.app.json`.

## Boards (`prototype/shots/`, 1320×860 — the size of every production screenshot)

| Board | Covers (directive) |
|---|---|
| `presence-states.png` | The ten states on the real orb: idle, wake, listening, thinking, speaking, interrupted, working, approval required, error, private — each with the real event behind it |
| `presence-desktop.png` | Compact voice overlay over another app, floating orb, microphone indicator, desktop-awareness indicator, live transcript, hands-free send hint |
| `presence-conversation.png` | Expanded voice conversation: spoken vs written answer, barge-in, voice activity, mission progress |
| `presence-approval.png` | Conversational approval on the production card: risk tier, expiry, exact action, staleness check, ambiguous answer rejected, CRITICAL refused and never by voice |
| `presence-notices.png` | Proactive notifications: categories, folded repeats, quiet hours, spoken urgent reminder, morning brief from real data only |
| `presence-settings.png` | Presence settings: private mode, wake word, sensitivity, talk shortcut, four conversation modes, barge-in, voice, spoken-reply style, personality, form of address (never guessed), routing profiles incl. Local, orb, awareness |
| `presence-privacy.png` | Privacy controls: what stays local and what leaves, cloud-voice consent with disclosure (the provider is chosen in Phase G) |

## Comparison with production at matching dimensions

`compare-approval.png`, `compare-settings.png` (production 1.2.0 screenshot left, prototype right, both 1320×860) and
`compare-orb.png` (production orb window beside the prototype's idle tile).

| Element | Finding | Decision |
|---|---|---|
| Orb | Identical sphere, colours and particle sizes (same code) | Keep; new states are overlays on `draw.ts`, finalised in Phase F |
| Rail, sidebar, typography, toggles, keycaps | Match production sizes and tokens | — |
| Approval card | Same structure (amber border, header, facts grid, "Approving runs this exact action once", Decline/Approve); adds tier, expiry and the voice hint | Extend the existing `ApprovalCard`, no second card |
| Settings layout | **Differs**: production pages are one centred column of cards (~744 px); the board uses two columns to fit everything on one screen | Production Presence settings follow the existing single-column layout and components |
| Overlay and conversation panel | New surfaces; use production surface, border and shadow tokens | Phase F builds them in the orb/overlay window |

The prototype screenshots are Chromium renders on Linux; the real Windows window has not been compared yet. That
happens at each phase's visual check, using screenshots of the real application.
