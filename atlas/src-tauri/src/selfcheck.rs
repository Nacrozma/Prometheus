//! `atlas-desktop --self-check <report.json>`: a support and release check that opens Atlas's real
//! data folder exactly as a normal launch would (including any schema upgrade, which first writes
//! the usual `atlas.pre-vN.bak` backup), verifies the database and writes a JSON report, then exits
//! without opening a window, the tray or any background work.
//!
//! It never reads credentials (they stay in the OS keyring) and the report holds counts and record
//! ids only, no content. It runs before Tauri starts, so it also works while Atlas is open
//! elsewhere is not a concern for the single-instance rule (it never reaches it).

use std::path::{Path, PathBuf};

/// Must match `identifier` in tauri.conf.json (a unit test checks it).
pub const IDENTIFIER: &str = "app.atlascopilot.desktop";

/// The folder Tauri's `app_data_dir()` resolves to, computed without starting Tauri.
pub fn data_dir() -> Option<PathBuf> {
    if let Ok(dir) = std::env::var("ATLAS_DATA_DIR") {
        return Some(PathBuf::from(dir));
    }
    let base = if cfg!(windows) {
        std::env::var_os("APPDATA").map(PathBuf::from)
    } else if cfg!(target_os = "macos") {
        std::env::var_os("HOME").map(|h| PathBuf::from(h).join("Library/Application Support"))
    } else {
        std::env::var_os("XDG_DATA_HOME").map(PathBuf::from).or_else(|| std::env::var_os("HOME").map(|h| PathBuf::from(h).join(".local/share")))
    }?;
    Some(base.join(IDENTIFIER))
}

/// `Some(report path)` when the process was started with `--self-check <path>`.
pub fn requested(args: &[String]) -> Option<PathBuf> {
    let i = args.iter().position(|a| a == "--self-check")?;
    Some(args.get(i + 1).map(PathBuf::from).unwrap_or_else(|| PathBuf::from("atlas-self-check.json")))
}

const TABLES: [&str; 10] = ["projects", "project_items", "conversations", "messages", "memories", "todos", "orbit_sessions", "vault_documents", "scheduled_jobs", "audit_events"];

/// Run the check against `dir`. Returns the report and whether every check passed.
pub fn check(dir: &Path, version: &str) -> (serde_json::Value, bool) {
    use serde_json::json;
    let db_path = dir.join("atlas.db");
    let existed = db_path.exists();
    let mut problems: Vec<String> = vec![];
    let before: Option<i64> = if existed {
        rusqlite::Connection::open_with_flags(&db_path, rusqlite::OpenFlags::SQLITE_OPEN_READ_ONLY)
            .and_then(|c| c.query_row("PRAGMA user_version", [], |r| r.get(0)))
            .map_err(|e| problems.push(format!("could not read the existing database: {e}")))
            .ok()
    } else {
        None
    };
    if let Err(e) = std::fs::create_dir_all(dir) {
        problems.push(format!("cannot create the data folder: {e}"));
    }
    let mut report = json!({
        "format": "atlas-self-check", "format_version": 1,
        "app_version": version,
        "data_dir": dir.to_string_lossy(),
        "database_existed": existed,
        "schema_before": before,
        "schema_supported": atlas_core::storage::CURRENT_SCHEMA_VERSION,
        "credentials": "not read: API keys are kept in the operating system's credential store",
    });
    match atlas_core::storage::Db::open(&db_path) {
        Err(e) => problems.push(format!("the database did not open: {e}")),
        Ok(db) => {
            let after = db.schema_version().unwrap_or(-1);
            report["schema_after"] = json!(after);
            if after != atlas_core::storage::CURRENT_SCHEMA_VERSION {
                problems.push(format!("schema is v{after}, expected v{}", atlas_core::storage::CURRENT_SCHEMA_VERSION));
            }
            if let Some(b) = before
                && b > 0
                && b < after
            {
                let bak = db_path.with_extension(format!("pre-v{after}.bak"));
                report["upgrade_backup"] = json!(bak.exists().then(|| bak.to_string_lossy().to_string()));
                if !bak.exists() {
                    problems.push("the database was upgraded but no pre-upgrade backup was found".into());
                }
            }
            if let Ok(conn) = db.conn() {
                let integrity: String = conn.query_row("PRAGMA integrity_check", [], |r| r.get(0)).unwrap_or_else(|e| e.to_string());
                if integrity != "ok" {
                    problems.push(format!("integrity check: {integrity}"));
                }
                report["integrity"] = json!(integrity);
                let fk: i64 = conn.query_row("SELECT count(*) FROM pragma_foreign_key_check", [], |r| r.get(0)).unwrap_or(-1);
                if fk != 0 {
                    problems.push(format!("{fk} foreign-key problems"));
                }
                report["foreign_key_problems"] = json!(fk);
                let mut counts = serde_json::Map::new();
                let mut ids = serde_json::Map::new();
                for t in TABLES {
                    let n: i64 = conn.query_row(&format!("SELECT count(*) FROM {t}"), [], |r| r.get(0)).unwrap_or(-1);
                    counts.insert(t.into(), json!(n));
                    if ["projects", "project_items", "memories", "todos", "conversations"].contains(&t) {
                        let list: Vec<String> = conn
                            .prepare(&format!("SELECT id FROM {t} ORDER BY rowid LIMIT 50"))
                            .and_then(|mut st| st.query_map([], |r| r.get::<_, String>(0))?.collect())
                            .unwrap_or_default();
                        ids.insert(t.into(), json!(list));
                    }
                }
                report["counts"] = json!(counts);
                report["ids"] = json!(ids);
                // Settings must still parse into this version's model (defaults fill new fields).
                drop(conn);
                match atlas_core::settings::Settings::load(&db) {
                    Ok(_) => report["settings"] = json!("ok"),
                    Err(e) => problems.push(format!("settings did not load: {e}")),
                }
            }
        }
    }
    let ok = problems.is_empty();
    report["problems"] = json!(problems);
    report["ok"] = json!(ok);
    (report, ok)
}

/// Write the report and return the process exit code (0 = all checks passed).
pub fn run(report_path: &Path, version: &str) -> i32 {
    let Some(dir) = data_dir() else {
        eprintln!("self-check: no data folder could be determined");
        return 2;
    };
    let (report, ok) = check(&dir, version);
    let text = serde_json::to_string_pretty(&report).unwrap_or_default();
    if let Err(e) = std::fs::write(report_path, &text) {
        eprintln!("self-check: could not write {}: {e}", report_path.display());
        return 2;
    }
    if ok { 0 } else { 1 }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn identifier_matches_the_tauri_config() {
        let conf: serde_json::Value = serde_json::from_str(include_str!("../tauri.conf.json")).unwrap();
        assert_eq!(conf["identifier"], IDENTIFIER);
    }

    #[test]
    fn argument_parsing() {
        let a = |v: &[&str]| v.iter().map(|s| s.to_string()).collect::<Vec<_>>();
        assert_eq!(requested(&a(&["atlas", "--self-check", "r.json"])), Some(PathBuf::from("r.json")));
        assert_eq!(requested(&a(&["atlas", "--self-check"])), Some(PathBuf::from("atlas-self-check.json")));
        assert_eq!(requested(&a(&["atlas"])), None);
    }

    #[test]
    fn fresh_folder_and_upgrade_from_v10_keep_data_and_leave_a_backup() {
        let dir = std::env::temp_dir().join(format!("atlas-selfcheck-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        // Fresh: creates the database at the current schema.
        let (r, ok) = check(&dir, "1.0.0");
        assert!(ok, "{r}");
        assert_eq!(r["database_existed"], false);
        assert_eq!(r["schema_after"], atlas_core::storage::CURRENT_SCHEMA_VERSION);
        assert_eq!(r["integrity"], "ok");
        std::fs::remove_dir_all(&dir).unwrap();

        // A 0.7.0 database (schema 10) with a project, a memory and a task.
        std::fs::create_dir_all(&dir).unwrap();
        {
            let c = rusqlite::Connection::open(dir.join("atlas.db")).unwrap();
            atlas_core::storage::migrations::apply_list(&c, &atlas_core::storage::MIGRATIONS[..10]).unwrap();
            c.execute_batch(
                "INSERT INTO projects(id, name, description, instructions, created_at, updated_at) VALUES ('p-070','Garden','','Organic only','2026-11-01','2026-11-01');
                 INSERT INTO memories(id, project_id, kind, content, source, created_at, updated_at) VALUES ('m-070','p-070','fact','Tomatoes in bed three','user','2026-11-01','2026-11-01');
                 INSERT INTO todos(id, project_id, title, created_at, updated_at) VALUES ('t-070','p-070','Water the tomatoes','2026-11-01','2026-11-01');",
            )
            .unwrap();
        }
        let (r, ok) = check(&dir, "1.0.0");
        assert!(ok, "{r}");
        assert_eq!(r["schema_before"], 10);
        assert_eq!(r["schema_after"], atlas_core::storage::CURRENT_SCHEMA_VERSION);
        assert!(r["upgrade_backup"].as_str().is_some_and(|p| p.ends_with(".bak")), "{r}");
        assert_eq!(r["ids"]["projects"][0], "p-070");
        assert_eq!(r["ids"]["memories"][0], "m-070");
        assert_eq!(r["ids"]["todos"][0], "t-070");
        assert_eq!(r["counts"]["project_items"], 0);
        assert!(!r.to_string().contains("Tomatoes"), "the report holds ids and counts, never content");
        std::fs::remove_dir_all(&dir).unwrap();
    }
}
