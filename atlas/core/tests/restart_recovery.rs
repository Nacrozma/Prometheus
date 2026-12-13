//! Restart recovery (A1): an action that was running when Atlas stopped is never replayed.
//!
//! Each test builds a real file-backed database, leaves work in the state the dispatcher leaves it
//! at the moment of a crash (the step is marked `running` immediately before the tool executes,
//! `tools/dispatch.rs`), drops Atlas, and opens the same database again through `Atlas::new`, which
//! is the real start-up path. Nothing in these tests runs a recovered action except an explicit,
//! permitted owner retry of a read-only, offline step.

use atlas_core::credentials::MemorySecrets;
use atlas_core::error::AtlasError;
use atlas_core::events::RecordingBus;
use atlas_core::tasks::{self, StepDecision, TaskStatus};
use atlas_core::tools::builtin::test_tools::{Echo, SendMessage};
use atlas_core::tools::{action_hash, ActionPreview, PermissionClass};
use atlas_core::{approvals, audit, Atlas, AtlasConfig};
use serde_json::{json, Value};
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicUsize, Ordering};
use std::sync::Arc;

struct Rig {
    _dir: tempfile::TempDir,
    db: PathBuf,
    ws: PathBuf,
    sent: Arc<AtomicUsize>,
}

impl Rig {
    fn new() -> Rig {
        let dir = tempfile::tempdir().unwrap();
        let db = dir.path().join("atlas.db");
        let ws = dir.path().join("workspace");
        std::fs::create_dir_all(&ws).unwrap();
        Rig { db, ws, _dir: dir, sent: Arc::new(AtomicUsize::new(0)) }
    }
    /// Start Atlas on the rig's database, as the app does at launch.
    fn start(&self) -> Arc<Atlas> {
        let a = Atlas::new(AtlasConfig {
            db_path: Some(self.db.clone()),
            secrets: Arc::new(MemorySecrets::default()),
            bus: Arc::new(RecordingBus::default()),
            factory: None,
            version: "t".into(),
            data_dir: None,
        })
        .unwrap();
        a.registry.register(Arc::new(Echo::new())).unwrap();
        a.registry.register(Arc::new(SendMessage::new(self.sent.clone()))).unwrap();
        if a.settings().unwrap().workspace_dir.is_none() {
            a.ensure_workspace(&self.ws).unwrap();
        }
        a
    }
    /// Start Atlas without touching the configured workspace (it may be missing).
    fn start_without_workspace(&self) -> Arc<Atlas> {
        Atlas::new(AtlasConfig {
            db_path: Some(self.db.clone()),
            secrets: Arc::new(MemorySecrets::default()),
            bus: Arc::new(RecordingBus::default()),
            factory: None,
            version: "t".into(),
            data_dir: None,
        })
        .unwrap()
    }
}

/// Put a step in the state the dispatcher leaves it in at the instant a tool starts executing.
fn running_step(a: &Atlas, task: &str, tool: &str, input: Value, permission: PermissionClass) -> String {
    let hash = action_hash(tool, &input);
    let id = tasks::add_step(&a.db, task, tool, "call", &input, permission, &hash).unwrap();
    tasks::update_step(&a.db, &id, "running", None, None, None, None).unwrap();
    id
}

fn running_task(a: &Atlas, request: &str) -> String {
    let t = tasks::create(&a.db, None, request).unwrap();
    tasks::transition(&a.db, &t, TaskStatus::Running).unwrap();
    t
}

fn step(a: &Atlas, task: &str, id: &str) -> tasks::Step {
    tasks::steps(&a.db, task).unwrap().into_iter().find(|s| s.id == id).unwrap()
}

fn audit_kinds(a: &Atlas) -> Vec<String> {
    audit::recent(&a.db, 200, None).unwrap().into_iter().map(|e| e.kind).collect()
}

fn exists(ws: &Path, rel: &str) -> bool {
    ws.join(rel).exists()
}

#[tokio::test]
async fn a_write_cut_by_a_crash_becomes_uncertain_and_is_never_replayed() {
    let rig = Rig::new();
    let a = rig.start();
    let task = running_task(&a, "write the note and tell Sam");
    let write = running_step(&a, &task, "files.create", json!({"path": "notes/plan.md", "content": "the plan"}), PermissionClass::LocalWrite);
    // A second step that had not started yet, waiting for approval.
    let input = json!({"to": "sam", "body": "done"});
    let later = tasks::add_step(&a.db, &task, "test.send_message", "c2", &input, PermissionClass::Consequential, &action_hash("test.send_message", &input)).unwrap();
    tasks::update_step(&a.db, &later, "awaiting_approval", None, None, None, None).unwrap();
    let preview = ActionPreview { action: "send".into(), target: "sam".into(), details: "d".into(), consequences: "c".into() };
    let ap = approvals::create(&a.db, &task, &later, "test.send_message", &action_hash("test.send_message", &input), &preview).unwrap();
    drop(a); // the crash

    let b = rig.start();
    let detail = b.task_detail(&task).unwrap();
    assert_eq!(detail.task.status, TaskStatus::Recoverable, "a task with an uncertain action needs the owner's check");
    let w = step(&b, &task, &write);
    assert_eq!(w.status, tasks::UNCERTAIN, "a running write is uncertain, not cancelled");
    assert!(w.error.as_deref().unwrap().contains("not known"), "{:?}", w.error);
    assert!(w.recovery.is_none());
    assert_eq!(step(&b, &task, &later).status, "cancelled", "a step that never started did not run");
    assert!(approvals::consume(&b.db, &ap, "test.send_message", &action_hash("test.send_message", &input)).is_err(), "approvals expire at restart");
    assert!(!exists(&rig.ws, "notes/plan.md"), "recovery wrote nothing");
    assert!(audit_kinds(&b).contains(&"tasks.recovered".to_string()));

    // Nothing can replay it: no retry (it writes), no dismissal, no decision before a check.
    assert!(matches!(b.retry_step(&write).await, Err(AtlasError::PermissionDenied(_))));
    assert!(matches!(b.dismiss_task(&task), Err(AtlasError::Conflict(_))));
    assert!(matches!(b.resolve_step(&write, StepDecision::DidNotHappen), Err(AtlasError::Conflict(_))));
    assert!(matches!(b.resolve_step(&write, StepDecision::Retried), Err(AtlasError::Validation(_))));

    // The read-only check: the file is not there, so it most likely did not happen.
    let rec = b.reconcile_step(&write).unwrap();
    assert_eq!(rec["checks"][0]["conclusion"], "not_applied", "{rec}");
    assert_eq!(rec["checks"][0]["retry_allowed"], false);
    assert!(!exists(&rig.ws, "notes/plan.md"), "the check only looks");
    assert_eq!(step(&b, &task, &write).status, tasks::UNCERTAIN, "a check alone decides nothing");
    assert!(audit_kinds(&b).contains(&"task.step_reconciled".to_string()));

    // The owner's decision is recorded with the evidence it was based on.
    let rec = b.resolve_step(&write, StepDecision::DidNotHappen).unwrap();
    assert_eq!(rec["decision"]["decision"], "did_not_happen");
    assert_eq!(rec["decision"]["by"], "user");
    assert_eq!(rec["decision"]["based_on_check_at"], rec["checks"][0]["checked_at"]);
    let w = step(&b, &task, &write);
    assert_eq!(w.status, "resolved_not_done");
    assert_eq!(w.recovery.as_ref().unwrap()["checks"].as_array().unwrap().len(), 1);
    assert!(audit_kinds(&b).contains(&"task.step_resolved".to_string()));
    assert_eq!(b.task_detail(&task).unwrap().task.status, TaskStatus::Interrupted, "nothing uncertain is left");
    assert!(matches!(b.resolve_step(&write, StepDecision::Happened), Err(AtlasError::Conflict(_))), "decided once");
    b.dismiss_task(&task).unwrap();
    assert!(!exists(&rig.ws, "notes/plan.md"));
    assert_eq!(rig.sent.load(Ordering::SeqCst), 0, "nothing was sent at any point");

    // The decision survives another restart.
    drop(b);
    let c = rig.start();
    let w = step(&c, &task, &write);
    assert_eq!(w.status, "resolved_not_done");
    assert_eq!(w.recovery.unwrap()["decision"]["decision"], "did_not_happen");
}

#[tokio::test]
async fn the_check_finds_a_write_that_landed_before_the_crash() {
    let rig = Rig::new();
    let a = rig.start();
    let task = running_task(&a, "two notes");
    let landed = running_step(&a, &task, "files.create", json!({"path": "a.md", "content": "exactly this"}), PermissionClass::LocalWrite);
    let other = running_step(&a, &task, "files.create", json!({"path": "b.md", "content": "intended"}), PermissionClass::LocalWrite);
    // The first write reached the disk before the crash; b.md holds something else.
    std::fs::write(rig.ws.join("a.md"), "exactly this").unwrap();
    std::fs::write(rig.ws.join("b.md"), "someone else's text").unwrap();
    drop(a);

    let b = rig.start();
    assert_eq!(b.task_detail(&task).unwrap().task.status, TaskStatus::Recoverable);
    let r = b.reconcile_step(&landed).unwrap();
    assert_eq!(r["checks"][0]["conclusion"], "applied", "{r}");
    assert_eq!(r["checks"][0]["observed"]["matches_action"], true);
    let r = b.reconcile_step(&other).unwrap();
    assert_eq!(r["checks"][0]["conclusion"], "different", "{r}");
    assert_eq!(std::fs::read_to_string(rig.ws.join("b.md")).unwrap(), "someone else's text", "nothing was overwritten");
    b.resolve_step(&landed, StepDecision::Happened).unwrap();
    assert_eq!(b.task_detail(&task).unwrap().task.status, TaskStatus::Recoverable, "one step is still uncertain");
    b.resolve_step(&other, StepDecision::Unknown).unwrap();
    assert_eq!(step(&b, &task, &landed).status, "resolved_done");
    assert_eq!(step(&b, &task, &other).status, "resolved_unknown");
    assert_eq!(b.task_detail(&task).unwrap().task.status, TaskStatus::Interrupted);
}

#[tokio::test]
async fn a_draft_is_matched_by_its_exact_content() {
    let rig = Rig::new();
    let a = rig.start();
    let task = running_task(&a, "drafts");
    let done = running_step(&a, &task, "docs.draft", json!({"title": "Trip plan", "body_markdown": "Day 1: canals"}), PermissionClass::LocalWrite);
    let missing = running_step(&a, &task, "docs.draft", json!({"title": "Trip plan", "body_markdown": "Day 2: museums"}), PermissionClass::LocalWrite);
    // The first draft was saved (as the tool saves it) before the crash; the second was not.
    std::fs::create_dir_all(rig.ws.join("Drafts")).unwrap();
    std::fs::write(rig.ws.join("Drafts/trip-plan.md"), "# Trip plan\n\nDay 1: canals\n").unwrap();
    drop(a);

    let b = rig.start();
    assert_eq!(b.reconcile_step(&done).unwrap()["checks"][0]["conclusion"], "applied");
    let r = b.reconcile_step(&missing).unwrap();
    assert_eq!(r["checks"][0]["conclusion"], "not_applied", "{r}");
    assert!(!exists(&rig.ws, "Drafts/trip-plan-2.md"), "the check created nothing");
}

#[tokio::test]
async fn a_send_cut_by_a_crash_cannot_be_checked_or_replayed_only_decided() {
    let rig = Rig::new();
    let a = rig.start();
    let task = running_task(&a, "tell Sam");
    let send = running_step(&a, &task, "test.send_message", json!({"to": "sam", "body": "hi"}), PermissionClass::Consequential);
    drop(a);

    let b = rig.start();
    assert_eq!(step(&b, &task, &send).status, tasks::UNCERTAIN);
    let r = b.reconcile_step(&send).unwrap();
    assert_eq!(r["checks"][0]["conclusion"], "unknown", "Atlas cannot see whether a message arrived: {r}");
    assert_eq!(r["checks"][0]["retry_allowed"], false);
    assert!(matches!(b.retry_step(&send).await, Err(AtlasError::PermissionDenied(_))));
    b.resolve_step(&send, StepDecision::Unknown).unwrap();
    assert_eq!(rig.sent.load(Ordering::SeqCst), 0, "the message was never sent again");
    drop(b);
    let c = rig.start();
    assert_eq!(rig.sent.load(Ordering::SeqCst), 0, "a later start does not replay it either");
    assert_eq!(step(&c, &task, &send).status, "resolved_unknown");
}

#[tokio::test]
async fn a_read_only_step_cut_by_a_crash_can_be_run_again_only_after_its_check() {
    let rig = Rig::new();
    let a = rig.start();
    let task = running_task(&a, "echo");
    let echo = running_step(&a, &task, "test.echo", json!({"message": "hi"}), PermissionClass::ReadOnly);
    drop(a);

    let b = rig.start();
    assert_eq!(step(&b, &task, &echo).status, tasks::UNCERTAIN);
    assert_eq!(b.task_detail(&task).unwrap().task.status, TaskStatus::Recoverable);
    assert!(matches!(b.retry_step(&echo).await, Err(AtlasError::Conflict(_))), "not before the check");
    assert_eq!(tasks::steps(&b.db, &task).unwrap().len(), 1, "nothing ran");
    let r = b.reconcile_step(&echo).unwrap();
    assert_eq!(r["checks"][0]["conclusion"], "no_side_effects");
    assert_eq!(r["checks"][0]["retry_allowed"], true);
    let out = b.retry_step(&echo).await.unwrap();
    assert_eq!(out["status"], "succeeded", "{out}");
    let all = tasks::steps(&b.db, &task).unwrap();
    assert_eq!(all.len(), 2, "the retry is a new, separately recorded step");
    assert_eq!(all[0].status, "resolved_retried");
    assert_eq!(all[0].recovery.as_ref().unwrap()["decision"]["decision"], "retried");
    assert_eq!(all[1].status, "succeeded");
    assert_eq!(b.task_detail(&task).unwrap().task.status, TaskStatus::Interrupted);
}

#[tokio::test]
async fn a_database_from_before_restart_recovery_upgrades_without_losing_steps() {
    let rig = Rig::new();
    {
        // A v11 database (ATLAS 1.0.0 / 1.1.0), with a task and a finished step.
        let conn = rusqlite::Connection::open(&rig.db).unwrap();
        atlas_core::storage::migrations::apply_list(&conn, &atlas_core::storage::MIGRATIONS[..11]).unwrap();
        let v: i64 = conn.query_row("PRAGMA user_version", [], |r| r.get(0)).unwrap();
        assert_eq!(v, 11);
        conn.execute("INSERT INTO tasks (id, request, status, created_at, updated_at) VALUES ('t1', 'old work', 'completed', '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z')", []).unwrap();
        conn.execute(
            "INSERT INTO task_steps (id, task_id, seq, tool_id, call_id, input, permission, status, action_hash, started_at)
             VALUES ('s1', 't1', 1, 'files.create', 'c', '{}', 'local_write', 'succeeded', 'h', '2026-01-01T00:00:00Z')",
            [],
        )
        .unwrap();
    }
    let a = rig.start();
    assert_eq!(a.db.schema_version().unwrap(), atlas_core::storage::CURRENT_SCHEMA_VERSION);
    assert_eq!(atlas_core::storage::CURRENT_SCHEMA_VERSION, 12);
    let steps = tasks::steps(&a.db, "t1").unwrap();
    assert_eq!(steps.len(), 1);
    assert_eq!(steps[0].status, "succeeded");
    assert!(steps[0].recovery.is_none());
    assert_eq!(a.task_detail("t1").unwrap().task.status, TaskStatus::Completed, "finished work is untouched by recovery");
}

#[tokio::test]
async fn a_missing_workspace_folder_gives_unknown_not_did_not_happen() {
    let rig = Rig::new();
    let a = rig.start();
    let task = running_task(&a, "note");
    let write = running_step(&a, &task, "files.create", json!({"path": "n.md", "content": "x"}), PermissionClass::LocalWrite);
    drop(a);
    // The workspace drive is unplugged: absence of the file proves nothing.
    std::fs::rename(&rig.ws, rig.ws.with_extension("away")).unwrap();
    let b = rig.start_without_workspace();
    let r = b.reconcile_step(&write).unwrap();
    assert_eq!(r["checks"][0]["conclusion"], "unknown", "{r}");
}
