# Test strategy

| Layer | Where | What | Runs |
|---|---|---|---|
| Core (existing) | `tests/test_*.py` (safety, memory graph, Forge, patch gate, engineering, arm, reflection, Obsidian, GUI HUD…) | Behaviour of the unchanged core | Linux (this environment), **Windows CI** (`tests-windows` job) |
| Core changes | `tests/test_desktop_core.py` | Defaults unchanged; state in `PROMETHEUS_HOME`; tools confined to `PROMETHEUS_WORKSPACE`; router reload; unconfigured router | Linux, Windows |
| Desktop layer | `tests/test_desktop_app.py` | Path rules, credentials (fake keyring, no key echo), settings types/quarantine, single instance, data import (backup, verify, rollback, source untouched), child-Python mode, launcher run as a script, offscreen window smoke test of all 11 pages + approval gating | Linux, Windows |
| Everyday CI | `.github/workflows/prometheus-tests.yml` | Full test suite; desktop `--self-test`; upgrade gate from source (seed, files, verify) | Linux, every push and pull request outside `atlas/` |
| Packaged app | `.github/workflows/prometheus-desktop.yml` | PyInstaller build; no personal state in bundle; `--self-test` of the folder build; child-Python mode; silent install of the **previous published release** (its real installer, SHA-256 checked); that release's code seeds real user data (`packaging/upgrade_gate.py seed`: memory added/confirmed/forgotten, conversation, terminal session, experiments + CSV table, reminder, settings); upgrade; one uninstall entry; files byte-identical after the installer; the new code reads every item back and re-runs the experiments, before and after the upgraded app starts; uninstall removes program, keeps data; size + SHA-256 | Windows VM (GitHub-hosted), release tags and manual dispatch |
| Visual | `docs/desktop-evolution/screenshots/` | Real screenshots of the running app (Xvfb, software OpenGL) | manual, this environment |

Isolation: every test that starts the app uses throwaway `PROMETHEUS_HOME`/`PROMETHEUS_WORKSPACE`
folders, in a subprocess, so the developer's real memory and sessions are never touched.

Not automated: real microphone/speaker, real tray clicks on a desktop, multi-monitor/DPI, a physical
Windows PC (see KNOWN_LIMITATIONS).
