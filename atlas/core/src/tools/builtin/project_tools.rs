//! Project workspace tools: read a project's records and save new ones. Saving is a LocalWrite in
//! the "project" category, governed by Settings → Projects ("Atlas may record"), and every record
//! carries `source = atlas` and appears in the project's activity, where the owner can edit,
//! close or delete it.

use super::descriptor;
use crate::projects::{self, ItemKind};
use crate::tools::{ActionPreview, Availability, PermissionClass, Tool, ToolContext, ToolDescriptor, ToolError};
use async_trait::async_trait;
use serde_json::{json, Value};

fn needs_project(ctx: &ToolContext) -> Availability {
    if ctx.project_id.is_some() { Availability::Available } else { Availability::Unavailable { reason: "this conversation is not in a project".into() } }
}

pub struct Overview(ToolDescriptor);
impl Overview {
    pub fn new() -> Self {
        Self(descriptor(
            "project.overview",
            "Project overview",
            "Read the active project's saved records: brief, goals, requirements, milestones (with due dates), decisions, \
             notes, blockers, linked tasks, progress and the rule-based suggested next step. Use it to resume a project or \
             before planning, instead of guessing what was decided earlier.",
            "project",
            PermissionClass::ReadOnly,
            false,
            json!({"type":"object","properties":{},"additionalProperties":false}),
            json!({"type":"object"}),
            5,
            "The active project's records and linked tasks.",
        ))
    }
}
impl Default for Overview {
    fn default() -> Self {
        Self::new()
    }
}

#[async_trait]
impl Tool for Overview {
    fn descriptor(&self) -> &ToolDescriptor {
        &self.0
    }
    fn availability(&self, ctx: &ToolContext) -> Availability {
        needs_project(ctx)
    }
    async fn execute(&self, _input: Value, ctx: &ToolContext) -> Result<Value, ToolError> {
        let id = ctx.project_id.as_deref().ok_or_else(|| ToolError::new("validation", "this conversation is not in a project"))?;
        let ov = projects::overview(&ctx.db, id, chrono::Local::now().date_naive()).map_err(|e| ToolError::new("project", e.to_string()))?;
        let brief = |i: &projects::ProjectItem| json!({"id": i.id, "title": i.title, "details": i.body, "status": i.status, "due": i.due_date, "overdue": i.overdue, "source": i.source});
        Ok(json!({
            "name": ov.project.name,
            "brief": ov.project.brief,
            "description": ov.project.description,
            "progress": ov.progress,
            "goals": ov.goals.iter().map(brief).collect::<Vec<_>>(),
            "requirements": ov.requirements.iter().map(brief).collect::<Vec<_>>(),
            "milestones": ov.milestones.iter().map(brief).collect::<Vec<_>>(),
            "decisions": ov.decisions.iter().map(brief).collect::<Vec<_>>(),
            "blockers": ov.blockers.iter().map(brief).collect::<Vec<_>>(),
            "notes": ov.notes.iter().take(20).map(brief).collect::<Vec<_>>(),
            "tasks": ov.tasks,
            "suggested_next_step": ov.next_action,
        }))
    }
}

pub struct Record(ToolDescriptor);
impl Record {
    pub fn new() -> Self {
        Self(descriptor(
            "project.record",
            "Save a project record",
            "Save a decision, note, milestone, goal, requirement, blocker or reference to the active project, or close one \
             (set `close` to the record id and `status` to done or dropped). Record only what the user decided or stated, \
             or a concrete result you verified; never record a guess as a decision. A superseded decision is closed as \
             dropped and the new one recorded. Never include credentials.",
            "project",
            PermissionClass::LocalWrite,
            false,
            json!({"type":"object","properties":{
                "kind":{"type":"string","enum":["goal","requirement","milestone","decision","note","blocker","reference"]},
                "title":{"type":"string","minLength":1,"maxLength":200},
                "details":{"type":"string","maxLength":4000},
                "due":{"type":"string","pattern":"^\\d{4}-\\d{2}-\\d{2}$"},
                "close":{"type":"string","maxLength":64},
                "status":{"type":"string","enum":["done","dropped"]}
            },"additionalProperties":false}),
            json!({"type":"object","properties":{"id":{"type":"string"},"saved":{"type":"boolean"}},"required":["id","saved"]}),
            5,
            "Adds or closes a record in the active project.",
        ))
    }
}
impl Default for Record {
    fn default() -> Self {
        Self::new()
    }
}

#[async_trait]
impl Tool for Record {
    fn descriptor(&self) -> &ToolDescriptor {
        &self.0
    }
    fn availability(&self, ctx: &ToolContext) -> Availability {
        needs_project(ctx)
    }
    fn preview(&self, input: &Value) -> ActionPreview {
        if let Some(id) = input["close"].as_str() {
            return ActionPreview {
                action: format!("Mark a project record {}", input["status"].as_str().unwrap_or("done")),
                target: "Project records".into(),
                details: format!("record {id}"),
                consequences: "Reversible: you can reopen it from the project page.".into(),
            };
        }
        ActionPreview {
            action: format!("Save a {} to the project", input["kind"].as_str().unwrap_or("note")),
            target: "Project records".into(),
            details: format!(
                "{}{}{}",
                input["title"].as_str().unwrap_or_default(),
                input["due"].as_str().map(|d| format!(" (due {d})")).unwrap_or_default(),
                input["details"].as_str().filter(|d| !d.is_empty()).map(|d| format!(": {d}")).unwrap_or_default()
            ),
            consequences: "Reversible: it appears in the project marked as saved by Atlas, where you can edit or delete it.".into(),
        }
    }
    async fn execute(&self, input: Value, ctx: &ToolContext) -> Result<Value, ToolError> {
        let pid = ctx.project_id.as_deref().ok_or_else(|| ToolError::new("validation", "this conversation is not in a project"))?;
        if let Some(id) = input["close"].as_str() {
            let it = projects::get_item(&ctx.db, id).map_err(|_| ToolError::new("not_found", "no such project record"))?;
            if it.project_id != pid {
                return Err(ToolError::new("permission_denied", "that record belongs to another project"));
            }
            let status = input["status"].as_str().unwrap_or("done").to_string();
            projects::update_item(&ctx.db, id, projects::ItemPatch { status: Some(status), ..Default::default() }, "atlas")
                .map_err(|e| ToolError::new("project", e.to_string()))?;
            return Ok(json!({"id": id, "saved": true}));
        }
        let kind = input["kind"].as_str().and_then(ItemKind::parse).ok_or_else(|| ToolError::new("validation", "kind is required to save a record"))?;
        let title = input["title"].as_str().ok_or_else(|| ToolError::new("validation", "title is required"))?;
        let it = projects::add_item(&ctx.db, pid, kind, title, input["details"].as_str().unwrap_or_default(), input["due"].as_str(), "atlas")
            .map_err(|e| match e {
                crate::error::AtlasError::Conflict(m) => ToolError::new("duplicate", m),
                crate::error::AtlasError::PermissionDenied(m) => ToolError::new("permission_denied", m),
                other => ToolError::new("project", other.to_string()),
            })?;
        Ok(json!({"id": it.id, "saved": true}))
    }
}
