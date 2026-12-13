//! Ordered schema migrations tracked with `PRAGMA user_version`. Never edit a released
//! migration; append a new one instead.

use crate::error::{AtlasError, Result};
use rusqlite::Connection;

pub const MIGRATIONS: &[&str] = &[
    // v1 — initial schema.
    r#"
    CREATE TABLE atlas_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
    INSERT INTO atlas_meta(key, value) VALUES ('created_by', 'atlas-copilot');

    CREATE TABLE settings (
        key TEXT PRIMARY KEY,
        value TEXT NOT NULL,
        updated_at TEXT NOT NULL
    );

    CREATE TABLE projects (
        id TEXT PRIMARY KEY,
        name TEXT NOT NULL,
        description TEXT NOT NULL DEFAULT '',
        instructions TEXT NOT NULL DEFAULT '',
        archived INTEGER NOT NULL DEFAULT 0,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    );

    CREATE TABLE conversations (
        id TEXT PRIMARY KEY,
        project_id TEXT REFERENCES projects(id) ON DELETE SET NULL,
        title TEXT NOT NULL,
        archived INTEGER NOT NULL DEFAULT 0,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    );
    CREATE INDEX idx_conversations_project ON conversations(project_id);

    -- role: user | assistant | tool | notice
    -- content: what the UI shows. native: provider-exact payload replayed to that provider.
    CREATE TABLE messages (
        id TEXT PRIMARY KEY,
        conversation_id TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
        seq INTEGER NOT NULL,
        role TEXT NOT NULL CHECK (role IN ('user','assistant','tool','notice')),
        content TEXT NOT NULL,
        parts TEXT,
        native TEXT,
        provider_id TEXT,
        model TEXT,
        status TEXT NOT NULL DEFAULT 'complete',
        task_id TEXT,
        usage TEXT,
        created_at TEXT NOT NULL
    );
    CREATE INDEX idx_messages_conversation ON messages(conversation_id, seq);
    CREATE VIRTUAL TABLE messages_fts USING fts5(content, content='messages', content_rowid='rowid');
    CREATE TRIGGER messages_ai AFTER INSERT ON messages BEGIN
        INSERT INTO messages_fts(rowid, content) VALUES (new.rowid, new.content);
    END;
    CREATE TRIGGER messages_ad AFTER DELETE ON messages BEGIN
        INSERT INTO messages_fts(messages_fts, rowid, content) VALUES ('delete', old.rowid, old.content);
    END;
    CREATE TRIGGER messages_au AFTER UPDATE OF content ON messages BEGIN
        INSERT INTO messages_fts(messages_fts, rowid, content) VALUES ('delete', old.rowid, old.content);
        INSERT INTO messages_fts(rowid, content) VALUES (new.rowid, new.content);
    END;

    CREATE TABLE memories (
        id TEXT PRIMARY KEY,
        project_id TEXT REFERENCES projects(id) ON DELETE CASCADE,
        kind TEXT NOT NULL CHECK (kind IN ('preference','fact','note')),
        content TEXT NOT NULL,
        source TEXT NOT NULL CHECK (source IN ('user','assistant')),
        pinned INTEGER NOT NULL DEFAULT 0,
        use_count INTEGER NOT NULL DEFAULT 0,
        last_used_at TEXT,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    );
    CREATE VIRTUAL TABLE memories_fts USING fts5(content, content='memories', content_rowid='rowid');
    CREATE TRIGGER memories_ai AFTER INSERT ON memories BEGIN
        INSERT INTO memories_fts(rowid, content) VALUES (new.rowid, new.content);
    END;
    CREATE TRIGGER memories_ad AFTER DELETE ON memories BEGIN
        INSERT INTO memories_fts(memories_fts, rowid, content) VALUES ('delete', old.rowid, old.content);
    END;
    CREATE TRIGGER memories_au AFTER UPDATE OF content ON memories BEGIN
        INSERT INTO memories_fts(memories_fts, rowid, content) VALUES ('delete', old.rowid, old.content);
        INSERT INTO memories_fts(rowid, content) VALUES (new.rowid, new.content);
    END;

    CREATE TABLE tasks (
        id TEXT PRIMARY KEY,
        conversation_id TEXT REFERENCES conversations(id) ON DELETE SET NULL,
        request TEXT NOT NULL,
        status TEXT NOT NULL,
        plan TEXT,
        summary TEXT,
        error TEXT,
        verification TEXT,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        finished_at TEXT
    );
    CREATE INDEX idx_tasks_status ON tasks(status);

    CREATE TABLE task_steps (
        id TEXT PRIMARY KEY,
        task_id TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
        seq INTEGER NOT NULL,
        tool_id TEXT NOT NULL,
        call_id TEXT,
        input TEXT NOT NULL,
        permission TEXT NOT NULL,
        status TEXT NOT NULL,
        output TEXT,
        error TEXT,
        action_hash TEXT NOT NULL,
        approval_id TEXT,
        duration_ms INTEGER,
        started_at TEXT NOT NULL,
        finished_at TEXT
    );
    CREATE INDEX idx_steps_task ON task_steps(task_id, seq);

    -- status: pending | approved | rejected | expired | consumed
    CREATE TABLE approvals (
        id TEXT PRIMARY KEY,
        task_id TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
        step_id TEXT NOT NULL,
        tool_id TEXT NOT NULL,
        action_hash TEXT NOT NULL,
        preview TEXT NOT NULL,
        status TEXT NOT NULL,
        created_at TEXT NOT NULL,
        decided_at TEXT,
        consumed_at TEXT
    );
    CREATE INDEX idx_approvals_status ON approvals(status);

    CREATE TABLE providers (
        id TEXT PRIMARY KEY,
        kind TEXT NOT NULL,
        label TEXT NOT NULL,
        base_url TEXT NOT NULL,
        default_model TEXT,
        enabled INTEGER NOT NULL DEFAULT 1,
        status TEXT NOT NULL DEFAULT 'not_configured',
        status_detail TEXT,
        last_checked_at TEXT,
        models TEXT,
        key_hint TEXT,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    );

    CREATE TABLE integrations (
        id TEXT PRIMARY KEY,
        enabled INTEGER NOT NULL DEFAULT 0,
        status TEXT NOT NULL DEFAULT 'not_configured',
        status_detail TEXT,
        last_checked_at TEXT,
        key_hint TEXT,
        config TEXT NOT NULL DEFAULT '{}'
    );

    CREATE TABLE tool_state (
        tool_id TEXT PRIMARY KEY,
        enabled INTEGER NOT NULL DEFAULT 1,
        use_count INTEGER NOT NULL DEFAULT 0,
        failure_count INTEGER NOT NULL DEFAULT 0,
        last_used_at TEXT
    );

    CREATE TABLE file_grants (
        id TEXT PRIMARY KEY,
        path TEXT NOT NULL,
        label TEXT NOT NULL,
        created_at TEXT NOT NULL
    );

    CREATE TABLE usage_records (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        ts TEXT NOT NULL,
        provider_id TEXT NOT NULL,
        model TEXT NOT NULL,
        input_tokens INTEGER,
        output_tokens INTEGER,
        duration_ms INTEGER NOT NULL,
        estimated_cost_usd REAL,
        outcome TEXT NOT NULL
    );
    CREATE INDEX idx_usage_ts ON usage_records(ts);

    -- Safe, content-free event log. detail never holds message text or secrets.
    CREATE TABLE audit_events (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        ts TEXT NOT NULL,
        kind TEXT NOT NULL,
        level TEXT NOT NULL DEFAULT 'info',
        task_id TEXT,
        tool_id TEXT,
        detail TEXT NOT NULL DEFAULT '{}'
    );
    CREATE INDEX idx_audit_ts ON audit_events(ts);
    "#,
    // v2 — Atlas Forge (engineering projects, change snapshots, command runs) and pricing provenance.
    r#"
    ALTER TABLE usage_records ADD COLUMN price_status TEXT;
    ALTER TABLE usage_records ADD COLUMN mission_id TEXT;
    CREATE INDEX idx_usage_mission ON usage_records(mission_id);

    ALTER TABLE conversations ADD COLUMN forge_project_id TEXT;
    ALTER TABLE conversations ADD COLUMN discipline TEXT;

    CREATE TABLE forge_projects (
        id TEXT PRIMARY KEY,
        name TEXT NOT NULL,
        root_path TEXT NOT NULL UNIQUE,
        test_command TEXT,
        build_command TEXT,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    );

    -- One row per file Atlas changed in a Forge project. before_content lets a change be
    -- reverted, but only while the file still matches after_sha256 (checked at revert time).
    CREATE TABLE forge_changes (
        id TEXT PRIMARY KEY,
        project_id TEXT NOT NULL REFERENCES forge_projects(id) ON DELETE CASCADE,
        path TEXT NOT NULL,
        kind TEXT NOT NULL CHECK (kind IN ('create','modify')),
        before_content TEXT,
        before_sha256 TEXT,
        after_sha256 TEXT NOT NULL,
        summary TEXT NOT NULL DEFAULT '',
        task_id TEXT,
        source TEXT NOT NULL,
        created_at TEXT NOT NULL,
        reverted_at TEXT
    );
    CREATE INDEX idx_forge_changes_project ON forge_changes(project_id, created_at);

    CREATE TABLE forge_runs (
        id TEXT PRIMARY KEY,
        project_id TEXT NOT NULL REFERENCES forge_projects(id) ON DELETE CASCADE,
        argv TEXT NOT NULL,
        initiated_by TEXT NOT NULL CHECK (initiated_by IN ('user','model')),
        status TEXT NOT NULL,
        exit_code INTEGER,
        duration_ms INTEGER,
        output TEXT NOT NULL DEFAULT '',
        summary TEXT,
        task_id TEXT,
        created_at TEXT NOT NULL,
        finished_at TEXT
    );
    CREATE INDEX idx_forge_runs_project ON forge_runs(project_id, created_at);
    "#,
    // v3 — sibling link (paired peers; secrets live in the OS credential store) and the mission ledger.
    r#"
    CREATE TABLE siblings (
        id TEXT PRIMARY KEY,
        name TEXT NOT NULL,
        endpoint TEXT NOT NULL,
        status TEXT NOT NULL CHECK (status IN ('paired','revoked')),
        remote_version TEXT,
        adapter_version TEXT,
        capabilities TEXT,
        health TEXT,
        last_seen_at TEXT,
        last_error TEXT,
        paired_at TEXT NOT NULL,
        revoked_at TEXT
    );

    CREATE TABLE missions (
        id TEXT PRIMARY KEY,
        title TEXT NOT NULL,
        mode TEXT NOT NULL CHECK (mode IN ('consultation','collaborative','delegated')),
        objective TEXT NOT NULL,
        shared_context TEXT NOT NULL DEFAULT '',
        state TEXT NOT NULL,
        sibling_id TEXT,
        forge_project_id TEXT,
        conversation_id TEXT,
        idempotency_key TEXT NOT NULL,
        sent_at TEXT,
        remote_state TEXT,
        remote_seq INTEGER NOT NULL DEFAULT 0,
        result_summary TEXT,
        last_error TEXT,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    );
    CREATE INDEX idx_missions_state ON missions(state);

    -- Every message and state change is a row; remote events are de-duplicated by their sequence.
    CREATE TABLE mission_events (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        mission_id TEXT NOT NULL REFERENCES missions(id) ON DELETE CASCADE,
        source TEXT NOT NULL CHECK (source IN ('atlas','prometheus','user','system')),
        kind TEXT NOT NULL,
        content TEXT NOT NULL,
        remote_seq INTEGER,
        created_at TEXT NOT NULL,
        UNIQUE (mission_id, source, remote_seq)
    );
    CREATE INDEX idx_mission_events ON mission_events(mission_id, id);
    "#,
    // v0.4.2: notifications shown in Atlas (and by the system when the owner allows it).
    r#"
    CREATE TABLE notifications (
        id TEXT PRIMARY KEY,
        category TEXT NOT NULL CHECK (category IN ('approval','reply','mission','error','test')),
        title TEXT NOT NULL,
        detail TEXT NOT NULL DEFAULT '',
        target TEXT NOT NULL DEFAULT '',
        dedupe_key TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL,
        read_at TEXT,
        shown_by_system INTEGER NOT NULL DEFAULT 0
    );
    CREATE INDEX idx_notifications_unread ON notifications(read_at, created_at);
    CREATE INDEX idx_notifications_dedupe ON notifications(dedupe_key, read_at);
    "#,
    // v0.5.0: the owner's tasks (to-dos), the scheduler, and more notification kinds.
    // "tasks" (above) are records of tool-using turns; the owner's to-do list is "todos".
    r#"
    CREATE TABLE todos (
        id TEXT PRIMARY KEY,
        parent_id TEXT REFERENCES todos(id) ON DELETE CASCADE,
        project_id TEXT REFERENCES projects(id) ON DELETE SET NULL,
        title TEXT NOT NULL,
        notes TEXT NOT NULL DEFAULT '',
        status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open','in_progress','done','cancelled')),
        priority TEXT NOT NULL DEFAULT 'normal' CHECK (priority IN ('low','normal','high','urgent')),
        category TEXT NOT NULL DEFAULT '',
        due_date TEXT,
        due_time TEXT,
        remind_at TEXT,
        recurrence TEXT NOT NULL DEFAULT 'none' CHECK (recurrence IN ('none','daily','weekdays','weekly','monthly','yearly')),
        recur_interval INTEGER NOT NULL DEFAULT 1 CHECK (recur_interval BETWEEN 1 AND 365),
        source TEXT NOT NULL DEFAULT 'user' CHECK (source IN ('user','atlas')),
        conversation_id TEXT REFERENCES conversations(id) ON DELETE SET NULL,
        postponed_count INTEGER NOT NULL DEFAULT 0,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        completed_at TEXT
    );
    CREATE INDEX idx_todos_status_due ON todos(status, due_date);
    CREATE INDEX idx_todos_parent ON todos(parent_id);
    CREATE INDEX idx_todos_project ON todos(project_id);
    CREATE TABLE todo_events (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        todo_id TEXT NOT NULL REFERENCES todos(id) ON DELETE CASCADE,
        at TEXT NOT NULL,
        kind TEXT NOT NULL,
        detail TEXT NOT NULL DEFAULT ''
    );
    CREATE INDEX idx_todo_events ON todo_events(todo_id, id);

    CREATE TABLE scheduled_jobs (
        id TEXT PRIMARY KEY,
        kind TEXT NOT NULL,
        subject TEXT NOT NULL DEFAULT '',
        run_at TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','running','done','missed','cancelled','failed')),
        attempts INTEGER NOT NULL DEFAULT 0,
        payload TEXT NOT NULL DEFAULT '{}',
        result TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL,
        started_at TEXT,
        finished_at TEXT,
        UNIQUE (kind, subject, run_at)
    );
    CREATE INDEX idx_jobs_due ON scheduled_jobs(status, run_at);

    -- Notifications gain kinds (reminder, deadline, briefing, focus). The list of kinds is
    -- enforced in the core, so the table no longer repeats it. Existing rows are kept.
    CREATE TABLE notifications_v5 (
        id TEXT PRIMARY KEY,
        category TEXT NOT NULL,
        title TEXT NOT NULL,
        detail TEXT NOT NULL DEFAULT '',
        target TEXT NOT NULL DEFAULT '',
        dedupe_key TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL,
        read_at TEXT,
        shown_by_system INTEGER NOT NULL DEFAULT 0
    );
    INSERT INTO notifications_v5 SELECT id, category, title, detail, target, dedupe_key, created_at, read_at, shown_by_system FROM notifications;
    DROP TABLE notifications;
    ALTER TABLE notifications_v5 RENAME TO notifications;
    CREATE INDEX idx_notifications_unread ON notifications(read_at, created_at);
    CREATE INDEX idx_notifications_dedupe ON notifications(dedupe_key, read_at);
    "#,
    // v6 (0.5.0 stage 4): Focus Mode sessions; notifications held during one are flagged.
    // The session recap keeps its marker in atlas_meta (no table needed).
    r#"
    CREATE TABLE focus_sessions (
        id TEXT PRIMARY KEY,
        started_at TEXT NOT NULL,
        planned_end TEXT NOT NULL,
        ended_at TEXT,
        todo_id TEXT REFERENCES todos(id) ON DELETE SET NULL,
        label TEXT NOT NULL DEFAULT '',
        outcome TEXT NOT NULL DEFAULT '' CHECK (outcome IN ('','completed','stopped'))
    );
    CREATE INDEX idx_focus_active ON focus_sessions(ended_at);
    ALTER TABLE notifications ADD COLUMN held INTEGER NOT NULL DEFAULT 0;
    "#,
    // v7 (0.5.0 stage 5): the Knowledge Vault. Imported documents (Atlas keeps its own copy; the
    // original is never changed), their searchable passages with page or heading, a full-text
    // index kept in step by triggers, and the sources a reply was given (for citations).
    // Additive only.
    r#"
    CREATE TABLE vault_documents (
        id TEXT PRIMARY KEY,
        project_id TEXT REFERENCES projects(id) ON DELETE SET NULL,
        title TEXT NOT NULL,
        file_name TEXT NOT NULL,
        source_path TEXT NOT NULL DEFAULT '',
        stored_name TEXT NOT NULL,
        kind TEXT NOT NULL CHECK (kind IN ('txt','md','pdf','docx')),
        size_bytes INTEGER NOT NULL,
        content_hash TEXT NOT NULL,
        status TEXT NOT NULL CHECK (status IN ('imported','processing','indexed','needs_reindex','failed')),
        error TEXT,
        pages INTEGER,
        sections INTEGER NOT NULL DEFAULT 0,
        chunks INTEGER NOT NULL DEFAULT 0,
        chars INTEGER NOT NULL DEFAULT 0,
        extractor_version INTEGER NOT NULL DEFAULT 0,
        index_version INTEGER NOT NULL DEFAULT 0,
        imported_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        indexed_at TEXT,
        opened_at TEXT,
        source_modified_at TEXT
    );
    CREATE INDEX idx_vault_docs_project ON vault_documents(project_id, status);
    CREATE INDEX idx_vault_docs_hash ON vault_documents(content_hash);
    CREATE TABLE vault_chunks (
        id TEXT PRIMARY KEY,
        document_id TEXT NOT NULL REFERENCES vault_documents(id) ON DELETE CASCADE,
        seq INTEGER NOT NULL,
        page INTEGER,
        heading TEXT NOT NULL DEFAULT '',
        start_offset INTEGER NOT NULL,
        overlap INTEGER NOT NULL DEFAULT 0,
        content TEXT NOT NULL,
        content_hash TEXT NOT NULL,
        UNIQUE (document_id, seq)
    );
    CREATE VIRTUAL TABLE vault_fts USING fts5(content, heading, title, tokenize = 'unicode61 remove_diacritics 2');
    CREATE TRIGGER vault_chunks_ai AFTER INSERT ON vault_chunks BEGIN
        INSERT INTO vault_fts(rowid, content, heading, title)
        VALUES (new.rowid, new.content, new.heading, (SELECT title FROM vault_documents WHERE id = new.document_id));
    END;
    CREATE TRIGGER vault_chunks_ad AFTER DELETE ON vault_chunks BEGIN
        DELETE FROM vault_fts WHERE rowid = old.rowid;
    END;
    CREATE TABLE vault_turn_sources (
        user_message_id TEXT NOT NULL REFERENCES messages(id) ON DELETE CASCADE,
        label TEXT NOT NULL,
        chunk_id TEXT,
        document_id TEXT,
        title TEXT NOT NULL,
        kind TEXT NOT NULL,
        page INTEGER,
        heading TEXT NOT NULL DEFAULT '',
        excerpt TEXT NOT NULL,
        sent INTEGER NOT NULL,
        PRIMARY KEY (user_message_id, label)
    );
    "#,
    // v8 (0.5.0 stage 6): memory quality and the Trust Center. Additive only.
    // Memories gain a lifecycle (active, needs review, outdated, superseded), the time the owner
    // last confirmed them, an optional review date, the memory that replaced them, and where they
    // were saved; edits keep a history (deleted with the memory). Audit events gain structured
    // fields so the Trust Center can say what happened, who started it, whether data left the
    // device, whether approval was involved and how it ended; existing events are classified.
    r#"
    ALTER TABLE memories ADD COLUMN status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active','needs_review','outdated','superseded'));
    ALTER TABLE memories ADD COLUMN confirmed_at TEXT;
    ALTER TABLE memories ADD COLUMN review_after TEXT;
    ALTER TABLE memories ADD COLUMN superseded_by TEXT;
    ALTER TABLE memories ADD COLUMN conversation_id TEXT;
    UPDATE memories SET confirmed_at = created_at WHERE confirmed_at IS NULL;
    CREATE INDEX idx_memories_status ON memories(status);
    CREATE TABLE memory_history (
        id TEXT PRIMARY KEY,
        memory_id TEXT NOT NULL REFERENCES memories(id) ON DELETE CASCADE,
        ts TEXT NOT NULL,
        action TEXT NOT NULL CHECK (action IN ('created','edited','confirmed','marked_outdated','superseded','restored','review_due')),
        actor TEXT NOT NULL CHECK (actor IN ('user','assistant','atlas')),
        old_content TEXT,
        new_content TEXT
    );
    CREATE INDEX idx_memory_history ON memory_history(memory_id, ts);

    ALTER TABLE audit_events ADD COLUMN category TEXT NOT NULL DEFAULT 'system';
    ALTER TABLE audit_events ADD COLUMN actor TEXT NOT NULL DEFAULT 'atlas';
    ALTER TABLE audit_events ADD COLUMN resource TEXT;
    ALTER TABLE audit_events ADD COLUMN project_id TEXT;
    ALTER TABLE audit_events ADD COLUMN provider TEXT;
    ALTER TABLE audit_events ADD COLUMN model TEXT;
    ALTER TABLE audit_events ADD COLUMN left_device INTEGER NOT NULL DEFAULT 0;
    ALTER TABLE audit_events ADD COLUMN approval TEXT;
    ALTER TABLE audit_events ADD COLUMN outcome TEXT NOT NULL DEFAULT 'ok';
    ALTER TABLE audit_events ADD COLUMN reversible INTEGER;
    ALTER TABLE audit_events ADD COLUMN op_key TEXT;
    UPDATE audit_events SET category = CASE
        WHEN kind LIKE 'vault.%' THEN 'knowledge'
        WHEN kind LIKE 'memory.%' THEN 'memory'
        WHEN kind LIKE 'tool.%' OR kind LIKE 'file.%' THEN 'tools'
        WHEN kind LIKE 'forge.%' THEN 'forge'
        WHEN kind LIKE 'provider.%' OR kind LIKE 'credential.%' THEN 'providers'
        WHEN kind LIKE 'approval.%' THEN 'approvals'
        WHEN kind LIKE 'mission%' OR kind LIKE 'sibling.%' THEN 'sibling'
        WHEN kind LIKE 'scheduler.%' OR kind LIKE 'focus.%' OR kind LIKE 'todo.%' THEN 'background'
        WHEN kind LIKE 'voice.%' THEN 'voice'
        WHEN kind LIKE 'settings.%' OR kind LIKE 'desktop.%' OR kind LIKE 'backup.%' THEN 'settings'
        ELSE 'system' END,
      outcome = CASE WHEN level IN ('warn','error') THEN 'warning' ELSE 'ok' END;
    CREATE INDEX idx_audit_category ON audit_events(category, id);
    CREATE UNIQUE INDEX idx_audit_op_key ON audit_events(op_key) WHERE op_key IS NOT NULL;
    "#,
    // v9 (0.5.0 stage 7): specialist missions. A mission is one objective worked by one or more
    // specialists in order; each step records which specialist ran, what context categories it was
    // given (ids and counts, never content), who processed it, what it produced (a validated
    // structured result) and how it ended. Specialists can be switched off individually.
    r#"
    CREATE TABLE specialist_missions (
        id TEXT PRIMARY KEY,
        title TEXT NOT NULL,
        objective TEXT NOT NULL,
        workflow TEXT NOT NULL,
        origin TEXT NOT NULL CHECK (origin IN ('user','atlas')),
        status TEXT NOT NULL CHECK (status IN ('queued','running','completed','partial','failed','cancelled','interrupted')),
        conversation_id TEXT REFERENCES conversations(id) ON DELETE SET NULL,
        project_id TEXT REFERENCES projects(id) ON DELETE SET NULL,
        forge_project_id TEXT,
        error TEXT,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        finished_at TEXT
    );
    CREATE INDEX idx_spec_missions_status ON specialist_missions(status, created_at);
    CREATE TABLE specialist_steps (
        id TEXT PRIMARY KEY,
        mission_id TEXT NOT NULL REFERENCES specialist_missions(id) ON DELETE CASCADE,
        seq INTEGER NOT NULL,
        specialist_id TEXT NOT NULL,
        specialist_version INTEGER NOT NULL,
        status TEXT NOT NULL CHECK (status IN ('pending','running','completed','failed','invalid_output','cancelled','skipped','interrupted')),
        task_id TEXT,
        provider TEXT,
        model TEXT,
        local INTEGER,
        input_tokens INTEGER,
        output_tokens INTEGER,
        estimated_cost_usd REAL,
        context_manifest TEXT NOT NULL DEFAULT '{}',
        result TEXT,
        error TEXT,
        started_at TEXT,
        finished_at TEXT,
        UNIQUE (mission_id, seq)
    );
    CREATE TABLE specialist_state (
        specialist_id TEXT PRIMARY KEY,
        enabled INTEGER NOT NULL DEFAULT 1,
        updated_at TEXT NOT NULL
    );
    "#,
    // v10: ORBIT sessions (plans with versions, workflows). One JSON document per session; the core
    // validates every change before it is written (see orbit.rs).
    r#"
    CREATE TABLE orbit_sessions (
        id TEXT PRIMARY KEY,
        title TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        archived INTEGER NOT NULL DEFAULT 0,
        data TEXT NOT NULL
    );
    CREATE INDEX idx_orbit_sessions_updated ON orbit_sessions (updated_at);
    "#,
    // v11 (ATLAS 1.0): projects become workspaces. A brief, typed project records (goals,
    // requirements, milestones, decisions, notes, blockers, references) with their own history, and
    // ORBIT sessions can belong to a project. Additive only: nothing existing is rewritten.
    r#"
    ALTER TABLE projects ADD COLUMN brief TEXT NOT NULL DEFAULT '';
    CREATE TABLE project_items (
        id TEXT PRIMARY KEY,
        project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
        kind TEXT NOT NULL CHECK (kind IN ('goal','requirement','milestone','decision','note','blocker','reference')),
        title TEXT NOT NULL,
        body TEXT NOT NULL DEFAULT '',
        status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open','done','dropped')),
        due_date TEXT,
        source TEXT NOT NULL DEFAULT 'user' CHECK (source IN ('user','atlas')),
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        closed_at TEXT
    );
    CREATE INDEX idx_project_items_project ON project_items (project_id, kind, status);
    CREATE TABLE project_item_events (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
        item_id TEXT NOT NULL,
        action TEXT NOT NULL,
        actor TEXT NOT NULL,
        detail TEXT NOT NULL DEFAULT '',
        at TEXT NOT NULL
    );
    CREATE INDEX idx_project_item_events ON project_item_events (project_id, at);
    ALTER TABLE orbit_sessions ADD COLUMN project_id TEXT REFERENCES projects(id) ON DELETE SET NULL;
    CREATE INDEX idx_orbit_sessions_project ON orbit_sessions (project_id);
    "#,
    // v12: restart recovery. A step that was running when Atlas stopped becomes 'uncertain' (it is
    // never re-run); `recovery` holds the read-only check's evidence and the owner's decision as
    // JSON. Additive only: the status column is free text, so no existing row changes.
    r#"
    ALTER TABLE task_steps ADD COLUMN recovery TEXT;
    "#,
];

pub const CURRENT_SCHEMA_VERSION: i64 = MIGRATIONS.len() as i64;

pub fn apply(conn: &Connection) -> Result<()> {
    apply_list(conn, MIGRATIONS)
}

/// Apply each pending migration in its own transaction, bumping `user_version` inside it,
/// so a failure leaves the database at the last fully applied version.
pub fn apply_list(conn: &Connection, migrations: &[&str]) -> Result<()> {
    let current: i64 = conn.query_row("PRAGMA user_version", [], |r| r.get(0))?;
    for (idx, sql) in migrations.iter().enumerate() {
        let version = idx as i64 + 1;
        if version <= current {
            continue;
        }
        let script = format!("BEGIN;\n{sql}\nPRAGMA user_version = {version};\nCOMMIT;");
        if let Err(e) = conn.execute_batch(&script) {
            let _ = conn.execute_batch("ROLLBACK;");
            return Err(AtlasError::Storage(format!("migration to v{version} failed: {e}")));
        }
    }
    Ok(())
}
