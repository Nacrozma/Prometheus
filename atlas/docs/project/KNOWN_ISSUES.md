# Known issues and open validation

| Item | Status |
|---|---|
| Voice on real hardware | Owner reports it works smoothly with a slight delay before answers (2026-11-12). No measurements: Voice check report still wanted |
| Tray, global shortcut, system notification on a real desktop | 1.0 checked on a real Windows PC by the owner (2026-12-02): reported working very well; details not recorded |
| macOS | Builds in CI; never launched by a person |
| Linux | No speech recognition; no global shortcut on Wayland; second launch opens a second window |
| Paid AI providers, Prometheus's real model | Never run live (needs the owner's keys) |
| Installer not code-signed | Needs a certificate |
| Frontend is mostly one script | Main bundle 1,370 kB (408 kB gzip); only the Atlas Map (199 kB) is split out. Measured 2026-12-13 with `vite build` |
| Forge engine test `forge_debugger_reproduces_fixes…` | Failed once on the Windows release runner (second test run saw the old code); passes locally. The assertion now prints the edit result and the file to diagnose a recurrence |
| Project records in context | Rule-based next step only; no model-written project summaries (by design) |
| e2e test "specialists: a mission runs in order…" | **Unresolved, intermittent.** It sometimes times out waiting for "Planner finished its part." (10 s): Ubuntu push run 47560921780 (2026-12-05, a docs-only commit), and an earlier Windows e2e failure in run 47158163324. It passes on re-runs and in release runs. Cause not found; a deterministic replacement for the timing-sensitive wait is planned |

## Resolved

| Item | Resolution |
|---|---|
| Ubuntu push CI: `cargo test --workspace` hanging to the 1 h limit (since 0.7.0) | Fixed in 1.1.0 (`5df6fad`): Forge's `kill_tree` ran `kill -KILL -<pgid>`, which procps-ng 4.0.4 turns into `kill(-1)` for ids starting with 1 and so killed the CI runner's processes. It now calls `killpg` (`core/src/forge/runner.rs`). The Ubuntu Rust job has passed on every push since |
| Model routing could step up to a more expensive tier without a warning | Fixed 2026-12-13 (next-generation A1, unreleased): a step-up is detected (`Route::stepped_up`) and shown as a warning notice in the conversation and on the live reply; Settings → Model routing → "Never step up automatically" refuses instead (`core/src/providers.rs`, tests in `providers.rs` and `core/tests/engine.rs`) |
| A running action cut by a crash was recorded as "cancelled" | Fixed 2026-12-13 (A1, unreleased): it is recorded as `uncertain` and its task as `recoverable`; never re-run; a read-only check records evidence; the owner records the decision (`core/src/recovery.rs`, `core/tests/restart_recovery.rs`) |
| 8 `react-hooks/exhaustive-deps` lint warnings in `src/features/orbit/Orbit.tsx` | Investigated 2026-12-13: none was a live stale-closure bug (the captured values were stable store actions, a stable `reload`, state setters, or an edge-triggered effect guarded by a ref). All eight fixed without changing behaviour; lint is now 0 errors and 0 warnings |
