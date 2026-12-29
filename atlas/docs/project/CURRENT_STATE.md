# Current state

**Updated:** 2026-12-29 · **Branch:** `claude/prometheus-ai-evaluation-pxqzfr` (the repository's default branch;
there is no `main`) · **Latest published:** [atlas-v1.2.0](https://github.com/Nacrozma/Prometheus/releases/tag/atlas-v1.2.0)
(2026-12-28, the Spatial AI Workshop plus A1; setup SHA-256 `13e39fe5166c72ee97ffce37b017b9e5a7859ac652eae684820ef8cece25d361`, MSI `9a277853c9b19b5113fb9356dcc078476628b23ba22e1865df463e13d21367d3`,
release run 52246941584 at `05c5ea5`: checks, build, no-test-hooks check, fresh install, upgrade from 1.1.0 (schema 11 → 12
with backup) and uninstall all passed on Windows). Published on the owner's go-ahead under the standing release
authorisation. Previous: 1.1.0 (2026-12-05, `90fde5f6…b8816`), 1.0.0 (2026-12-01, `4b4119e7…ad44d3`), 0.7.0 (2026-11-21). 0.6.0 was never published.

**Presence (2026-12-29, in progress):** the owner-approved "ATLAS Co-Pilot — Presence Evolution" programme (phases A–L).
**Phase A done:** architecture audit `docs/PRESENCE_ARCHITECTURE_AUDIT.md` and visual prototype `docs/presence/`
(10 orb states on the real orb code, overlay, conversation, conversational approval, notices, settings, privacy;
compared with production at 1320×860). **Phase B done:** the core owns the Presence state (`core/src/presence.rs`,
11 states derived from capture, playback and the core's own activity records; refusals recorded in a 64-entry
history); Private mode is saved in settings and enforced by the core (listening and transcription refused, audited,
tray check item); a second, optional system-wide talk shortcut (default Ctrl+Shift+Space, validated, never the
same as summon); Settings → Presence. See `docs/PRESENCE_ARCHITECTURE.md`. No version change. Not yet verified on
Windows hardware: a talk-shortcut press from another app and the tray item. **Phase C done:** the local wake word
“ATLAS” (off by default): sherpa-onnx keyword spotter (zipformer gigaspeech 3.3M int8, Apache-2.0, a pinned and
hash-checked catalog download) run in the core through the C API of the sherpa-onnx engine ATLAS already installs;
the window streams 100 ms blocks of 16 kHz audio while the core allows it; refused when off or in Private mode;
cooldown, ignored-while-speaking, counts and timings; sensitivity presets from a synthetic evaluation; a persistent
ear indicator that turns it off in one click; a tray item; a wake starts a recording that ends by itself and leaves
the request in the message box. Real engine on Linux: 9/10 synthesised requests, 0 false wakes on 14 other
sentences, 95th percentile under 10 ms per 100 ms block. Not verified: a real voice and microphone, the Windows
runtime inside the app, monitoring while the window is hidden, the end-to-end wake latency. Windows CI (real
engine): 8/10, 0 false wakes, 95th percentile 8.2 ms. **Phase D done:** voice modes Hands-free / Push-to-talk /
Review before sending (default) / Private, owned by the core (`presence.mode`, audited, migrated from
`voice.auto_send`), switchable in Settings → Presence, beside the microphone and in the tray; a core speech
check (`core/src/voice/speech.rs`) skips recognition of silent recordings and marks doubtful transcripts
(cut off, too little speech, noise phrases, repetition, too many words, garbled), which are never sent unread;
adaptive end of speech for Hands-free; Hands-free replies read aloud; a quiet tone answers a wake. Not
verified: real voices and rooms for the doubt rules and end-of-speech values; tray items on Windows. Next:
Phase E (barge-in under 250 ms, with echo cancellation).

**Next generation (2026-12-13):** baseline audit `docs/NEXT_GENERATION_AUDIT.md`. The owner's transformation programme
assigned A0 and A1 first. **A0 done:** README status table corrected (PDF and DOCX supported, Excel not; Windows-only
speech-to-text; local read-aloud; Forge Git), `KNOWN_ISSUES.md` corrected (Ubuntu hang moved to Resolved, bundle size
re-measured, intermittent specialists e2e test and the routing step-up recorded), the routing description in
`docs/PROVIDERS.md` corrected, and the 8 ORBIT lint warnings fixed (lint 0/0). **A1 done (released in 1.2.0):** routing
step-ups are detected and shown as a warning in the conversation; an optional "Never step up automatically" setting
refuses instead. After a restart, a step that was running is `uncertain` (never cancelled, never re-run), its task
`recoverable`; Mission Control offers a read-only check, stores the evidence and records the owner's decision; only
read-only offline steps may be re-run by hand. Schema 12 (additive `task_steps.recovery`).

**Spatial AI Workshop (2026-12-27, released in 1.2.0 on 2026-12-28):** the owner's "ATLAS Co-Pilot — Spatial AI Workshop"
specification. A new page (rail → Projects group). Real project records, tasks, missions, ORBIT sessions and workspace
files are shown as cards around a neural visualiser whose 13 states come from real events. The page also has:
- read-only previews: text, PDF/DOCX, images and STL/OBJ/GLB 3D;
- layouts per canvas in `atlas_meta` (no migration);
- an activity panel built from existing data;
- approvals still decided only in the existing approval card.

Also added:
- a floating orb window (off by default);
- **experimental** webcam hand tracking: off by default, consent first, local MediaPipe, hash-pinned model
  downloaded on request, gestures limited to spatial manipulation;
- Settings → Workshop & orb.

The CSP gained `'wasm-unsafe-eval'`, `connect-src 'self'` and `img-src blob:`, with reasons in `docs/SECURITY.md`.
Fixed: the rail's scroll area swallowed clicks in WebKitGTK when it overflowed.

Full description, verification, measurements, mockup comparison and deferred items: `docs/workshop/README.md`.
Not verified: a live webcam, and the orb on Windows and macOS.

## Neural Genesis (released in 1.1.0, 2026-12-05)
New introduction (16.4 s story: synapses → neural core → ATLAS → "Created with love." → welcome), a 2.7 s everyday
start-up (Settings → Desktop → Start-up animation, default on; never with reduced motion or when started hidden) and a
reduced-motion still version. Doc: `docs/ATLAS_FIRST_LAUNCH_EXPERIENCE.md`. Also fixed: Forge `kill_tree` used
`kill -KILL -<pgid>`, which procps-ng 4.0.4 turns into `kill(-1)` for ids starting with 1. That was the cause of the Ubuntu CI
job being killed since November, and a real risk on Linux desktops; it now uses `killpg`. Published on the owner's
instruction ("Release them ALL") after every Windows gate passed; not yet watched on a physical Windows PC. The upgrade
gate now requires a pre-upgrade backup only when the schema changes (owner-approved; 1.0.0 → 1.1.0 keeps schema 11). Root handover: `../../docs/SESSION_HANDOVER.md`.

## ATLAS 1.0 (complete)

Specification: the owner's "ATLAS 1.0 — The Complete AI Co-Pilot Evolution". Audit, plan and every 1.0
document live in `docs/ATLAS_1_0_*.md`; release notes in `docs/releases/ATLAS_1.0.0.md`.

| Milestone | Status |
|---|---|
| Phase 0 audit and plan | Done |
| M1 project workspaces (schema 11, records, overview, next step, continuity context, tools, page) | Done, tested |
| M2 ORBIT in projects | Done, tested, screenshots |
| M3 approval facts | Done, tested |
| M4 Command Centre (ten sections, Home projects) | Done, tested |
| M5 self-check, install/upgrade/uninstall gates, version 1.0.0 | Done; gates run on Windows in `atlas-release` |
| M6 documentation | Done |
| M7 publish 1.0.0 | **Published** 2026-12-01 ([run](https://github.com/Nacrozma/Prometheus/actions/runs/46672388186)); final report: `docs/ATLAS_1_0_FINAL_REPORT.md` |

## Standing rules from the owner
* Every new feature gets a screenshot in `docs/screenshots/` and `docs/WHATS_NEW_SCREENSHOTS.md`.
* Standing authorisation to publish new versions when every release check passes (root `CLAUDE.md` §20). Never
  replace a published release (the release workflow now refuses an existing tag).
* Do not change voice recognition defaults or tune latency without a Voice check report.
* Atlas and Prometheus stay separate projects; `prometheus.py` is not modified for ATLAS work.
* The welcome line never uses the owner's name. The dedication is exactly "Created with love."

## Open items (not blockers)
Intermittent specialists e2e test (unresolved); restart checks exist only for files.create and docs.draft (other
write tools are "unknown" and left to the owner); no OCR or semantic
search; specialist teams sequential; Forge
folders not linked to projects; installer unsigned; paid providers never run live; voice latency not measured.
See `KNOWN_ISSUES.md`.

## Next
After 1.0: deferred items in `docs/ATLAS_1_0_IMPLEMENTATION_PLAN.md` (OCR and semantic search, research reports, Forge folders linked to projects, parallel specialists). A real-PC check of 1.0 was done by the owner on 2026-12-02 (reported working very well).
