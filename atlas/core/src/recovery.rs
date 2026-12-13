//! Restart recovery: what Atlas does about an action whose outcome is uncertain.
//!
//! When Atlas stops while a step is running (a crash, a power cut, a forced close), nobody knows
//! whether the action took effect. `tasks::recover_after_restart` marks such a step `uncertain` and
//! never runs it again. This module performs the *read-only* check that comes before any decision:
//! it looks at what can be observed (for example, whether the file the step was to create exists
//! with exactly that content) and returns evidence. It never executes, writes, sends or retries
//! anything; the owner records the decision afterwards (`tasks::decide_uncertain`).

use crate::storage::now;
use crate::tasks::Step;
use crate::tools::{PermissionClass, Tool, ToolContext};
use serde_json::{json, Value};

/// Whether a step may be run again by hand after its check: only read-only steps that send nothing
/// off this computer. Anything that writes, sends or publishes is never replayed.
pub fn retry_allowed(tool: &dyn Tool) -> bool {
    let d = tool.descriptor();
    d.permission == PermissionClass::ReadOnly && !d.network
}

/// Look at what an uncertain step left behind, without changing anything. `tool` is None when the
/// tool is no longer registered (a removed integration): the outcome stays unknown.
pub fn check(step: &Step, action_hash: &str, tool: Option<&dyn Tool>, ctx: &ToolContext) -> Value {
    let base = |conclusion: &str, summary: String, method: String, observed: Value, retry: bool| {
        json!({
            "conclusion": conclusion,
            "summary": summary,
            "method": method,
            "observed": observed,
            "tool_id": step.tool_id,
            "permission": step.permission,
            "network": tool.map(|t| t.descriptor().network),
            "retry_allowed": retry,
            "checked_at": now(),
        })
    };
    let Some(tool) = tool else {
        return base(
            "unknown",
            "This tool is no longer available, so Atlas cannot look at what it did. Check by hand.".into(),
            "None: the tool is not registered.".into(),
            Value::Null,
            false,
        );
    };
    let d = tool.descriptor();
    if d.permission == PermissionClass::ReadOnly {
        return if d.network {
            base(
                "no_side_effects",
                format!("{} only reads, so it changed nothing on this computer. It sends a request off this computer, so Atlas does not run it again; ask Atlas again if you still need the answer.", d.name),
                "Classified by the tool's declared permission (read-only, network).".into(),
                Value::Null,
                false,
            )
        } else {
            base(
                "no_side_effects",
                format!("{} only reads and stays on this computer, so it changed nothing. You may run it again.", d.name),
                "Classified by the tool's declared permission (read-only, offline).".into(),
                Value::Null,
                true,
            )
        };
    }
    match tool.reconcile(&step.input, action_hash, ctx) {
        Some(r) => {
            let summary = match r.conclusion {
                "applied" => format!("{} did take effect: what it was to create exists with exactly the intended content. Do not run it again.", d.name),
                "not_applied" => format!("No trace of {} was found in the workspace folder configured now, so it most likely did not take effect. If you changed the workspace folder since, look there too. It will not be run again automatically; ask Atlas again if you still want it.", d.name),
                "different" => format!("Something exists where {} was to write, but its content is not what this action would have written. Look at it before deciding.", d.name),
                _ => format!("Atlas could not tell whether {} took effect. Check by hand.", d.name),
            };
            base(r.conclusion, summary, r.method, r.observed, false)
        }
        None => base(
            "unknown",
            format!(
                "Atlas has no way to check what {} did ({}). It may or may not have happened. Check by hand; it will not be run again.",
                d.name,
                if d.network { "it acts outside this computer" } else { "there is nothing it can safely look at" }
            ),
            "None available for this tool.".into(),
            Value::Null,
            false,
        ),
    }
}
