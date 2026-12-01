//! Projects are persistent workspaces: they scope conversations, memories, instructions, tasks,
//! Vault documents and ORBIT sessions, and (from schema 11) carry their own records: a brief,
//! goals, requirements, milestones, decisions, notes, blockers and references, each with a
//! history. `overview` assembles what a person (or Atlas) needs to resume a project; it reads
//! the existing records by reference and never copies them into another store.

use crate::error::{AtlasError, Result};
use crate::storage::{new_id, now, Db};
use chrono::NaiveDate;
use rusqlite::OptionalExtension;
use serde::{Deserialize, Serialize};

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
pub struct Project {
    pub id: String,
    pub name: String,
    pub description: String,
    pub instructions: String,
    /// What the project is and what "done" means, in the owner's words (schema 11).
    pub brief: String,
    pub archived: bool,
    pub created_at: String,
    pub updated_at: String,
    pub conversation_count: i64,
    pub memory_count: i64,
}

fn validate(name: &str, description: &str, instructions: &str) -> Result<()> {
    if name.trim().is_empty() || name.chars().count() > 80 {
        return Err(AtlasError::Validation("project name must be 1-80 characters".into()));
    }
    if description.chars().count() > 2000 || instructions.chars().count() > 8000 {
        return Err(AtlasError::Validation("description or instructions too long".into()));
    }
    Ok(())
}

pub fn create(db: &Db, name: &str, description: &str, instructions: &str) -> Result<Project> {
    validate(name, description, instructions)?;
    let id = new_id();
    let t = now();
    db.conn()?.execute(
        "INSERT INTO projects(id, name, description, instructions, created_at, updated_at) VALUES (?1,?2,?3,?4,?5,?5)",
        rusqlite::params![id, name.trim(), description, instructions, t],
    )?;
    get(db, &id)
}

pub fn update(db: &Db, id: &str, name: &str, description: &str, instructions: &str, archived: bool) -> Result<Project> {
    validate(name, description, instructions)?;
    let n = db.conn()?.execute(
        "UPDATE projects SET name = ?1, description = ?2, instructions = ?3, archived = ?4, updated_at = ?5 WHERE id = ?6",
        rusqlite::params![name.trim(), description, instructions, archived as i64, now(), id],
    )?;
    if n == 0 {
        return Err(AtlasError::NotFound("project".into()));
    }
    get(db, id)
}

pub const MAX_BRIEF_CHARS: usize = 4000;

/// Set the project brief (the owner's own description of the outcome).
pub fn set_brief(db: &Db, id: &str, brief: &str, actor: &str) -> Result<Project> {
    let brief = brief.trim();
    if brief.chars().count() > MAX_BRIEF_CHARS {
        return Err(AtlasError::Validation(format!("the brief is longer than {MAX_BRIEF_CHARS} characters")));
    }
    if crate::redact::contains_secret(brief) {
        return Err(AtlasError::PermissionDenied("this looks like it contains a password or API key; project records never hold credentials".into()));
    }
    let n = db.conn()?.execute("UPDATE projects SET brief = ?1, updated_at = ?2 WHERE id = ?3", rusqlite::params![brief, now(), id])?;
    if n == 0 {
        return Err(AtlasError::NotFound("project".into()));
    }
    event(db, id, "", "brief", actor, &clip(brief, 120))?;
    get(db, id)
}

/// Deletes the project, its memories and its records. Conversations, tasks, Vault documents and
/// ORBIT sessions are kept but detached.
pub fn delete(db: &Db, id: &str) -> Result<()> {
    let n = db.conn()?.execute("DELETE FROM projects WHERE id = ?1", [id])?;
    if n == 0 {
        return Err(AtlasError::NotFound("project".into()));
    }
    Ok(())
}

const COLS: &str = "p.id, p.name, p.description, p.instructions, p.brief, p.archived, p.created_at, p.updated_at,
  (SELECT count(*) FROM conversations c WHERE c.project_id = p.id),
  (SELECT count(*) FROM memories m WHERE m.project_id = p.id)";

fn row(r: &rusqlite::Row<'_>) -> rusqlite::Result<Project> {
    Ok(Project {
        id: r.get(0)?,
        name: r.get(1)?,
        description: r.get(2)?,
        instructions: r.get(3)?,
        brief: r.get(4)?,
        archived: r.get::<_, i64>(5)? != 0,
        created_at: r.get(6)?,
        updated_at: r.get(7)?,
        conversation_count: r.get(8)?,
        memory_count: r.get(9)?,
    })
}

pub fn get(db: &Db, id: &str) -> Result<Project> {
    db.conn()?
        .query_row(&format!("SELECT {COLS} FROM projects p WHERE p.id = ?1"), [id], row)
        .optional()?
        .ok_or_else(|| AtlasError::NotFound("project".into()))
}

pub fn list(db: &Db, include_archived: bool) -> Result<Vec<Project>> {
    let conn = db.conn()?;
    let mut stmt = conn.prepare(&format!(
        "SELECT {COLS} FROM projects p WHERE (?1 = 1 OR p.archived = 0) ORDER BY p.archived, p.updated_at DESC"
    ))?;
    let rows = stmt.query_map([include_archived as i64], row)?;
    Ok(rows.collect::<std::result::Result<_, _>>()?)
}

// ------------------------------------------------------------------ project records

/// The kinds of record a project keeps. Tasks stay in the task list (`todos`, linked by
/// `project_id`) so there is one task system, not two.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum ItemKind {
    Goal,
    Requirement,
    Milestone,
    Decision,
    Note,
    Blocker,
    Reference,
}

impl ItemKind {
    pub const ALL: [ItemKind; 7] = [Self::Goal, Self::Requirement, Self::Milestone, Self::Decision, Self::Note, Self::Blocker, Self::Reference];
    pub fn as_str(self) -> &'static str {
        match self {
            Self::Goal => "goal",
            Self::Requirement => "requirement",
            Self::Milestone => "milestone",
            Self::Decision => "decision",
            Self::Note => "note",
            Self::Blocker => "blocker",
            Self::Reference => "reference",
        }
    }
    pub fn parse(s: &str) -> Option<Self> {
        Self::ALL.into_iter().find(|k| k.as_str() == s)
    }
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
pub struct ProjectItem {
    pub id: String,
    pub project_id: String,
    pub kind: ItemKind,
    pub title: String,
    pub body: String,
    /// "open", "done" (milestone reached, blocker resolved, goal met) or "dropped"
    /// (superseded decision, abandoned goal).
    pub status: String,
    pub due_date: Option<String>,
    /// "user" or "atlas": who created it. Atlas's records are visible and editable like any other.
    pub source: String,
    pub created_at: String,
    pub updated_at: String,
    pub closed_at: Option<String>,
    /// Computed: an open milestone whose due date has passed.
    #[serde(default)]
    pub overdue: bool,
}

#[derive(Debug, Clone, Serialize, PartialEq)]
pub struct ItemEvent {
    pub item_id: String,
    pub action: String,
    pub actor: String,
    pub detail: String,
    pub at: String,
}

pub const MAX_ITEM_TITLE: usize = 200;
pub const MAX_ITEM_BODY: usize = 4000;
pub const MAX_ITEMS_PER_PROJECT: i64 = 2000;

fn clip(s: &str, n: usize) -> String {
    let t: String = s.chars().take(n).collect();
    if s.chars().count() > n { format!("{t}…") } else { t }
}

fn norm(s: &str) -> String {
    s.split_whitespace().collect::<Vec<_>>().join(" ").to_lowercase()
}

fn validate_item(title: &str, body: &str, due: Option<&str>) -> Result<(String, String, Option<String>)> {
    let title = title.trim();
    if title.is_empty() || title.chars().count() > MAX_ITEM_TITLE {
        return Err(AtlasError::Validation(format!("a record title must be 1-{MAX_ITEM_TITLE} characters")));
    }
    let body = body.trim();
    if body.chars().count() > MAX_ITEM_BODY {
        return Err(AtlasError::Validation(format!("a record is longer than {MAX_ITEM_BODY} characters")));
    }
    if crate::redact::contains_secret(title) || crate::redact::contains_secret(body) {
        return Err(AtlasError::PermissionDenied("this looks like it contains a password or API key; project records never hold credentials".into()));
    }
    let due = match due.map(str::trim).filter(|d| !d.is_empty()) {
        Some(d) => Some(
            NaiveDate::parse_from_str(d, "%Y-%m-%d")
                .map_err(|_| AtlasError::Validation("a due date must be YYYY-MM-DD".into()))?
                .format("%Y-%m-%d")
                .to_string(),
        ),
        None => None,
    };
    Ok((title.to_string(), body.to_string(), due))
}

fn event(db: &Db, project_id: &str, item_id: &str, action: &str, actor: &str, detail: &str) -> Result<()> {
    db.conn()?.execute(
        "INSERT INTO project_item_events(project_id, item_id, action, actor, detail, at) VALUES (?1,?2,?3,?4,?5,?6)",
        rusqlite::params![project_id, item_id, action, actor, clip(detail, 300), now()],
    )?;
    Ok(())
}

const ITEM_COLS: &str = "id, project_id, kind, title, body, status, due_date, source, created_at, updated_at, closed_at";

fn item_row(r: &rusqlite::Row<'_>) -> rusqlite::Result<ProjectItem> {
    let kind: String = r.get(2)?;
    Ok(ProjectItem {
        id: r.get(0)?,
        project_id: r.get(1)?,
        kind: ItemKind::parse(&kind).unwrap_or(ItemKind::Note),
        title: r.get(3)?,
        body: r.get(4)?,
        status: r.get(5)?,
        due_date: r.get(6)?,
        source: r.get(7)?,
        created_at: r.get(8)?,
        updated_at: r.get(9)?,
        closed_at: r.get(10)?,
        overdue: false,
    })
}

fn with_overdue(mut it: ProjectItem, today: NaiveDate) -> ProjectItem {
    it.overdue = it.status == "open"
        && it.due_date.as_deref().and_then(|d| NaiveDate::parse_from_str(d, "%Y-%m-%d").ok()).is_some_and(|d| d < today);
    it
}

pub fn get_item(db: &Db, id: &str) -> Result<ProjectItem> {
    db.conn()?
        .query_row(&format!("SELECT {ITEM_COLS} FROM project_items WHERE id = ?1"), [id], item_row)
        .optional()?
        .ok_or_else(|| AtlasError::NotFound("project record".into()))
}

/// Add a record. The same open record (kind + title, ignoring case and spacing) is never added
/// twice: the existing one is reported instead, so Atlas cannot flood a project with repeats.
pub fn add_item(db: &Db, project_id: &str, kind: ItemKind, title: &str, body: &str, due: Option<&str>, source: &str) -> Result<ProjectItem> {
    get(db, project_id)?;
    let (title, body, due) = validate_item(title, body, due)?;
    let source = if source == "atlas" { "atlas" } else { "user" };
    let count: i64 = db.conn()?.query_row("SELECT count(*) FROM project_items WHERE project_id = ?1", [project_id], |r| r.get(0))?;
    if count >= MAX_ITEMS_PER_PROJECT {
        return Err(AtlasError::Validation(format!("a project holds at most {MAX_ITEMS_PER_PROJECT} records")));
    }
    let existing: Vec<ProjectItem> = items(db, project_id)?.into_iter().filter(|i| i.kind == kind && i.status == "open").collect();
    if let Some(dup) = existing.iter().find(|i| norm(&i.title) == norm(&title)) {
        return Err(AtlasError::Conflict(format!("this project already has the open {} \"{}\"", kind.as_str(), dup.title)));
    }
    let id = new_id();
    let t = now();
    db.conn()?.execute(
        &format!("INSERT INTO project_items({ITEM_COLS}) VALUES (?1,?2,?3,?4,?5,'open',?6,?7,?8,?8,NULL)"),
        rusqlite::params![id, project_id, kind.as_str(), title, body, due, source, t],
    )?;
    db.conn()?.execute("UPDATE projects SET updated_at = ?1 WHERE id = ?2", rusqlite::params![t, project_id])?;
    event(db, project_id, &id, "added", source, &format!("{}: {title}", kind.as_str()))?;
    get_item(db, &id)
}

#[derive(Debug, Clone, Default, Deserialize)]
pub struct ItemPatch {
    pub title: Option<String>,
    pub body: Option<String>,
    /// A new due date (YYYY-MM-DD).
    pub due_date: Option<String>,
    /// Remove the due date (wins over `due_date`).
    #[serde(default)]
    pub clear_due_date: bool,
    pub status: Option<String>,
}

pub fn update_item(db: &Db, id: &str, p: ItemPatch, actor: &str) -> Result<ProjectItem> {
    let cur = get_item(db, id)?;
    let title = p.title.clone().unwrap_or_else(|| cur.title.clone());
    let body = p.body.clone().unwrap_or_else(|| cur.body.clone());
    let due_in = if p.clear_due_date { None } else { p.due_date.clone().or_else(|| cur.due_date.clone()) };
    let (title, body, due) = validate_item(&title, &body, due_in.as_deref())?;
    let status = match p.status.as_deref() {
        None => cur.status.clone(),
        Some(s @ ("open" | "done" | "dropped")) => s.to_string(),
        Some(_) => return Err(AtlasError::Validation("status must be open, done or dropped".into())),
    };
    let closed_at = if status == "open" { None } else if cur.status == status { cur.closed_at.clone() } else { Some(now()) };
    let t = now();
    db.conn()?.execute(
        "UPDATE project_items SET title = ?1, body = ?2, due_date = ?3, status = ?4, closed_at = ?5, updated_at = ?6 WHERE id = ?7",
        rusqlite::params![title, body, due, status, closed_at, t, id],
    )?;
    db.conn()?.execute("UPDATE projects SET updated_at = ?1 WHERE id = ?2", rusqlite::params![t, cur.project_id])?;
    let mut changes = vec![];
    if title != cur.title {
        changes.push(format!("title \"{}\" → \"{}\"", clip(&cur.title, 60), clip(&title, 60)));
    }
    if body != cur.body {
        changes.push("details changed".to_string());
    }
    if due != cur.due_date {
        changes.push(format!("due {} → {}", cur.due_date.as_deref().unwrap_or("none"), due.as_deref().unwrap_or("none")));
    }
    if status != cur.status {
        changes.push(format!("{} → {}", cur.status, status));
    }
    if !changes.is_empty() {
        event(db, &cur.project_id, id, if status != cur.status { "status" } else { "edited" }, actor, &changes.join("; "))?;
    }
    get_item(db, id)
}

pub fn delete_item(db: &Db, id: &str, actor: &str) -> Result<()> {
    let cur = get_item(db, id)?;
    db.conn()?.execute("DELETE FROM project_items WHERE id = ?1", [id])?;
    event(db, &cur.project_id, id, "deleted", actor, &format!("{}: {}", cur.kind.as_str(), cur.title))
}

pub fn items(db: &Db, project_id: &str) -> Result<Vec<ProjectItem>> {
    let conn = db.conn()?;
    let mut st = conn.prepare(&format!(
        "SELECT {ITEM_COLS} FROM project_items WHERE project_id = ?1
         ORDER BY CASE status WHEN 'open' THEN 0 WHEN 'done' THEN 1 ELSE 2 END, due_date IS NULL, due_date, created_at"
    ))?;
    let rows = st.query_map([project_id], item_row)?;
    Ok(rows.collect::<std::result::Result<_, _>>()?)
}

pub fn item_events(db: &Db, project_id: &str, limit: u32) -> Result<Vec<ItemEvent>> {
    let conn = db.conn()?;
    let mut st = conn.prepare("SELECT item_id, action, actor, detail, at FROM project_item_events WHERE project_id = ?1 ORDER BY id DESC LIMIT ?2")?;
    let rows = st.query_map(rusqlite::params![project_id, limit.min(500)], |r| {
        Ok(ItemEvent { item_id: r.get(0)?, action: r.get(1)?, actor: r.get(2)?, detail: r.get(3)?, at: r.get(4)? })
    })?;
    Ok(rows.collect::<std::result::Result<_, _>>()?)
}

// ------------------------------------------------------------------ overview / continuity

#[derive(Debug, Clone, Serialize, PartialEq)]
pub struct TaskBrief {
    pub id: String,
    pub title: String,
    pub status: String,
    pub priority: String,
    pub due_date: Option<String>,
    pub overdue: bool,
}

#[derive(Debug, Clone, Serialize, PartialEq)]
pub struct LinkedSession {
    pub id: String,
    pub title: String,
    pub updated_at: String,
    pub workflow_state: Option<String>,
}

#[derive(Debug, Clone, Serialize, PartialEq)]
pub struct Progress {
    pub milestones_done: u32,
    pub milestones_total: u32,
    pub tasks_done: u32,
    pub tasks_total: u32,
}

/// What Atlas suggests doing next, with the rule that produced it. Computed from the records,
/// never generated by a model, and always labelled as a suggestion.
#[derive(Debug, Clone, Serialize, PartialEq)]
pub struct NextAction {
    pub text: String,
    pub reason: String,
    /// "blocker", "task", "milestone", "goal", "brief" or "none".
    pub kind: String,
    pub ref_id: Option<String>,
}

#[derive(Debug, Clone, Serialize, PartialEq)]
pub struct Overview {
    pub project: Project,
    pub goals: Vec<ProjectItem>,
    pub requirements: Vec<ProjectItem>,
    pub milestones: Vec<ProjectItem>,
    pub decisions: Vec<ProjectItem>,
    pub notes: Vec<ProjectItem>,
    pub blockers: Vec<ProjectItem>,
    pub references: Vec<ProjectItem>,
    /// Open tasks first (overdue, then by due date and priority), then up to 10 recently done.
    pub tasks: Vec<TaskBrief>,
    pub orbit_sessions: Vec<LinkedSession>,
    pub vault_documents: i64,
    pub progress: Progress,
    pub next_action: NextAction,
    pub activity: Vec<ItemEvent>,
}

fn priority_rank(p: &str) -> u8 {
    match p {
        "urgent" => 0,
        "high" => 1,
        "normal" => 2,
        _ => 3,
    }
}

fn project_tasks(db: &Db, project_id: &str, today: NaiveDate) -> Result<(Vec<TaskBrief>, u32, u32)> {
    let conn = db.conn()?;
    let mut st = conn.prepare(
        "SELECT id, title, status, priority, due_date, completed_at FROM todos
         WHERE project_id = ?1 AND parent_id IS NULL AND status != 'cancelled'",
    )?;
    let rows: Vec<(String, String, String, String, Option<String>, Option<String>)> =
        st.query_map([project_id], |r| Ok((r.get(0)?, r.get(1)?, r.get(2)?, r.get(3)?, r.get(4)?, r.get(5)?)))?.collect::<std::result::Result<_, _>>()?;
    let total = rows.len() as u32;
    let done = rows.iter().filter(|r| r.2 == "done").count() as u32;
    let mk = |r: &(String, String, String, String, Option<String>, Option<String>)| TaskBrief {
        id: r.0.clone(),
        title: r.1.clone(),
        status: r.2.clone(),
        priority: r.3.clone(),
        due_date: r.4.clone(),
        overdue: r.2 != "done" && r.4.as_deref().and_then(|d| NaiveDate::parse_from_str(d, "%Y-%m-%d").ok()).is_some_and(|d| d < today),
    };
    let mut open: Vec<TaskBrief> = rows.iter().filter(|r| r.2 != "done").map(mk).collect();
    open.sort_by(|a, b| {
        b.overdue
            .cmp(&a.overdue)
            .then_with(|| a.due_date.is_none().cmp(&b.due_date.is_none()))
            .then_with(|| a.due_date.cmp(&b.due_date))
            .then_with(|| priority_rank(&a.priority).cmp(&priority_rank(&b.priority)))
    });
    let mut done_rows: Vec<&(String, String, String, String, Option<String>, Option<String>)> = rows.iter().filter(|r| r.2 == "done").collect();
    done_rows.sort_by(|a, b| b.5.cmp(&a.5));
    open.extend(done_rows.into_iter().take(10).map(mk));
    Ok((open, done, total))
}

fn linked_sessions(db: &Db, project_id: &str) -> Result<Vec<LinkedSession>> {
    let conn = db.conn()?;
    let mut st = conn.prepare("SELECT data FROM orbit_sessions WHERE project_id = ?1 AND archived = 0 ORDER BY updated_at DESC LIMIT 20")?;
    let rows = st.query_map([project_id], |r| r.get::<_, String>(0))?;
    let mut out = vec![];
    for data in rows.flatten() {
        if let Ok(s) = serde_json::from_str::<crate::orbit::Session>(&data) {
            out.push(LinkedSession { id: s.id, title: s.title, updated_at: s.updated_at, workflow_state: s.workflow.map(|w| w.state) });
        }
    }
    Ok(out)
}

/// The rule-based next step, in priority order: an open blocker; an overdue task; the next open
/// milestone with a date (if it is overdue or within 14 days); the most urgent open task; the
/// next open milestone; a missing goal or brief.
pub fn next_action(project: &Project, its: &[ProjectItem], tasks: &[TaskBrief], today: NaiveDate) -> NextAction {
    let open = |k: ItemKind| its.iter().filter(move |i| i.kind == k && i.status == "open");
    if let Some(b) = open(ItemKind::Blocker).next() {
        return NextAction { text: format!("Resolve the blocker: {}", b.title), reason: "Open blockers stop progress, so they come first.".into(), kind: "blocker".into(), ref_id: Some(b.id.clone()) };
    }
    if let Some(t) = tasks.iter().find(|t| t.overdue) {
        return NextAction {
            text: format!("Overdue task: {}", t.title),
            reason: format!("It was due {}.", t.due_date.as_deref().unwrap_or("earlier")),
            kind: "task".into(),
            ref_id: Some(t.id.clone()),
        };
    }
    let mut dated: Vec<&ProjectItem> = open(ItemKind::Milestone).filter(|m| m.due_date.is_some()).collect();
    dated.sort_by(|a, b| a.due_date.cmp(&b.due_date));
    if let Some(m) = dated.first() {
        let due = m.due_date.as_deref().and_then(|d| NaiveDate::parse_from_str(d, "%Y-%m-%d").ok());
        if let Some(d) = due
            && (d - today).num_days() <= 14
        {
            let when = if d < today { format!("was due {}", d.format("%Y-%m-%d")) } else { format!("is due {}", d.format("%Y-%m-%d")) };
            return NextAction { text: format!("Work towards the milestone: {}", m.title), reason: format!("It {when}."), kind: "milestone".into(), ref_id: Some(m.id.clone()) };
        }
    }
    if let Some(t) = tasks.iter().find(|t| t.status != "done") {
        let why = match (&t.due_date, t.priority.as_str()) {
            (Some(d), _) => format!("It is the open task with the nearest due date ({d})."),
            (None, "urgent" | "high") => format!("It is marked {}.", t.priority),
            _ => "It is the next open task.".to_string(),
        };
        return NextAction { text: format!("Next task: {}", t.title), reason: why, kind: "task".into(), ref_id: Some(t.id.clone()) };
    }
    if let Some(m) = open(ItemKind::Milestone).next() {
        return NextAction { text: format!("Plan the work for the milestone: {}", m.title), reason: "No open tasks lead to it yet.".into(), kind: "milestone".into(), ref_id: Some(m.id.clone()) };
    }
    if project.brief.trim().is_empty() && project.description.trim().is_empty() {
        return NextAction { text: "Write a short brief: what this project is and what done looks like".into(), reason: "The project has no brief yet.".into(), kind: "brief".into(), ref_id: None };
    }
    if open(ItemKind::Goal).next().is_none() {
        return NextAction { text: "Add a goal or the first milestone".into(), reason: "Nothing in the project says what to work towards yet.".into(), kind: "goal".into(), ref_id: None };
    }
    NextAction { text: "Add the next task or milestone".into(), reason: "Every recorded task and milestone is finished.".into(), kind: "none".into(), ref_id: None }
}

pub fn overview(db: &Db, id: &str, today: NaiveDate) -> Result<Overview> {
    let project = get(db, id)?;
    let its: Vec<ProjectItem> = items(db, id)?.into_iter().map(|i| with_overdue(i, today)).collect();
    let (tasks, tasks_done, tasks_total) = project_tasks(db, id, today)?;
    let pick = |k: ItemKind| its.iter().filter(|i| i.kind == k).cloned().collect::<Vec<_>>();
    let milestones = pick(ItemKind::Milestone);
    let progress = Progress {
        milestones_done: milestones.iter().filter(|m| m.status == "done").count() as u32,
        milestones_total: milestones.iter().filter(|m| m.status != "dropped").count() as u32,
        tasks_done,
        tasks_total,
    };
    let vault_documents: i64 = db
        .conn()?
        .query_row("SELECT count(*) FROM vault_documents WHERE project_id = ?1", [id], |r| r.get(0))
        .unwrap_or(0);
    let next = next_action(&project, &its, &tasks, today);
    Ok(Overview {
        goals: pick(ItemKind::Goal),
        requirements: pick(ItemKind::Requirement),
        decisions: pick(ItemKind::Decision),
        notes: pick(ItemKind::Note),
        blockers: pick(ItemKind::Blocker),
        references: pick(ItemKind::Reference),
        milestones,
        tasks,
        orbit_sessions: linked_sessions(db, id)?,
        vault_documents,
        progress,
        next_action: next,
        activity: item_events(db, id, 30)?,
        project,
    })
}

/// One line per active project for the Command Centre: progress and the suggested next step.
#[derive(Debug, Clone, Serialize, PartialEq)]
pub struct Summary {
    pub id: String,
    pub name: String,
    pub updated_at: String,
    pub progress: Progress,
    pub open_blockers: u32,
    pub overdue: u32,
    pub next_action: NextAction,
}

/// The most recently updated non-archived projects (at most `limit`, up to 12).
pub fn summaries(db: &Db, limit: usize, today: NaiveDate) -> Result<Vec<Summary>> {
    let mut out = vec![];
    for p in list(db, false)?.into_iter().take(limit.min(12)) {
        let ov = overview(db, &p.id, today)?;
        out.push(Summary {
            open_blockers: ov.blockers.iter().filter(|b| b.status == "open").count() as u32,
            overdue: (ov.milestones.iter().filter(|m| m.overdue).count() + ov.tasks.iter().filter(|t| t.overdue).count()) as u32,
            id: p.id,
            name: p.name,
            updated_at: p.updated_at,
            progress: ov.progress,
            next_action: ov.next_action,
        });
    }
    Ok(out)
}

/// The project's records as a bounded system-prompt section, so Atlas resumes a project from
/// what is actually recorded. Records are labelled with who entered them; the suggested next
/// step is labelled as a rule-based suggestion. At most `budget` characters.
pub fn continuity_section(ov: &Overview, budget: usize) -> String {
    let mut out = String::from(
        "\n\n## Project records (from Atlas's project workspace)\nThese are the saved records of the active project. Decisions are binding until the user changes them. \
Records marked (atlas) were saved by you earlier; (user) by the user. Do not claim work is done unless a record or task says so.\n",
    );
    let p = &ov.project;
    if !p.brief.trim().is_empty() {
        out.push_str(&format!("Brief: {}\n", clip(p.brief.trim(), 800)));
    }
    out.push_str(&format!(
        "Progress: {}/{} milestones reached, {}/{} tasks done.\n",
        ov.progress.milestones_done, ov.progress.milestones_total, ov.progress.tasks_done, ov.progress.tasks_total
    ));
    let line = |i: &ProjectItem| {
        let due = i.due_date.as_deref().map(|d| format!(", due {d}{}", if i.overdue { " — overdue" } else { "" })).unwrap_or_default();
        format!("- {} ({}{}){}\n", clip(&i.title, 160), i.source, due, if i.body.is_empty() { String::new() } else { format!(": {}", clip(&i.body, 200)) })
    };
    let sections: [(&str, &Vec<ProjectItem>); 6] = [
        ("Open blockers", &ov.blockers),
        ("Decisions", &ov.decisions),
        ("Goals", &ov.goals),
        ("Requirements", &ov.requirements),
        ("Milestones", &ov.milestones),
        ("Notes", &ov.notes),
    ];
    for (name, list) in sections {
        let open: Vec<&ProjectItem> = list.iter().filter(|i| i.status == "open" || (i.kind == ItemKind::Milestone && i.status == "done")).collect();
        if open.is_empty() {
            continue;
        }
        let mut block = format!("{name}:\n");
        for i in open.iter().take(12) {
            let mut l = line(i);
            if i.kind == ItemKind::Milestone && i.status == "done" {
                l = l.replacen("- ", "- [reached] ", 1);
            }
            block.push_str(&l);
        }
        if out.len() + block.len() > budget {
            break;
        }
        out.push_str(&block);
    }
    let open_tasks: Vec<&TaskBrief> = ov.tasks.iter().filter(|t| t.status != "done").take(10).collect();
    if !open_tasks.is_empty() {
        let mut block = String::from("Open tasks:\n");
        for t in open_tasks {
            block.push_str(&format!("- {} [{}{}]\n", clip(&t.title, 140), t.priority, t.due_date.as_deref().map(|d| format!(", due {d}{}", if t.overdue { " — overdue" } else { "" })).unwrap_or_default()));
        }
        if out.len() + block.len() <= budget {
            out.push_str(&block);
        }
    }
    let n = &ov.next_action;
    let tail = format!("Suggested next step (rule-based, from the records): {} — {}\n", n.text, n.reason);
    if out.len() + tail.len() <= budget {
        out.push_str(&tail);
    }
    out
}

#[cfg(test)]
mod tests {
    use super::*;

    fn db() -> Db {
        Db::open_in_memory().unwrap()
    }
    fn d(s: &str) -> NaiveDate {
        NaiveDate::parse_from_str(s, "%Y-%m-%d").unwrap()
    }

    #[test]
    fn records_validate_dedupe_and_refuse_secrets() {
        let db = db();
        let p = create(&db, "Rover", "", "").unwrap();
        let m = add_item(&db, &p.id, ItemKind::Milestone, "Chassis assembled", "", Some("2026-12-10"), "user").unwrap();
        assert_eq!(m.status, "open");
        // Same open record twice (case and spacing ignored) is refused.
        let dup = add_item(&db, &p.id, ItemKind::Milestone, "  chassis   ASSEMBLED ", "", None, "atlas").unwrap_err();
        assert!(matches!(dup, AtlasError::Conflict(_)), "{dup:?}");
        // A different kind with the same title is fine.
        add_item(&db, &p.id, ItemKind::Note, "Chassis assembled", "", None, "user").unwrap();
        assert!(matches!(add_item(&db, &p.id, ItemKind::Note, "", "", None, "user"), Err(AtlasError::Validation(_))));
        assert!(matches!(add_item(&db, &p.id, ItemKind::Milestone, "x", "", Some("10/12/2026"), "user"), Err(AtlasError::Validation(_))));
        let secret = add_item(&db, &p.id, ItemKind::Note, "key", "sk-ant-api03-abcdefghijklmnopqrstuvwxyz0123456789", None, "atlas").unwrap_err();
        assert!(matches!(secret, AtlasError::PermissionDenied(_)), "{secret:?}");
        assert!(matches!(add_item(&db, "missing", ItemKind::Note, "x", "", None, "user"), Err(AtlasError::NotFound(_))));
    }

    #[test]
    fn status_changes_are_recorded_and_closed_items_free_the_title() {
        let db = db();
        let p = create(&db, "Rover", "", "").unwrap();
        let dec = add_item(&db, &p.id, ItemKind::Decision, "Use LiPo batteries", "", None, "user").unwrap();
        let dropped = update_item(&db, &dec.id, ItemPatch { status: Some("dropped".into()), ..Default::default() }, "user").unwrap();
        assert_eq!(dropped.status, "dropped");
        assert!(dropped.closed_at.is_some());
        // A superseded decision no longer blocks recording the same title again.
        add_item(&db, &p.id, ItemKind::Decision, "Use LiPo batteries", "with a BMS", None, "user").unwrap();
        assert!(matches!(update_item(&db, &dec.id, ItemPatch { status: Some("weird".into()), ..Default::default() }, "user"), Err(AtlasError::Validation(_))));
        let ev = item_events(&db, &p.id, 50).unwrap();
        assert!(ev.iter().any(|e| e.action == "status" && e.detail.contains("open → dropped")), "{ev:?}");
        assert_eq!(ev.iter().filter(|e| e.action == "added").count(), 2);
        delete_item(&db, &dec.id, "user").unwrap();
        assert!(matches!(get_item(&db, &dec.id), Err(AtlasError::NotFound(_))));
        assert!(item_events(&db, &p.id, 50).unwrap().iter().any(|e| e.action == "deleted"));
    }

    #[test]
    fn next_action_follows_the_documented_priority() {
        let db = db();
        let p = create(&db, "Rover", "", "").unwrap();
        let today = d("2026-12-01");
        // Empty project: asks for a brief.
        assert_eq!(overview(&db, &p.id, today).unwrap().next_action.kind, "brief");
        set_brief(&db, &p.id, "A small rover that maps a room.", "user").unwrap();
        assert_eq!(overview(&db, &p.id, today).unwrap().next_action.kind, "goal");
        let far = add_item(&db, &p.id, ItemKind::Milestone, "Mapping demo", "", Some("2027-03-01"), "user").unwrap();
        let ov = overview(&db, &p.id, today).unwrap();
        assert_eq!((ov.next_action.kind.as_str(), ov.next_action.ref_id.as_deref()), ("milestone", Some(far.id.as_str())));
        assert!(ov.next_action.text.starts_with("Plan the work"));
        let near = add_item(&db, &p.id, ItemKind::Milestone, "Motors spinning", "", Some("2026-12-05"), "user").unwrap();
        assert_eq!(overview(&db, &p.id, today).unwrap().next_action.ref_id.as_deref(), Some(near.id.as_str()));
        let b = add_item(&db, &p.id, ItemKind::Blocker, "Waiting for motor driver", "", None, "user").unwrap();
        let ov = overview(&db, &p.id, today).unwrap();
        assert_eq!((ov.next_action.kind.as_str(), ov.next_action.ref_id.as_deref()), ("blocker", Some(b.id.as_str())));
        update_item(&db, &b.id, ItemPatch { status: Some("done".into()), ..Default::default() }, "user").unwrap();
        // Overdue milestone is flagged.
        let late = add_item(&db, &p.id, ItemKind::Milestone, "Parts ordered", "", Some("2026-11-20"), "user").unwrap();
        let ov = overview(&db, &p.id, today).unwrap();
        assert!(ov.milestones.iter().find(|m| m.id == late.id).unwrap().overdue);
        assert_eq!(ov.next_action.ref_id.as_deref(), Some(late.id.as_str()));
        assert!(ov.next_action.reason.contains("was due"));
        assert_eq!(ov.progress.milestones_total, 3);
    }

    #[test]
    fn overview_reads_linked_tasks_and_continuity_is_bounded_and_labelled() {
        let db = db();
        let p = create(&db, "Rover", "", "").unwrap();
        let today = d("2026-12-01");
        let conn = db.conn().unwrap();
        for (id, title, status, due) in [("t1", "Order wheels", "open", Some("2026-11-28")), ("t2", "Sketch chassis", "done", None), ("t3", "Pick a lidar", "open", None)] {
            conn.execute(
                "INSERT INTO todos(id, project_id, title, status, due_date, created_at, updated_at) VALUES (?1,?2,?3,?4,?5,'2026-11-01T00:00:00Z','2026-11-01T00:00:00Z')",
                rusqlite::params![id, p.id, title, status, due],
            )
            .unwrap();
        }
        drop(conn);
        add_item(&db, &p.id, ItemKind::Decision, "Use ROS 2", "Humble on a Pi 5", None, "atlas").unwrap();
        let ov = overview(&db, &p.id, today).unwrap();
        assert_eq!((ov.progress.tasks_done, ov.progress.tasks_total), (1, 3));
        assert_eq!(ov.tasks[0].id, "t1");
        assert!(ov.tasks[0].overdue);
        assert_eq!(ov.next_action.kind, "task");
        assert!(ov.next_action.text.contains("Order wheels"));
        let s = continuity_section(&ov, 4000);
        assert!(s.contains("Use ROS 2 (atlas)") && s.contains("Order wheels") && s.contains("overdue"), "{s}");
        assert!(s.contains("Suggested next step (rule-based"), "{s}");
        assert!(!s.contains("Sketch chassis"), "done tasks are not listed as open: {s}");
        for i in 0..200 {
            add_item(&db, &p.id, ItemKind::Note, &format!("note number {i} with some padding text"), "body text ".repeat(10).as_str(), None, "user").unwrap();
        }
        let s = continuity_section(&overview(&db, &p.id, today).unwrap(), 1500);
        assert!(s.len() <= 1500 + 200, "budget respected: {}", s.len());
    }

    /// Measurement, not a pass/fail check: `cargo test -p atlas-core --release -- --ignored overview_cost --nocapture`.
    #[test]
    #[ignore]
    fn overview_cost_at_the_record_limit() {
        let db = Db::open_in_memory().unwrap();
        let p = create(&db, "Big", "", "").unwrap();
        let kinds = ItemKind::ALL;
        for i in 0..(MAX_ITEMS_PER_PROJECT as usize) {
            add_item(&db, &p.id, kinds[i % kinds.len()], &format!("record {i}"), "details text here", if i % 3 == 0 { Some("2026-12-10") } else { None }, "user").unwrap();
        }
        {
            let conn = db.conn().unwrap();
            for i in 0..500 {
                conn.execute(
                    "INSERT INTO todos(id, project_id, title, created_at, updated_at) VALUES (?1,?2,?3,'2026-11-01','2026-11-01')",
                    rusqlite::params![format!("t{i}"), p.id, format!("task {i}")],
                )
                .unwrap();
            }
        }
        let today = d("2026-12-01");
        let n = 20;
        let t = std::time::Instant::now();
        let mut len = 0;
        for _ in 0..n {
            let ov = overview(&db, &p.id, today).unwrap();
            len = continuity_section(&ov, 3500).len();
        }
        let per = t.elapsed().as_secs_f64() * 1000.0 / n as f64;
        println!("PERF overview+continuity with 2000 records and 500 tasks: {per:.1} ms per turn; section {len} chars");
    }

    #[test]
    fn summaries_list_active_projects_with_their_next_step() {
        let db = db();
        let a = create(&db, "Rover", "", "").unwrap();
        let b = create(&db, "Old", "", "").unwrap();
        update(&db, &b.id, "Old", "", "", true).unwrap();
        add_item(&db, &a.id, ItemKind::Blocker, "No motor driver", "", None, "user").unwrap();
        add_item(&db, &a.id, ItemKind::Milestone, "Demo", "", Some("2026-11-01"), "user").unwrap();
        let s = summaries(&db, 5, d("2026-12-01")).unwrap();
        assert_eq!(s.len(), 1, "archived projects are not listed");
        assert_eq!((s[0].open_blockers, s[0].overdue), (1, 1));
        assert_eq!(s[0].next_action.kind, "blocker");
    }

    #[test]
    fn deleting_a_project_removes_its_records_and_detaches_orbit() {
        let db = db();
        let p = create(&db, "Rover", "", "").unwrap();
        add_item(&db, &p.id, ItemKind::Goal, "Map a room", "", None, "user").unwrap();
        let mut s = crate::orbit::new_session("Rover plan", "approval_first");
        s.project_id = Some(p.id.clone());
        crate::orbit::save(&db, &mut s).unwrap();
        assert_eq!(overview(&db, &p.id, d("2026-12-01")).unwrap().orbit_sessions.len(), 1);
        delete(&db, &p.id).unwrap();
        let n: i64 = db.conn().unwrap().query_row("SELECT count(*) FROM project_items", [], |r| r.get(0)).unwrap();
        assert_eq!(n, 0);
        assert_eq!(crate::orbit::get(&db, &s.id).unwrap().project_id, None);
    }
}
