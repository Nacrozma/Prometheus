# Release checklist: Prometheus Desktop

A release is published **only with the owner's explicit approval**. CI builds an installer artifact;
it never creates a GitHub release.

## Gates (0.1.0 status; 2.0.0: see the release page and RENAISSANCE_TEST_REPORT.md)
| # | Gate | Status |
|---|---|---|
| 1 | Full test suite passes on Linux | ✅ 467 passed, 2 skipped (this environment) |
| 2 | Full test suite passes on Windows | ✅ `tests-windows` job (run 4) |
| 3 | PyInstaller build; no personal state or keys in the bundle | ✅ CI check |
| 4 | Packaged app self-test (all pages, gated tools, a real calculation) | ✅ CI + local Linux frozen build |
| 5 | Packaged child-Python mode (run_code / Forge tests) | ✅ CI + local |
| 6 | Silent per-user install; data in `%APPDATA%`; nothing written to the program folder | ✅ CI (Windows VM) |
| 7 | Upgrade keeps user data; one uninstall entry with the new version (since 2026-12-13: upgrade from the previous published release with seeded memory, conversations, sessions, experiments, reminder and settings verified by the new code; before that, from the same code built as 0.0.9 with one marker file) | ✅ CI (Windows VM) |
| 8 | Uninstall removes the program, keeps data | ✅ CI (Windows VM) |
| 9 | Installer size and SHA-256 recorded | ✅ build-report.txt in the artifact (values below) |
| 10 | Screenshots of every section | ✅ `screenshots/01–15` (Linux, software OpenGL) |
| 11 | Manual check on a physical Windows PC: window, orb on a GPU, tray, notification, start at sign-in, a real conversation with a provider key, approval card, voice output | ❌ **not done**: needs the owner |
| 12 | Code signing | ❌ not available (installer is named `-unsigned`) |
| 13 | Owner approval to publish | ✅ given 2026-11-17 for 2.0.0 (the owner tests on a physical PC after publishing) |

## Release record: 2.0.0 (published 2026-11-17)
| | |
|---|---|
| Release | [prometheus-desktop-v2.0.0](https://github.com/Nacrozma/Prometheus/releases/tag/prometheus-desktop-v2.0.0) |
| Installer | `Prometheus-Setup-2.0.0-x64-unsigned.exe`, 52.0 MB |
| SHA-256 | `2a5a775620114abda176e02ad5e090eb09f3062b5498c8851a4e4bc5edcfaadd` |
| Built and checked by | [prometheus-desktop run 13](https://github.com/Nacrozma/Prometheus/actions/runs/44136900224) (tests, build, self-test, install, upgrade, uninstall, then publish) at commit `cc9ca56` |
| Physical-PC check | pending (the owner) |

## Build record (0.1.0, never published)
| | |
|---|---|
| Version | 0.1.0 |
| Installer | `Prometheus-Setup-0.1.0-x64-unsigned.exe` |
| Size | 49.4 MB |
| SHA-256 | `c168c1e2ff5526e26127e61f9fc21abc93ec0e56eff5b3744a8971c2f5d019a7` |
| Installed folder | 164.8 MB |
| Built by | [prometheus-desktop run 4](https://github.com/Nacrozma/Prometheus/actions/runs/43269570303) (artifact `prometheus-desktop-windows-x64-unsigned`, kept 14 days) |

## To publish (after gates 11–13)
1. Bump `app/__init__.py:__version__` and `APP_VERSION` in the workflow; push; wait for green.
2. Download the artifact; check the SHA-256.
3. With the owner's approval: create a GitHub release `prometheus-desktop-vX.Y.Z`, attach the
   installer and `SHA256SUMS.txt`, state "unsigned" and link KNOWN_LIMITATIONS.
4. Update the download link in WINDOWS_INSTALLATION.md.
