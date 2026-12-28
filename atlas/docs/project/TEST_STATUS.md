# Test status

| Date | Commit | Rust | Frontend | Python | End-to-end | CI | Install/upgrade |
|---|---|---|---|---|---|---|---|
| 2026-12-28 | 1.2.0 release (`05c5ea5`) | pass in the release workflow's checks | pass (typecheck, tests) | n/a | not re-run (same code as 52155883390) | atlas-release.yml 52246941584: windows and publish pass | Windows: fresh install schema 12 integrity ok; upgrade 1.1.0 → 1.2.0 (v11 → v12, backup written, all records present); uninstall keeps data — ALL INSTALL GATES PASSED |
| 2026-12-27 | Spatial AI Workshop (released in 1.2.0) | 275 pass, 0 fail, 7 ignored (`cargo test --workspace`); new: 6 `workshop`, 1 `orb` | 156 pass (new: 24 Workshop and gesture tests); typecheck clean; lint 0/0 | n/a | local Linux: 28 of 28 + restart 1 (third full run; one earlier run had the intermittent voice reduced-motion test fail and the Workshop test fail after it, one earlier run failed on a test assumption since fixed); hand tracking harness: real model detected a hand in a still photo | atlas.yml 52155883390 (`9425467`): build Linux/Windows/macOS and e2e Linux/Windows all pass | settings without `workshop` load with defaults (struct-level `serde(default)`); no schema change |
| 2026-12-13 | A1 (routing step-up warning/block; restart recovery, schema 12; unreleased) | 268 pass, 7 ignored (`cargo test --workspace`); new `restart_recovery.rs` 7 pass | 132 pass; typecheck clean; lint 0/0 | n/a | on push (atlas.yml) | see run for this commit | schema 11 → 12 tested in `restart_recovery.rs` |
| 2026-12-13 | A0 (docs + ORBIT lint fixes, 1.1.0 code otherwise) | not re-run (no Rust change) | 127 pass; typecheck clean; lint 0 errors, 0 warnings | n/a | on push (atlas.yml) | see run for this commit | not affected |
| 2026-11-15 | 0.5.0 stage 7 (unreleased) | 235 pass | 92 pass | not run | 28 of 28 (27 + restart 1) | on push | Schema 1–8 → 9 tested |
| 2026-11-15 | 0.5.0 stage 6 (unreleased) | 222 pass | 88 pass | not run | 27 of 27 (26 + restart 1) | on push | Schema 1–7 → 8 tested |
| 2026-11-14 | 0.5.0 stage 5 (unreleased) | 209 pass | 82 pass | not run | 26 of 26 (25 + restart 1) | on push | Schema 1–6 → 7 tested |
| 2026-11-14 | 0.5.0 stage 4 (unreleased) | 184 pass | 75 pass | not run | 25 of 25 (24 + restart 1) | on push | Schema 1–5 → 6 tested |
| 2026-11-11 | 2d6697d (0.4.2) | 143 pass | 61 pass | 409 pass | 19 of 19 | 5 of 5 green | Pass from 0.4.1 and 0.3.0 |

**Run locally:** `cargo test --workspace -j 3`, `pnpm typecheck && pnpm lint && pnpm test`,
`SKIP_BUILD=1 bash tests/e2e/run.sh` (after `pnpm tauri build --debug --no-bundle --features e2e`;
runs the main suite, then the restart phase). Production check: `tests/release/no-test-hooks.sh <binary>`.
Use `CARGO_INCREMENTAL=0` and `-j 3`: the build machine restarts under heavier load.
