# ATLAS 1.0.0 release checklist

Every box is checked only with evidence (a commit, a test name or a workflow run). See `ATLAS_1_0_FINAL_REPORT.md`
for the run links.

## Before the build
- [x] Version 1.0.0 in `package.json`, `src-tauri/tauri.conf.json`, workspace `Cargo.toml`, `Cargo.lock` (the
      workflow refuses a tag that disagrees)
- [x] Schema change additive, backup before upgrade (`ATLAS_1_0_MIGRATION.md`)
- [x] Local: typecheck, lint (0 errors), vitest, `cargo test --workspace`
- [x] Security review written (`ATLAS_1_0_SECURITY.md`); no open critical or high findings
- [x] Release notes (`docs/releases/ATLAS_1.0.0.md`) separate new from improved, and say what was and was not tested

## Release workflow (`atlas-release`, Windows)
- [x] Dry run (`publish: false`) green ([run 46668798785](https://github.com/Nacrozma/Prometheus/actions/runs/46668798785)): checks, build, test-hook check, install / upgrade / uninstall gates
- [x] Publishing run green with tag `atlas-v1.0.0` ([run 46672388186](https://github.com/Nacrozma/Prometheus/actions/runs/46672388186))
- [x] `SHA256SUMS.txt` computed from the final installer in that run
- [x] Earlier releases untouched (the workflow refuses an existing tag)

## After publishing
- [x] Download the published installer and compare its SHA-256 with `SHA256SUMS.txt`
- [x] README, INSTALL.md, root README links point to `atlas-v1.0.0`
- [x] CHANGELOG, `docs/project/CURRENT_STATE.md`, `RELEASE_HISTORY.md` updated
- [x] `ATLAS_1_0_FINAL_REPORT.md` filled in with the release URL, installer URL, checksum and tag

## Not required for this release (stated in the notes)
- Code signing (no certificate)
- Live provider tests (no keys)
- Voice on physical hardware (no device; voice unchanged)
