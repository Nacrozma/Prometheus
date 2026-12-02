# Known issues and open validation

| Item | Status |
|---|---|
| Voice on real hardware | Owner reports it works smoothly with a slight delay before answers (2026-11-12). No measurements: Voice check report still wanted |
| Tray, global shortcut, system notification on a real desktop | 1.0 checked on a real Windows PC by the owner (2026-12-02): reported working very well; details not recorded |
| macOS | Builds in CI; never launched by a person |
| Linux | No speech recognition; no global shortcut on Wayland; second launch opens a second window |
| Paid AI providers, Prometheus's real model | Never run live (needs the owner's keys) |
| Installer not code-signed | Needs a certificate |
| Frontend is one 1.1 MB script | Still one bundle in 1.0 |
| Ubuntu push CI: `cargo test --workspace` hangs to the 1 h limit | Pre-existing since 0.7.0; passes locally and on the Windows release runner. Suspected: credential store on a headless runner |
| Forge engine test `forge_debugger_reproduces_fixes…` | Failed once on the Windows release runner (second test run saw the old code); passes locally. The assertion now prints the edit result and the file to diagnose a recurrence |
| Project records in context | Rule-based next step only; no model-written project summaries (by design) |
