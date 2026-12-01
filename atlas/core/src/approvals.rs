//! Approval records and the broker that waits for the user's decision.
//!
//! Invariants enforced here (and tested):
//! * an approval is bound to one task step, one tool id and one action hash;
//! * it can be decided once (pending → approved | rejected) and consumed once
//!   (approved → consumed) — so the same approval can never run an action twice;
//! * consumption fails if the tool or the arguments differ from what was approved.

use crate::error::{AtlasError, Result};
use crate::storage::{new_id, now, Db};
use crate::tools::ActionPreview;
use serde::{Deserialize, Serialize};
use std::collections::HashMap;
use std::sync::Mutex;
use std::time::Duration;
use tokio::sync::oneshot;
use tokio_util::sync::CancellationToken;

#[derive(Debug, Clone, Serialize)]
pub struct Approval {
    pub id: String,
    pub task_id: String,
    pub step_id: String,
    pub tool_id: String,
    pub action_hash: String,
    pub preview: ActionPreview,
    /// What approving or rejecting means, derived by the core from the tool's declared permission
    /// class (never from the model's words). Empty for approvals created before 1.0.
    pub facts: ApprovalFacts,
    pub status: String,
    pub created_at: String,
    pub decided_at: Option<String>,
}

#[derive(Debug, Clone, Default, Serialize, Deserialize, PartialEq)]
pub struct ApprovalFacts {
    /// "read_only", "local_write" or "consequential" ("" before 1.0).
    pub class: String,
    /// "read_only" (nothing changes), "reversible" (inside Atlas or the approved workspace, can be
    /// undone or deleted) or "may_not_be_reversible".
    pub reversibility: String,
    /// The action reaches the internet.
    pub network: bool,
    pub if_approved: String,
    pub if_rejected: String,
}

/// The facts for a tool, from its permission class and network flag.
pub fn facts_for(class: crate::tools::PermissionClass, network: bool, timeout_secs: u32) -> ApprovalFacts {
    use crate::tools::PermissionClass as C;
    let (class_s, rev, effect) = match class {
        C::ReadOnly => ("read_only", "read_only", "It only reads: nothing on this computer is changed."),
        C::LocalWrite => ("local_write", "reversible", "It creates or changes something inside Atlas or your approved workspace, which you can undo or delete afterwards."),
        C::Consequential | C::Destructive => ("consequential", "may_not_be_reversible", "It can change existing files, run a program or act outside this computer, and may not be undoable."),
    };
    let net = if network { " It sends a request over the internet." } else { "" };
    let mins = (timeout_secs as f64 / 60.0).ceil() as u32;
    ApprovalFacts {
        class: class_s.into(),
        reversibility: rev.into(),
        network,
        if_approved: format!("Atlas performs exactly this action, once. {effect}{net} If the action changes before it runs, this approval no longer applies."),
        if_rejected: format!(
            "Nothing is done. Atlas is told you declined and continues without it. Unanswered requests expire after {} and are not performed.",
            if mins <= 1 { "a minute".to_string() } else { format!("{mins} minutes") }
        ),
    }
}

pub fn create(db: &Db, task_id: &str, step_id: &str, tool_id: &str, hash: &str, preview: &ActionPreview) -> Result<String> {
    create_with_facts(db, task_id, step_id, tool_id, hash, preview, &ApprovalFacts::default())
}

/// Store an approval request. The facts travel inside the stored preview document (key `facts`),
/// so no schema change was needed and older rows simply have none.
pub fn create_with_facts(db: &Db, task_id: &str, step_id: &str, tool_id: &str, hash: &str, preview: &ActionPreview, facts: &ApprovalFacts) -> Result<String> {
    let id = new_id();
    let mut doc = serde_json::to_value(preview)?;
    if let Some(o) = doc.as_object_mut() {
        o.insert("facts".into(), serde_json::to_value(facts)?);
    }
    db.conn()?.execute(
        "INSERT INTO approvals(id, task_id, step_id, tool_id, action_hash, preview, status, created_at)
         VALUES (?1,?2,?3,?4,?5,?6,'pending',?7)",
        rusqlite::params![id, task_id, step_id, tool_id, hash, doc.to_string(), now()],
    )?;
    Ok(id)
}

/// Record the user's decision. Only a pending approval can be decided.
pub fn decide(db: &Db, id: &str, approve: bool) -> Result<()> {
    let status = if approve { "approved" } else { "rejected" };
    let n = db.conn()?.execute(
        "UPDATE approvals SET status = ?1, decided_at = ?2 WHERE id = ?3 AND status = 'pending'",
        rusqlite::params![status, now(), id],
    )?;
    if n == 0 {
        return Err(AtlasError::Conflict("this approval is no longer pending".into()));
    }
    Ok(())
}

/// Atomically verify and consume an approval for exactly this tool and arguments.
pub fn consume(db: &Db, id: &str, tool_id: &str, hash: &str) -> Result<()> {
    db.tx(|tx| {
        let row: Option<(String, String, String)> = tx
            .query_row("SELECT status, tool_id, action_hash FROM approvals WHERE id = ?1", [id], |r| {
                Ok((r.get(0)?, r.get(1)?, r.get(2)?))
            })
            .map(Some)
            .or_else(|e| if matches!(e, rusqlite::Error::QueryReturnedNoRows) { Ok(None) } else { Err(e) })?;
        let (status, t, h) = row.ok_or_else(|| AtlasError::PermissionDenied("no such approval".into()))?;
        if t != tool_id || h != hash {
            return Err(AtlasError::PermissionDenied(
                "the action changed after it was approved; a new approval is required".into(),
            ));
        }
        match status.as_str() {
            "approved" => {}
            "consumed" => return Err(AtlasError::PermissionDenied("this approval was already used".into())),
            other => return Err(AtlasError::PermissionDenied(format!("approval is {other}, not approved"))),
        }
        tx.execute("UPDATE approvals SET status = 'consumed', consumed_at = ?1 WHERE id = ?2", rusqlite::params![now(), id])?;
        Ok(())
    })
}

pub fn expire(db: &Db, id: &str) -> Result<()> {
    db.conn()?.execute(
        "UPDATE approvals SET status = 'expired', decided_at = ?1 WHERE id = ?2 AND status = 'pending'",
        rusqlite::params![now(), id],
    )?;
    Ok(())
}

/// Expire every pending approval (startup recovery and emergency stop).
pub fn expire_all_pending(db: &Db) -> Result<usize> {
    Ok(db.conn()?.execute(
        "UPDATE approvals SET status = 'expired', decided_at = ?1 WHERE status = 'pending'",
        [now()],
    )?)
}

fn row_to_approval(r: &rusqlite::Row<'_>) -> rusqlite::Result<Approval> {
    let preview: String = r.get(5)?;
    Ok(Approval {
        id: r.get(0)?,
        task_id: r.get(1)?,
        step_id: r.get(2)?,
        tool_id: r.get(3)?,
        action_hash: r.get(4)?,
        facts: serde_json::from_str::<serde_json::Value>(&preview)
            .ok()
            .and_then(|v| v.get("facts").cloned())
            .and_then(|f| serde_json::from_value(f).ok())
            .unwrap_or_default(),
        preview: serde_json::from_str(&preview).unwrap_or(ActionPreview {
            action: "unknown".into(),
            target: String::new(),
            details: String::new(),
            consequences: String::new(),
        }),
        status: r.get(6)?,
        created_at: r.get(7)?,
        decided_at: r.get(8)?,
    })
}

const COLS: &str = "id, task_id, step_id, tool_id, action_hash, preview, status, created_at, decided_at";

pub fn list_pending(db: &Db) -> Result<Vec<Approval>> {
    let conn = db.conn()?;
    let mut stmt = conn.prepare(&format!("SELECT {COLS} FROM approvals WHERE status = 'pending' ORDER BY created_at"))?;
    let rows = stmt.query_map([], row_to_approval)?;
    Ok(rows.collect::<std::result::Result<_, _>>()?)
}

pub fn for_task(db: &Db, task_id: &str) -> Result<Vec<Approval>> {
    let conn = db.conn()?;
    let mut stmt = conn.prepare(&format!("SELECT {COLS} FROM approvals WHERE task_id = ?1 ORDER BY created_at"))?;
    let rows = stmt.query_map([task_id], row_to_approval)?;
    Ok(rows.collect::<std::result::Result<_, _>>()?)
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Outcome {
    Approved,
    Rejected,
    Expired,
    Cancelled,
}

/// In-process rendezvous between a waiting task and the UI's decision.
#[derive(Default)]
pub struct Broker {
    waiters: Mutex<HashMap<String, oneshot::Sender<bool>>>,
}

impl Broker {
    /// Record the decision durably, then wake the waiting task.
    pub fn resolve(&self, db: &Db, id: &str, approve: bool) -> Result<()> {
        decide(db, id, approve)?;
        if let Some(tx) = self.waiters.lock().map_err(|_| AtlasError::Internal("broker lock".into()))?.remove(id) {
            let _ = tx.send(approve);
        }
        Ok(())
    }

    pub async fn wait(&self, db: &Db, id: &str, timeout: Duration, cancel: &CancellationToken) -> Outcome {
        let (tx, rx) = oneshot::channel();
        if let Ok(mut w) = self.waiters.lock() {
            w.insert(id.to_string(), tx);
        }
        let outcome = tokio::select! {
            _ = cancel.cancelled() => Outcome::Cancelled,
            r = tokio::time::timeout(timeout, rx) => match r {
                Ok(Ok(true)) => Outcome::Approved,
                Ok(Ok(false)) => Outcome::Rejected,
                _ => Outcome::Expired,
            },
        };
        if let Ok(mut w) = self.waiters.lock() {
            w.remove(id);
        }
        if matches!(outcome, Outcome::Expired | Outcome::Cancelled) {
            let _ = expire(db, id);
        }
        outcome
    }

    pub fn pending_count(&self) -> usize {
        self.waiters.lock().map(|w| w.len()).unwrap_or(0)
    }
}

#[cfg(test)]
mod facts_tests {
    use super::*;
    use crate::tools::PermissionClass as C;

    #[test]
    fn facts_follow_the_permission_class_and_are_stored_with_the_request() {
        let r = facts_for(C::ReadOnly, true, 120);
        assert_eq!((r.class.as_str(), r.reversibility.as_str(), r.network), ("read_only", "read_only", true));
        assert!(r.if_approved.contains("over the internet") && r.if_rejected.contains("2 minutes"));
        let w = facts_for(C::LocalWrite, false, 60);
        assert_eq!(w.reversibility, "reversible");
        assert!(!w.if_approved.contains("internet") && w.if_rejected.contains("a minute"));
        let c = facts_for(C::Consequential, false, 300);
        assert_eq!(c.reversibility, "may_not_be_reversible");
        assert!(c.if_approved.contains("exactly this action, once") && c.if_approved.contains("no longer applies"));

        let db = Db::open_in_memory().unwrap();
        let task = crate::tasks::create(&db, None, "x").unwrap();
        let p = ActionPreview { action: "Send".into(), target: "x".into(), details: String::new(), consequences: String::new() };
        let id = create_with_facts(&db, &task, "s", "test.send", "h", &p, &c).unwrap();
        let got = list_pending(&db).unwrap().into_iter().find(|a| a.id == id).unwrap();
        assert_eq!(got.facts, c);
        assert_eq!(got.preview, p, "the preview itself is unchanged");
        // Approvals stored before 1.0 (no facts) still read, with empty facts.
        let old = create(&db, &task, "s2", "test.send", "h2", &p).unwrap();
        assert_eq!(list_pending(&db).unwrap().into_iter().find(|a| a.id == old).unwrap().facts, ApprovalFacts::default());
    }
}
