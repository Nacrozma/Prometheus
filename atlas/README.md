# ATLAS Co-Pilot

A local-first AI desktop companion and personal command center. Atlas talks with you through the AI
provider you choose, remembers only what you approve, carries out tasks with a set of permission-checked
tools, and shows everything it can reach on a live **Atlas Map**.

> **Just want to use it on Windows? → [How to install ATLAS Co-Pilot](../INSTALL.md)**
> Latest version: **1.2.0 — the Spatial AI Workshop** —
> **[⬇ download ATLAS-Co-Pilot-Setup-x64.exe](https://github.com/Nacrozma/Prometheus/releases/download/atlas-v1.2.0/ATLAS-Co-Pilot-Setup-x64.exe)**
> · [MSI](https://github.com/Nacrozma/Prometheus/releases/download/atlas-v1.2.0/ATLAS-Co-Pilot-x64.msi)
> · [release page](https://github.com/Nacrozma/Prometheus/releases/tag/atlas-v1.2.0)
> · SHA-256 `13e39fe5166c72ee97ffce37b017b9e5a7859ac652eae684820ef8cece25d361` (also in `SHA256SUMS.txt`)
>
> New in 1.2.0: the **Spatial AI Workshop** — your real projects, tasks, missions, ORBIT sessions and files as cards around a neural visualiser whose states come from real events, with read-only previews (text, PDF/DOCX, images, 3D models) and saved layouts. Also an optional floating orb window and **experimental** webcam hand tracking (both off by default; hand tracking asks for consent first and runs locally). Routing step-ups are now shown, with an option to refuse them, and steps interrupted by closing Atlas are marked uncertain and never re-run automatically. Upgrading from 1.1.0 adds one database column and keeps a backup — see [release notes](docs/releases/ATLAS_1.2.0.md).
> New in 1.1.0: **Neural Genesis**, Atlas's new introduction — a single neuron fires, synapses branch to every edge, they converge into Atlas's neural core, ATLAS decodes, then "Created with love." and the welcome (16.4 s). Every later start shows a 2.7 s wordless version (Settings → Desktop → Start-up animation), and reduced motion gets a still frame. Also fixes stopping a Forge command on Linux, which could kill every process of the user. Upgrading from 1.0.0 keeps everything (no database change) — see [release notes](docs/releases/ATLAS_1.1.0.md).
> New in 1.0.0: **project workspaces** Atlas resumes from (brief, milestones, decisions, blockers, a suggested next step), ORBIT inside projects, approval cards that say what will happen, ten navigation sections, and installs and upgrades proven before every release — see [release notes](docs/releases/ATLAS_1.0.0.md).
> New in 0.7.0: the **ORBIT universe** — a living electric-blue command environment with a particle-torus core, curved connections, chamfered panels with real actions and a full-screen heads-up layer (it also fixes ORBIT freezing with a session open in 0.5.0; 0.6.0 was never published). New in 0.5.0: **ORBIT** (plan out loud with Atlas around the voice ring), Tasks with reminders and a scheduler,
> Command Center and daily briefing, Focus, recap, Knowledge Vault, specialists — see [CHANGELOG](CHANGELOG.md).

### New in 1.1: Neural Genesis

| Synapses reach every edge | The neural core comes online | "Created with love." |
|---|---|---|
| ![Synapses](docs/screenshots/neural-genesis/a-synapses.jpg) | ![Core online](docs/screenshots/neural-genesis/b-online.jpg) | ![Dedication](docs/screenshots/neural-genesis/c-dedication.jpg) |

How it works, the three versions and the rules it follows: [first-launch experience](docs/ATLAS_FIRST_LAUNCH_EXPERIENCE.md).

### New in 1.0: project workspaces

![Project workspace](docs/screenshots/projects-02-workspace.png)

| ORBIT in a project | Immersive ORBIT with the project's milestones |
|---|---|
| ![ORBIT Design mode in a project](docs/screenshots/orbit-09-project-design.png) | ![ORBIT immersive in a project](docs/screenshots/orbit-10-project-immersive.png) |

More: [what's new, in pictures](docs/WHATS_NEW_SCREENSHOTS.md).

![Atlas Map](docs/screenshots/09-map-inspector.png)

| | |
|---|---|
| ![Welcome](docs/screenshots/01-welcome.png) | ![Approval](docs/screenshots/06-approval.png) |
| ![Home](docs/screenshots/14-home.png) | ![Integrations](docs/screenshots/11-integrations.png) |
| ![Atlas Forge](docs/screenshots/15-forge.png) | ![Pair with Prometheus](docs/screenshots/17-siblings-pair.png) |

**New in 0.3.0–0.4.2** (introduction, voice, Voice check, guided setup, tray, global shortcut,
notifications): see [What's new, in pictures](docs/WHATS_NEW_SCREENSHOTS.md).

| ![Introduction with the voice ring](docs/screenshots/17c-introduction-speaking.png) | ![Desktop settings](docs/screenshots/17d0-desktop-settings.png) |
|---|---|
| ![Guided voice setup](docs/screenshots/17b-audio-wizard-speakers.png) | ![Notifications](docs/screenshots/17d-desktop-notifications.png) |

*All screenshots are captured from the real desktop app by the end-to-end test suite (with its scripted test provider).*

## What it does

**The Mind** — streaming conversations with Anthropic (Claude), OpenAI, any OpenAI-compatible service, or
Ollama on your own computer; per-conversation model choice; projects with their own instructions; memory
you can search, edit, pin, scope and delete, with the reason each memory was used.

**The Engine** — 15 built-in tools (calculator, date/time, text & CSV/JSON transforms, workspace file
list/read/create, document drafts, data import/export, memory search/save, web search, diagnostics, provider
health, task status). Every call is schema-validated, time-limited, output-validated and recorded as a task
step in Mission Control.

**The Guardian** — permissions enforced in the trusted Rust core, not just requested of the model.
Read-only tools run freely; anything that writes asks first; consequential actions always ask; destructive
ones are always denied. Each approval covers one exact action (tool + arguments, hashed) and can be used once.
API keys live only in your OS credential store. An emergency stop cancels everything.

**The Atlas** — an interactive graph generated from live state: providers, models, tools, integrations,
memory, projects and running tasks, with active execution paths animated while they run.

## Status

What works now, and what doesn't:

| Area | Status |
|---|---|
| Desktop app, first-run setup, all main screens | Tested end-to-end (real app over WebDriver) on Linux x86_64 and Windows x64 |
| Installer | Every release is installed fresh, upgraded from the previous release (records kept) and uninstalled on a clean Windows runner before it is published |
| Anthropic and OpenAI-compatible streaming, tool calling | Tested against mock servers that replay each API's wire format. Not yet exercised with a live API key. |
| Ollama (local) | Same adapter as OpenAI-compatible; tested against a mock server |
| Web search (Tavily) | Tested against a mock server; needs your Tavily key |
| Windows | CI on Windows: unit, core and frontend tests, Credential Manager round-trip, launch smoke test, and the desktop e2e suite (incl. accessibility audit) all pass; `.exe`/`.msi` installers built. Installers are **unsigned**. See [docs/WINDOWS.md](docs/WINDOWS.md) |
| macOS | CI builds and unit tests pass; not run interactively; unsigned |
| Documents (Knowledge Vault) | TXT, Markdown, **PDF** (text layer; scanned PDFs are refused, no OCR) and **Word .docx**, extracted locally. **Excel is not supported** |
| Voice | Speech-to-text with whisper.cpp, run locally (**Windows only**: no Linux or macOS engine is offered). Read-aloud with local Piper voices through sherpa-onnx (Windows and Linux). Both download on request with SHA-256 checks. Tested in CI with real engines; latency on a real PC not measured |
| Git | In Forge projects only: status, diff, log, commit and create branch (no push, reset or remotes) |
| Email, calendar, cloud files, custom HTTP tools | **Planned**; shown as "not available in this version" |
| Auto-update | **Not implemented**; install new releases manually |

## Quick start (development)

```bash
cd atlas
pnpm install
pnpm tauri dev          # builds the Rust core + shell and opens the app
```

Prerequisites, per-OS notes and the Linux credential-store requirement are in [docs/SETUP.md](docs/SETUP.md).

## Checks

```bash
pnpm typecheck && pnpm lint && pnpm test   # TypeScript, ESLint, Vitest
cargo test --workspace                      # Rust unit + end-to-end core tests
tests/e2e/run.sh                            # drives the real desktop app (Linux, WebDriver)
```

## Repository layout

```
atlas/
  core/          Rust library: the trusted core (providers, tools, policy, approvals, tasks, memory, storage)
  src-tauri/     Tauri 2 desktop shell: window, native dialogs, the IPC command list
  src/           React + TypeScript interface (features/*, components/, lib/, state/, styles/)
  tests/unit/    Vitest unit & component tests
  tests/e2e/     WebDriver tests of the real desktop app
  docs/          Architecture, security, privacy, setup, providers, tools, release, testing, ADRs
```

## Documentation

[Architecture](docs/ARCHITECTURE.md) · [Security](docs/SECURITY.md) · [Privacy](docs/PRIVACY.md) ·
[Setup](docs/SETUP.md) · [Windows](docs/WINDOWS.md) · [Providers](docs/PROVIDERS.md) · [Tool development](docs/TOOL_DEVELOPMENT.md) ·
[Integrations](docs/INTEGRATIONS.md) · [Memory](docs/MEMORY.md) · [Troubleshooting](docs/TROUBLESHOOTING.md) ·
[Release](docs/RELEASE.md) · [Testing](docs/TESTING.md) · [Test report](docs/TEST_REPORT.md) · [Decisions](docs/adr/) · [Changelog](CHANGELOG.md)

**New in 1.2:** [Spatial AI Workshop](docs/workshop/README.md) · [Release notes](docs/releases/ATLAS_1.2.0.md)

**New in 1.1:** [Neural Genesis](docs/ATLAS_FIRST_LAUNCH_EXPERIENCE.md) · [Release notes](docs/releases/ATLAS_1.1.0.md)

**New in 0.4.x:** [Voice](docs/ATLAS_VOICE_ARCHITECTURE.md) · [Desktop presence](docs/ATLAS_DESKTOP_PRESENCE.md) · [What's new, in pictures](docs/WHATS_NEW_SCREENSHOTS.md)

**New in 0.2.0:** [Atlas Forge](docs/FORGE.md) · [Pairing with Prometheus](docs/PAIRING.md) · [Sibling Protocol v1](docs/SIBLING_PROTOCOL.md)
