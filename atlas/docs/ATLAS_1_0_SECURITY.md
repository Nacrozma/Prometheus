# ATLAS 1.0 security review

Scope: everything 1.0 adds or changes (project records, continuity context, project tools, approval facts,
navigation, self-check, release workflow), checked against the 0.7.0 model in `SECURITY.md` and
`TRUST_CENTER.md`, which still applies unchanged.

| Area | Risk considered | Control | Evidence |
|---|---|---|---|
| Project records | Secrets stored as ordinary data | Title, details and brief are refused when the credential detector (`redact::contains_secret`) matches, as for memories | `projects::tests::records_validate_dedupe_and_refuse_secrets` |
| Project records | Flooding by a looping model | Duplicate open records refused; 2,000-record cap; bounded field sizes | same test; `engine::atlas_saves_project_records_as_itself_and_never_duplicates_them` |
| Continuity context | Data from another project sent to a model | Only the conversation's own project is read | `engine::project_records_reach_the_model_only_for_their_own_project` |
| Continuity context | Silent data transfer | Setting to turn it off; size limit; audit event with provider and `left_device`, counts only | same engine test |
| Continuity context | Prompt injection through records | Records are labelled with who entered them; Atlas is told decisions are the user's and not to claim work is done without a record; tools still follow every permission rule, so text in a record cannot approve anything | design review; approval binding unchanged |
| `project.record` tool | Autonomy beyond intent | LocalWrite only, internal, reversible, labelled "saved by Atlas", in the activity; one switch makes it ask first; the category never relaxes Consequential or Destructive | `policy::tests::project_records_follow_their_own_setting_and_nothing_else`; `engine::project_record_asks_first_when_the_owner_turns_off_atlas_recording` |
| `project.record` tool | Closing another project's record | Refused unless the record belongs to the conversation's project | code review (`project_tools.rs`) |
| Approval facts | Model-written reassurance ("this is safe") | Facts come from the tool's declared class, never from model text; the card shows them separately from the model-supplied preview | `approvals::facts_tests`; `engine::local_write_requires_approval_and_runs_once_approved` |
| Approval binding | Bypass | Unchanged: one step, one tool id, one action hash, consumed once; expired at start-up | existing 0.7.0 tests still pass |
| ORBIT link | Linking to a project that does not exist | `orbit_set_project` checks that the project exists; a foreign key clears the link on delete | `projects::tests::deleting_a_project_removes_its_records_and_detaches_orbit` |
| Self-check | Leaking data or keys in a report | Never reads the keyring; report holds counts and record ids only | `selfcheck::tests::fresh_folder_and_upgrade…` asserts no content |
| Self-check | A hidden test hook in the release binary | It is a documented support feature, not a test hook. `no-test-hooks.sh` still checks the release binary | release workflow step |
| Release workflow | Replacing a published release | `--clobber` upload removed; an existing tag fails the job | `atlas-release.yml` |
| Release workflow | Upgrade gate using a tampered old installer | The previous installer is checked against its release's `SHA256SUMS.txt` before running | `install-gates.ps1` |
| Exports | Records missing from exports | Project export v2 and full export include records (still no credentials) | code review |

**Result:** no critical or high findings open. Unchanged limitations: the installer is unsigned; the OS keyring
protects keys only as well as the user's Windows account does.
