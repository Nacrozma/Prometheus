//! The IPC surface. Every command here is narrow, takes typed arguments, and delegates to the
//! trusted core. There is no general filesystem, shell or network command. Paths that leave the
//! workspace only ever come from native dialogs the user operated.

use crate::AppState;
use atlas_core::ai::ProviderKind;
use atlas_core::engine::{TurnEvent, TurnParams, TurnSummary};
use atlas_core::error::AtlasError;
use atlas_core::memory::MemoryKind;
use atlas_core::settings::Settings;
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};
use std::path::PathBuf;
use tauri::ipc::Channel;
use tauri::Manager as _;
use tauri::{AppHandle, State};
use tauri_plugin_dialog::DialogExt;
use tauri_plugin_opener::OpenerExt;

type R<T> = Result<T, AtlasError>;

pub fn handler() -> impl Fn(tauri::ipc::Invoke<tauri::Wry>) -> bool + Send + Sync + 'static {
    tauri::generate_handler![
        app_info, diagnostics, recent_errors, open_external, save_text_via_dialog,
        settings_get, settings_update, first_launch_complete,
        todos_list, todo_detail, todo_create, todo_quick_add, todo_quick_preview, todo_update, todo_set_status, todo_postpone, todo_delete, todo_overview, todo_snooze, schedule_jobs, command_center, focus_status, focus_start, focus_stop, recap_get, recap_dismiss,
        #[cfg(feature = "e2e")] e2e_recap_since,
        vault_pick_files, vault_check, vault_import, vault_list, vault_search, vault_reader, vault_reindex, vault_cancel, vault_move, vault_remove, vault_check_changes, vault_conversation_sources,
        #[cfg(feature = "e2e")] e2e_vault_allow,
        desktop_status, notifications_list, notifications_mark_read, notifications_clear, notification_test, window_hide, workspace_pick, workspace_use_default, workspace_add_sample, workspace_browse, workspace_preview, workspace_reveal,
        provider_templates, providers_list, provider_add, provider_update, provider_delete, provider_set_key, provider_clear_key, provider_test,
        integrations_list, integration_set_key, integration_clear_key, integration_set_enabled, integration_test,
        tools_list, tool_set_enabled,
        conversations_list, conversation_create, conversation_messages, conversation_rename, conversation_archive,
        conversation_move, conversation_delete, conversations_search, conversation_export,
        chat_send, chat_cancel,
        approvals_pending, approval_decide,
        tasks_list, task_detail, task_cancel, task_dismiss, task_retry_step, task_reconcile_step, task_resolve_step, emergency_stop, active_turns,
        memories_list, memory_create, memory_update, memory_delete, memory_delete_all, memory_search, memory_export,
        memory_confirm, memory_mark_outdated, memory_restore, memory_replace, memory_history, memory_similar,
        trust_overview, trust_timeline, trust_export, trust_clear,
        specialists_overview, specialist_set_enabled, specialist_mission_start, specialist_mission_get, specialist_mission_cancel,
        projects_list, project_create, project_update, project_delete, project_export,
        project_overview, project_summaries, project_set_brief, project_item_add, project_item_update, project_item_delete, orbit_set_project,
        file_share_pick, grants_list, grant_revoke,
        usage_summary, map_graph,
        export_all, backup_create, backup_inspect, backup_restore_confirm, credentials_remove_all,
        pricing_schedule,
        forge_projects, forge_project_pick, forge_project_update, forge_project_remove, forge_tree, forge_read_file,
        forge_session_create, forge_sessions, forge_set_discipline, forge_run, forge_run_cancel, forge_runs,
        forge_git_status, forge_git_diff, forge_git_log, forge_git_commit, forge_git_branch,
        forge_changes, forge_change_diff, forge_revert,
        siblings_list, sibling_pair, sibling_refresh, sibling_revoke, sibling_forget,
        missions_list, mission_detail, mission_create, mission_update, mission_transition, mission_send,
        mission_message, mission_accept, mission_cancel, mission_sync, mission_note,
        voice_status, voice_install, voice_install_cancel, voice_remove, voice_verify,
        workshop_layout, workshop_layout_save, workshop_asset, workshop_document, workshop_hand_model_status, workshop_hand_model_install, workshop_hand_model_remove, workshop_hand_model_bytes,
        orb_set_state, orb_open_main, orb_hide, orb_drag_end,
        presence_status, presence_event, presence_set_private, presence_history,
        wake_status, wake_feed, wake_outcome, wake_reset_stats,
        voice_synthesize, voice_stop_speech, voice_transcribe, voice_cancel_transcription, voice_benchmark,
        orbit_sessions, orbit_create, orbit_get, orbit_apply, orbit_propose, orbit_run_todo, orbit_delete,
    ]
}

fn io(e: impl std::fmt::Display) -> AtlasError {
    AtlasError::Io(e.to_string())
}

// ---------------- native dialogs (run off the main thread) ----------------

async fn pick_folder(app: &AppHandle, title: &str) -> R<Option<PathBuf>> {
    let app = app.clone();
    let title = title.to_string();
    let picked = tauri::async_runtime::spawn_blocking(move || app.dialog().file().set_title(title).blocking_pick_folder())
        .await
        .map_err(io)?;
    picked.map(|p| p.into_path().map_err(io)).transpose()
}

async fn pick_file(app: &AppHandle, title: &str, filter: Option<(&str, Vec<String>)>) -> R<Option<PathBuf>> {
    let app = app.clone();
    let title = title.to_string();
    let filter = filter.map(|(n, e)| (n.to_string(), e));
    let picked = tauri::async_runtime::spawn_blocking(move || {
        let mut d = app.dialog().file().set_title(title);
        if let Some((name, exts)) = &filter {
            let refs: Vec<&str> = exts.iter().map(String::as_str).collect();
            d = d.add_filter(name, &refs);
        }
        d.blocking_pick_file()
    })
    .await
    .map_err(io)?;
    picked.map(|p| p.into_path().map_err(io)).transpose()
}

async fn save_file(app: &AppHandle, title: &str, suggested: &str, ext: &str) -> R<Option<PathBuf>> {
    let app = app.clone();
    let (title, suggested, ext) = (title.to_string(), suggested.to_string(), ext.to_string());
    let picked = tauri::async_runtime::spawn_blocking(move || {
        app.dialog().file().set_title(title).set_file_name(suggested).add_filter(ext.to_uppercase(), &[ext.as_str()]).blocking_save_file()
    })
    .await
    .map_err(io)?;
    picked.map(|p| p.into_path().map_err(io)).transpose()
}

fn sanitize_file_name(name: &str) -> String {
    let s: String = name.chars().map(|c| if c.is_alphanumeric() || " -_.".contains(c) { c } else { '-' }).take(80).collect();
    if s.trim().is_empty() { "atlas-export".into() } else { s }
}

// ---------------- app ----------------

#[derive(Serialize)]
pub struct AppInfo {
    name: &'static str,
    version: String,
    os: &'static str,
    arch: &'static str,
    data_dir: Option<String>,
    credential_backend: &'static str,
    e2e_build: bool,
}

#[tauri::command]
fn app_info(state: State<'_, AppState>) -> AppInfo {
    let a = &state.atlas;
    AppInfo {
        name: "ATLAS Co-Pilot",
        version: a.version.clone(),
        os: std::env::consts::OS,
        arch: std::env::consts::ARCH,
        data_dir: a.data_dir.as_ref().map(|p| p.to_string_lossy().to_string()),
        credential_backend: a.secrets.backend(),
        e2e_build: cfg!(feature = "e2e"),
    }
}

#[tauri::command]
async fn diagnostics(state: State<'_, AppState>) -> R<Value> {
    Ok(state.atlas.diagnostics_report().await)
}

#[tauri::command]
fn recent_errors(state: State<'_, AppState>, limit: Option<u32>) -> R<Vec<atlas_core::audit::AuditEvent>> {
    state.atlas.recent_errors(limit.unwrap_or(30).min(200))
}

/// Open an http(s) link in the system browser. Only called from an explicit user click.
#[tauri::command]
fn open_external(app: AppHandle, url: String) -> R<()> {
    let parsed = tauri::Url::parse(&url).map_err(|_| AtlasError::Validation("invalid URL".into()))?;
    if !matches!(parsed.scheme(), "https" | "http") {
        return Err(AtlasError::PermissionDenied("only web links can be opened".into()));
    }
    app.opener().open_url(parsed.as_str(), None::<&str>).map_err(io)
}

/// Write text the user is looking at (e.g. a diagnostics preview) to a file they choose.
#[tauri::command]
async fn save_text_via_dialog(app: AppHandle, suggested_name: String, extension: String, content: String) -> R<Option<String>> {
    if !matches!(extension.as_str(), "json" | "md" | "txt" | "csv") {
        return Err(AtlasError::Validation("unsupported extension".into()));
    }
    if content.len() > 50 * 1024 * 1024 {
        return Err(AtlasError::Validation("content too large".into()));
    }
    let content = atlas_core::redact::redact(&content);
    match save_file(&app, "Save", &sanitize_file_name(&suggested_name), &extension).await? {
        Some(p) => {
            std::fs::write(&p, content)?;
            Ok(Some(p.to_string_lossy().to_string()))
        }
        None => Ok(None),
    }
}

// ---------------- settings & workspace ----------------

#[tauri::command]
fn settings_get(state: State<'_, AppState>) -> R<Settings> {
    state.atlas.settings()
}

#[tauri::command]
fn settings_update(app: AppHandle, state: State<'_, AppState>, settings: Settings) -> R<Settings> {
    // The workspace may only change through the folder picker or the default-folder command.
    let current = state.atlas.settings()?;
    if settings.workspace_dir != current.workspace_dir {
        return Err(AtlasError::PermissionDenied("change the workspace folder with the folder picker".into()));
    }
    let saved = state.atlas.update_settings(settings)?;
    // The tray and the global shortcut follow the saved settings at once.
    if let Some(p) = app.try_state::<crate::presence::Presence>() {
        p.apply(&app, &saved.desktop, &saved.presence);
    }
    // The floating orb follows its setting at once too.
    crate::orb::sync_detached(&app, &saved.workshop);
    Ok(saved)
}

// ----- the owner's tasks (to-dos) -----

#[tauri::command]
fn todos_list(state: State<'_, AppState>, filter: atlas_core::todos::Filter) -> R<Vec<atlas_core::todos::Todo>> {
    state.atlas.todos_list(&filter)
}

#[tauri::command]
fn todo_detail(state: State<'_, AppState>, id: String) -> R<Value> {
    state.atlas.todo_detail(&id)
}

#[tauri::command]
fn todo_create(state: State<'_, AppState>, task: atlas_core::todos::NewTodo) -> R<atlas_core::todos::Todo> {
    // From the window a task is always the owner's own.
    state.atlas.todo_create(atlas_core::todos::NewTodo { source: Some("user".into()), conversation_id: None, ..task })
}

#[tauri::command]
fn todo_quick_add(state: State<'_, AppState>, line: String, project_id: Option<String>) -> R<atlas_core::todos::Todo> {
    state.atlas.todo_quick_add(&line, project_id)
}

#[tauri::command]
fn todo_quick_preview(state: State<'_, AppState>, line: String) -> R<Value> {
    Ok(state.atlas.todo_quick_preview(&line))
}

#[tauri::command]
fn todo_update(state: State<'_, AppState>, id: String, patch: atlas_core::todos::TodoPatch) -> R<atlas_core::todos::Todo> {
    state.atlas.todo_update(&id, patch)
}

#[tauri::command]
fn todo_set_status(state: State<'_, AppState>, id: String, status: String) -> R<atlas_core::todos::Todo> {
    state.atlas.todo_set_status(&id, &status)
}

#[tauri::command]
fn todo_postpone(state: State<'_, AppState>, id: String, days: i64) -> R<atlas_core::todos::Todo> {
    state.atlas.todo_postpone(&id, days)
}

#[tauri::command]
fn todo_delete(state: State<'_, AppState>, id: String) -> R<usize> {
    state.atlas.todo_delete(&id)
}

#[tauri::command]
fn todo_overview(state: State<'_, AppState>) -> R<Value> {
    state.atlas.todo_overview()
}

#[tauri::command]
fn todo_snooze(state: State<'_, AppState>, id: String, minutes: i64) -> R<atlas_core::todos::Todo> {
    state.atlas.todo_snooze(&id, minutes)
}

/// Scheduled jobs (upcoming and recent) and whether everything proactive is paused.
#[tauri::command]
fn schedule_jobs(state: State<'_, AppState>, limit: Option<u32>) -> R<Value> {
    state.atlas.scheduler_jobs(limit.unwrap_or(100))
}

/// The Command Center: today's priorities and the briefing, from real data only.
#[tauri::command]
fn command_center(state: State<'_, AppState>) -> R<Value> {
    state.atlas.command_center()
}

/// Focus Mode: the running session (if any) and recent ones.
#[tauri::command]
fn focus_status(state: State<'_, AppState>) -> R<Value> {
    state.atlas.focus_status()
}

#[tauri::command]
fn focus_start(state: State<'_, AppState>, minutes: u32, todo_id: Option<String>, label: Option<String>) -> R<atlas_core::focus::FocusSession> {
    state.atlas.focus_start(minutes, todo_id.as_deref(), label.as_deref().unwrap_or(""))
}

#[tauri::command]
fn focus_stop(state: State<'_, AppState>) -> R<Option<atlas_core::focus::FocusSession>> {
    state.atlas.focus_stop()
}

/// "While you were away", built from what Atlas recorded; `null` when there is nothing to offer.
#[tauri::command]
fn recap_get(state: State<'_, AppState>) -> R<Option<atlas_core::recap::Recap>> {
    state.atlas.recap()
}

/// Automated-test build only: stand in for time away so the recap can be checked in one session.
#[cfg(feature = "e2e")]
#[tauri::command]
fn e2e_recap_since(state: State<'_, AppState>, minutes: i64) -> R<()> {
    state.atlas.recap_begin_minutes_ago(minutes)
}

// ---------------- Knowledge Vault ----------------

/// The native file picker for importing documents. The chosen paths are remembered for this
/// session; `vault_import` accepts only those.
#[tauri::command]
async fn vault_pick_files(app: AppHandle, state: State<'_, AppState>) -> R<Vec<atlas_core::vault::Candidate>> {
    let a = app.clone();
    let picked = tauri::async_runtime::spawn_blocking(move || {
        a.dialog().file().set_title("Import documents into the Knowledge Vault").add_filter("Documents", &["txt", "md", "markdown", "pdf", "docx"]).blocking_pick_files()
    })
    .await
    .map_err(io)?
    .unwrap_or_default();
    let paths: Vec<PathBuf> = picked.into_iter().filter_map(|p| p.into_path().ok()).collect();
    if let Ok(mut set) = state.vault_picked.lock() {
        set.extend(paths.iter().cloned());
    }
    Ok(state.atlas.vault_check(&paths.iter().map(|p| p.display().to_string()).collect::<Vec<_>>()))
}

fn picked_only(state: &State<'_, AppState>, paths: &[String]) -> R<()> {
    let set = state.vault_picked.lock().map_err(|_| AtlasError::Internal("lock".into()))?;
    if paths.iter().all(|p| set.contains(&PathBuf::from(p))) {
        Ok(())
    } else {
        Err(AtlasError::PermissionDenied("documents can only be imported from files chosen in the import dialog".into()))
    }
}

#[tauri::command]
fn vault_check(state: State<'_, AppState>, paths: Vec<String>) -> R<Vec<atlas_core::vault::Candidate>> {
    picked_only(&state, &paths)?;
    Ok(state.atlas.vault_check(&paths))
}

#[derive(Serialize)]
struct ImportResult {
    path: String,
    document: Option<atlas_core::vault::Document>,
    error: Option<String>,
}

#[tauri::command]
fn vault_import(state: State<'_, AppState>, paths: Vec<String>, project_id: Option<String>) -> R<Vec<ImportResult>> {
    picked_only(&state, &paths)?;
    let r = state.atlas.vault_import(&paths, project_id.as_deref());
    Ok(paths
        .into_iter()
        .zip(r)
        .map(|(path, x)| match x {
            Ok(d) => ImportResult { path, document: Some(d), error: None },
            Err(e) => ImportResult { path, document: None, error: Some(e) },
        })
        .collect())
}

#[tauri::command]
fn vault_list(state: State<'_, AppState>, filter: Option<atlas_core::vault::ListFilter>) -> R<Value> {
    state.atlas.vault_list(&filter.unwrap_or_default())
}

#[tauri::command]
fn vault_search(state: State<'_, AppState>, query: String, library: Option<atlas_core::vault::Library>, document_id: Option<String>, kinds: Option<Vec<String>>, limit: Option<u32>) -> R<Vec<atlas_core::vault::Hit>> {
    state.atlas.vault_search(&query, &library.unwrap_or(atlas_core::vault::Library::All), document_id.as_deref(), &kinds.unwrap_or_default(), limit.unwrap_or(30))
}

#[tauri::command]
fn vault_reader(state: State<'_, AppState>, id: String) -> R<Value> {
    state.atlas.vault_reader(&id)
}

#[tauri::command]
fn vault_reindex(state: State<'_, AppState>, id: String) -> R<atlas_core::vault::Document> {
    state.atlas.vault_reindex(&id)
}

#[tauri::command]
fn vault_cancel(state: State<'_, AppState>, id: String) -> R<bool> {
    state.atlas.vault_cancel(&id)
}

#[tauri::command]
fn vault_move(state: State<'_, AppState>, id: String, project_id: Option<String>) -> R<atlas_core::vault::Document> {
    state.atlas.vault_move(&id, project_id.as_deref())
}

#[tauri::command]
fn vault_remove(state: State<'_, AppState>, id: String) -> R<atlas_core::vault::Document> {
    state.atlas.vault_remove(&id)
}

#[tauri::command]
fn vault_check_changes(state: State<'_, AppState>) -> R<u32> {
    state.atlas.vault_check_changes()
}

#[tauri::command]
fn vault_conversation_sources(state: State<'_, AppState>, conversation_id: String) -> R<Value> {
    Ok(json!(state.atlas.vault_conversation_sources(&conversation_id)?))
}

/// Automated-test build only: stand in for the native file picker (WebDriver cannot operate it).
#[cfg(feature = "e2e")]
#[tauri::command]
fn e2e_vault_allow(state: State<'_, AppState>, paths: Vec<String>) -> R<()> {
    if let Ok(mut set) = state.vault_picked.lock() {
        set.extend(paths.into_iter().map(PathBuf::from));
    }
    Ok(())
}

#[tauri::command]
fn recap_dismiss(state: State<'_, AppState>) -> R<()> {
    state.atlas.recap_dismiss()
}

// ----- Presence: the voice lifecycle (owned by the core) -----

#[tauri::command]
fn presence_status(state: State<'_, AppState>) -> R<atlas_core::presence::PresenceSnapshot> {
    state.atlas.presence_status()
}

/// A voice event from the window. A refusal (Private mode, a stale or impossible event) is an
/// error the window must respect: it may not open the microphone or send what it recorded.
#[tauri::command]
fn presence_event(state: State<'_, AppState>, event: atlas_core::presence::PresenceEvent) -> R<atlas_core::presence::PresenceSnapshot> {
    state.atlas.presence_event(&event)
}

#[tauri::command]
fn presence_set_private(app: AppHandle, state: State<'_, AppState>, on: bool) -> R<atlas_core::presence::PresenceSnapshot> {
    let snap = state.atlas.set_private_mode(on)?;
    if let (Some(p), Ok(saved)) = (app.try_state::<crate::presence::Presence>(), state.atlas.settings()) {
        p.apply(&app, &saved.desktop, &saved.presence);
    }
    Ok(snap)
}

/// Recent voice transitions (diagnostics and latency checks; no audio, no text).
#[tauri::command]
fn presence_history(state: State<'_, AppState>) -> R<Vec<atlas_core::presence::Transition>> {
    Ok(state.atlas.presence_history())
}

// ----- the wake word (Presence) -----

#[tauri::command]
fn wake_status(state: State<'_, AppState>) -> R<atlas_core::wake::WakeStatus> {
    state.atlas.wake_status()
}

/// One block of 16 kHz, 16-bit little-endian mono audio, sent raw (like a recording) while the
/// wake word is on. The core refuses it when the wake word is off or Private mode is on; it is
/// analysed in memory and dropped.
#[tauri::command]
async fn wake_feed(state: State<'_, AppState>, request: tauri::ipc::Request<'_>) -> R<atlas_core::wake::WakeFeed> {
    let tauri::ipc::InvokeBody::Raw(bytes) = request.body() else {
        return Err(AtlasError::Validation("wake-word audio must be sent as raw audio".into()));
    };
    let rate = request
        .headers()
        .get("x-sample-rate")
        .and_then(|v| v.to_str().ok())
        .and_then(|v| v.parse::<u32>().ok())
        .ok_or_else(|| AtlasError::Validation("the audio's sample rate is missing".into()))?;
    let atlas = state.atlas.clone();
    let bytes = bytes.clone();
    // The first block loads the model; every block runs the spotter. Neither may block the IPC thread.
    tauri::async_runtime::spawn_blocking(move || atlas.wake_feed(&bytes, rate))
        .await
        .map_err(|e| AtlasError::Internal(format!("the wake-word check stopped: {e}")))?
}

/// What followed a wake: a request (`true`) or silence (`false`, counted as a likely false wake).
#[tauri::command]
fn wake_outcome(state: State<'_, AppState>, request: bool) {
    state.atlas.wake_outcome(request)
}

#[tauri::command]
fn wake_reset_stats(state: State<'_, AppState>) -> R<atlas_core::wake::WakeStatus> {
    state.atlas.wake_reset_stats()
}

/// What the desktop presence is actually doing right now (tray shown, shortcut registered or why not).
#[tauri::command]
fn desktop_status(app: AppHandle) -> R<crate::presence::DesktopStatus> {
    app.try_state::<crate::presence::Presence>().map(|p| p.status()).ok_or_else(|| AtlasError::Internal("desktop presence is not running".into()))
}

#[derive(serde::Serialize)]
struct NotificationList {
    items: Vec<atlas_core::desktop::Notification>,
    unread: u32,
}

#[tauri::command]
fn notifications_list(state: State<'_, AppState>, limit: Option<u32>) -> R<NotificationList> {
    Ok(NotificationList { items: state.atlas.notifications.list(limit.unwrap_or(50))?, unread: state.atlas.notifications.unread()? })
}

/// Mark one notification read, everything about one target, or (with neither) all of them.
#[tauri::command]
fn notifications_mark_read(state: State<'_, AppState>, id: Option<String>, target: Option<String>) -> R<()> {
    match target {
        Some(t) => state.atlas.notifications.mark_target_read(&t),
        None => state.atlas.notifications.mark_read(id.as_deref()),
    }
}

#[tauri::command]
fn notifications_clear(state: State<'_, AppState>) -> R<()> {
    state.atlas.notifications.clear()
}

#[tauri::command]
fn notification_test(state: State<'_, AppState>) -> R<atlas_core::desktop::Notification> {
    state.atlas.notification_test()
}

/// Hide the window to the tray. Refused when there is no tray icon to come back from.
#[tauri::command]
fn window_hide(app: AppHandle) -> R<()> {
    let visible = app.try_state::<crate::presence::Presence>().is_some_and(|p| p.status().tray_visible);
    if !visible {
        return Err(AtlasError::Validation("the tray icon is off, so Atlas cannot be hidden there".into()));
    }
    if let Some(w) = app.get_webview_window("main") {
        w.hide().map_err(io)?;
    }
    Ok(())
}

#[tauri::command]
fn first_launch_complete(state: State<'_, AppState>) -> R<Settings> {
    state.atlas.complete_first_launch()
}

#[tauri::command]
async fn workspace_pick(app: AppHandle, state: State<'_, AppState>) -> R<Option<Settings>> {
    match pick_folder(&app, "Choose the Atlas workspace folder").await? {
        Some(dir) => Ok(Some(state.atlas.ensure_workspace(&dir)?)),
        None => Ok(None),
    }
}

#[tauri::command]
fn workspace_use_default(app: AppHandle, state: State<'_, AppState>) -> R<Settings> {
    use tauri::Manager;
    let base = app.path().document_dir().or_else(|_| app.path().home_dir()).map_err(io)?;
    state.atlas.ensure_workspace(&base.join("Atlas Workspace"))
}

const SAMPLE_NAME: &str = "Atlas Sample (demo data)/household-budget-DEMO.csv";
const SAMPLE_CSV: &str = "category,month,planned,actual,note\nGroceries,October,450,472.18,DEMO DATA - not real\nUtilities,October,180,166.40,DEMO DATA - not real\nTransport,October,120,138.75,DEMO DATA - not real\nDining out,October,90,61.20,DEMO DATA - not real\nGifts,October,60,84.99,DEMO DATA - not real\nSavings,October,300,300.00,DEMO DATA - not real\n";

/// Add a clearly labelled demonstration file to the workspace (never overwrites).
#[tauri::command]
fn workspace_add_sample(state: State<'_, AppState>) -> R<String> {
    let root = workspace_root(&state)?;
    let target = atlas_core::workspace::resolve_new(&root, SAMPLE_NAME)?;
    atlas_core::workspace::write_new_file(&target, SAMPLE_CSV)?;
    Ok(SAMPLE_NAME.to_string())
}

fn workspace_root(state: &State<'_, AppState>) -> R<PathBuf> {
    state
        .atlas
        .settings()?
        .workspace_dir
        .map(PathBuf::from)
        .ok_or_else(|| AtlasError::Validation("no workspace folder is configured".into()))
}

#[derive(Serialize)]
struct Entry {
    name: String,
    path: String,
    kind: &'static str,
    bytes: Option<u64>,
    modified: Option<String>,
}

#[tauri::command]
fn workspace_browse(state: State<'_, AppState>, path: Option<String>) -> R<Value> {
    let root = workspace_root(&state)?;
    let dir = atlas_core::workspace::resolve_existing(&root, path.as_deref().unwrap_or("."))?;
    let mut entries = Vec::new();
    for e in std::fs::read_dir(&dir)?.flatten() {
        let name = e.file_name().to_string_lossy().to_string();
        if name.starts_with('.') || e.file_type().map(|t| t.is_symlink()).unwrap_or(true) {
            continue;
        }
        let Ok(meta) = e.metadata() else { continue };
        let rel = atlas_core::workspace::relative_display(&root, &e.path());
        entries.push(Entry {
            name,
            path: rel,
            kind: if meta.is_dir() { "dir" } else { "file" },
            bytes: meta.is_file().then_some(meta.len()),
            modified: meta.modified().ok().map(chrono_like),
        });
        if entries.len() >= 2000 {
            break;
        }
    }
    entries.sort_by_key(|a| (a.kind != "dir", a.name.to_lowercase()));
    Ok(json!({"root": root.to_string_lossy(), "path": atlas_core::workspace::relative_display(&root, &dir), "entries": entries}))
}

fn chrono_like(t: std::time::SystemTime) -> String {
    let secs = t.duration_since(std::time::UNIX_EPOCH).map(|d| d.as_secs()).unwrap_or(0);
    secs.to_string()
}

#[tauri::command]
fn workspace_preview(state: State<'_, AppState>, path: String) -> R<Value> {
    let root = workspace_root(&state)?;
    let p = atlas_core::workspace::resolve_existing(&root, &path)?;
    match atlas_core::tools::builtin::files::read_text(&p) {
        Ok((content, bytes, truncated)) => Ok(json!({"path": path, "content": content, "bytes": bytes, "truncated": truncated})),
        Err(e) => Ok(json!({"path": path, "error": e.message, "code": e.code})),
    }
}

// ---------------- Spatial Workshop (read-only previews and presentation state) ----------------

#[tauri::command]
fn workshop_layout(state: State<'_, AppState>, scope: String) -> R<atlas_core::workshop::Layout> {
    state.atlas.workshop_layout(&scope)
}

#[tauri::command]
fn workshop_layout_save(state: State<'_, AppState>, layout: atlas_core::workshop::Layout) -> R<atlas_core::workshop::Layout> {
    state.atlas.workshop_save_layout(layout)
}

/// An image or 3D model inside the workspace, as raw bytes (binary response). Read-only.
#[tauri::command]
fn workshop_asset(state: State<'_, AppState>, path: String) -> R<tauri::ipc::Response> {
    let root = workspace_root(&state)?;
    let (bytes, _mime) = atlas_core::workshop::read_asset(&root, &path)?;
    Ok(tauri::ipc::Response::new(bytes))
}

/// The text of a PDF or Word document inside the workspace. Read-only.
#[tauri::command]
async fn workshop_document(state: State<'_, AppState>, path: String) -> R<atlas_core::workshop::DocumentPreview> {
    let root = workspace_root(&state)?;
    tauri::async_runtime::spawn_blocking(move || atlas_core::workshop::preview_document(&root, &path)).await.map_err(|e| AtlasError::Internal(e.to_string()))?
}

#[tauri::command]
fn workshop_hand_model_status(state: State<'_, AppState>) -> R<atlas_core::workshop::HandModelStatus> {
    state.atlas.workshop_hand_model_status()
}

#[tauri::command]
async fn workshop_hand_model_install(state: State<'_, AppState>, on_progress: Channel<atlas_core::voice::download::Progress>) -> R<atlas_core::workshop::HandModelStatus> {
    let atlas = state.atlas.clone();
    atlas
        .workshop_hand_model_install(&mut |p| {
            let _ = on_progress.send(p);
        })
        .await
}

#[tauri::command]
fn workshop_hand_model_remove(state: State<'_, AppState>) -> R<atlas_core::workshop::HandModelStatus> {
    state.atlas.workshop_hand_model_remove()
}

/// The verified model bytes, for MediaPipe in the webview (binary response).
#[tauri::command]
fn workshop_hand_model_bytes(state: State<'_, AppState>) -> R<tauri::ipc::Response> {
    Ok(tauri::ipc::Response::new(state.atlas.workshop_hand_model_bytes()?))
}

// ----- the floating orb: a view that can only open ATLAS, hide itself and remember its place -----

#[tauri::command]
fn orb_set_state(app: AppHandle, state: crate::orb::OrbState) -> R<()> {
    crate::orb::relay(&app, state.validated()?);
    Ok(())
}

#[tauri::command]
fn orb_open_main(app: AppHandle) {
    crate::presence::summon(&app, false);
}

/// Hide the orb and remember that choice (Settings → Workshop turns it back on).
#[tauri::command]
fn orb_hide(app: AppHandle, state: State<'_, AppState>) -> R<()> {
    let mut s = state.atlas.settings()?;
    s.workshop.orb_enabled = false;
    let saved = state.atlas.update_settings(s)?;
    crate::orb::sync_detached(&app, &saved.workshop);
    Ok(())
}

/// Remember where the owner dropped the orb.
#[tauri::command]
fn orb_drag_end(app: AppHandle, state: State<'_, AppState>) -> R<()> {
    if let Some(p) = crate::orb::position(&app) {
        let mut s = state.atlas.settings()?;
        if s.workshop.orb_position != Some(p) {
            s.workshop.orb_position = Some(p);
            state.atlas.update_settings(s)?;
        }
    }
    Ok(())
}

#[tauri::command]
fn workspace_reveal(app: AppHandle, state: State<'_, AppState>, path: Option<String>) -> R<()> {
    let root = workspace_root(&state)?;
    let p = atlas_core::workspace::resolve_existing(&root, path.as_deref().unwrap_or("."))?;
    app.opener().reveal_item_in_dir(p).map_err(io)
}

// ---------------- providers ----------------

#[tauri::command]
fn provider_templates(state: State<'_, AppState>) -> Vec<atlas_core::ai::catalog::ProviderTemplate> {
    state.atlas.provider_templates()
}

#[tauri::command]
fn providers_list(state: State<'_, AppState>) -> R<Vec<atlas_core::providers::ProviderConfig>> {
    state.atlas.providers()
}

#[derive(Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct NewProvider {
    kind: ProviderKind,
    label: String,
    base_url: String,
    default_model: Option<String>,
}

#[tauri::command]
fn provider_add(state: State<'_, AppState>, provider: NewProvider) -> R<atlas_core::providers::ProviderConfig> {
    if provider.kind == ProviderKind::Mock {
        return Err(AtlasError::Validation("unknown provider kind".into()));
    }
    state.atlas.add_provider(provider.kind, &provider.label, &provider.base_url, provider.default_model.as_deref())
}

#[tauri::command]
fn provider_update(state: State<'_, AppState>, id: String, label: String, base_url: String, default_model: Option<String>, enabled: bool) -> R<atlas_core::providers::ProviderConfig> {
    state.atlas.update_provider(&id, &label, &base_url, default_model.as_deref(), enabled)
}

#[tauri::command]
fn provider_delete(state: State<'_, AppState>, id: String) -> R<()> {
    state.atlas.delete_provider(&id)
}

/// The key travels UI → core once, is stored in the OS credential store, and is never returned.
#[tauri::command]
fn provider_set_key(state: State<'_, AppState>, id: String, key: String) -> R<atlas_core::providers::ProviderConfig> {
    state.atlas.set_provider_key(&id, &key)
}

#[tauri::command]
fn provider_clear_key(state: State<'_, AppState>, id: String) -> R<atlas_core::providers::ProviderConfig> {
    state.atlas.clear_provider_key(&id)
}

#[tauri::command]
async fn provider_test(state: State<'_, AppState>, id: String) -> R<atlas_core::app::ProviderTestResult> {
    state.atlas.test_provider(&id).await
}

// ---------------- integrations & tools ----------------

#[tauri::command]
fn integrations_list(state: State<'_, AppState>) -> R<Vec<atlas_core::integrations::Integration>> {
    state.atlas.integrations()
}
#[tauri::command]
fn integration_set_key(state: State<'_, AppState>, id: String, key: String) -> R<atlas_core::integrations::Integration> {
    state.atlas.set_integration_key(&id, &key)
}
#[tauri::command]
fn integration_clear_key(state: State<'_, AppState>, id: String) -> R<atlas_core::integrations::Integration> {
    state.atlas.clear_integration_key(&id)
}
#[tauri::command]
fn integration_set_enabled(state: State<'_, AppState>, id: String, enabled: bool) -> R<atlas_core::integrations::Integration> {
    state.atlas.set_integration_enabled(&id, enabled)
}
#[tauri::command]
async fn integration_test(state: State<'_, AppState>, id: String) -> R<atlas_core::integrations::Integration> {
    state.atlas.test_integration(&id).await
}
#[tauri::command]
fn tools_list(state: State<'_, AppState>) -> R<Vec<atlas_core::tools::registry::ToolInfo>> {
    state.atlas.tools()
}
#[tauri::command]
fn tool_set_enabled(state: State<'_, AppState>, id: String, enabled: bool) -> R<()> {
    state.atlas.set_tool_enabled(&id, enabled)
}

// ---------------- conversations & chat ----------------

#[tauri::command]
fn conversations_list(state: State<'_, AppState>, project_id: Option<String>, include_archived: Option<bool>, limit: Option<u32>, offset: Option<u32>) -> R<Vec<atlas_core::conversations::Conversation>> {
    state.atlas.conversations(project_id.as_deref(), include_archived.unwrap_or(false), limit.unwrap_or(100), offset.unwrap_or(0))
}
#[tauri::command]
fn conversation_create(state: State<'_, AppState>, project_id: Option<String>, title: Option<String>) -> R<atlas_core::conversations::Conversation> {
    state.atlas.create_conversation(project_id.as_deref(), title.as_deref().unwrap_or(""))
}
#[tauri::command]
fn conversation_messages(state: State<'_, AppState>, id: String) -> R<Vec<atlas_core::conversations::StoredMessage>> {
    state.atlas.messages(&id)
}
#[tauri::command]
fn conversation_rename(state: State<'_, AppState>, id: String, title: String) -> R<()> {
    state.atlas.rename_conversation(&id, &title)
}
#[tauri::command]
fn conversation_archive(state: State<'_, AppState>, id: String, archived: bool) -> R<()> {
    state.atlas.archive_conversation(&id, archived)
}
#[tauri::command]
fn conversation_move(state: State<'_, AppState>, id: String, project_id: Option<String>) -> R<()> {
    state.atlas.move_conversation(&id, project_id.as_deref())
}
#[tauri::command]
fn conversation_delete(state: State<'_, AppState>, id: String) -> R<()> {
    state.atlas.delete_conversation(&id)
}
#[tauri::command]
fn conversations_search(state: State<'_, AppState>, query: String) -> R<Vec<atlas_core::conversations::SearchHit>> {
    state.atlas.search_conversations(&query)
}
#[tauri::command]
async fn conversation_export(app: AppHandle, state: State<'_, AppState>, id: String) -> R<Option<String>> {
    let md = state.atlas.conversation_markdown(&id)?;
    let title = atlas_core::conversations::get(&state.atlas.db, &id)?.title;
    match save_file(&app, "Export conversation", &format!("{}.md", sanitize_file_name(&title)), "md").await? {
        Some(p) => {
            std::fs::write(&p, md)?;
            Ok(Some(p.to_string_lossy().to_string()))
        }
        None => Ok(None),
    }
}

/// Run one turn. Streaming events go to `on_event`; the promise resolves when the turn ends.
#[tauri::command]
async fn chat_send(state: State<'_, AppState>, params: TurnParamsIn, on_event: Channel<TurnEvent>) -> R<TurnSummary> {
    let atlas = state.atlas.clone();
    let p = TurnParams { conversation_id: params.conversation_id, text: params.text, provider_id: params.provider_id, model: params.model, budget_override: params.budget_override, mission_id: None, regenerate: params.regenerate, orbit_session: params.orbit_session_id };
    atlas
        .send_message(p, Box::new(move |e| {
            let _ = on_event.send(e);
        }))
        .await
}

#[derive(Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct TurnParamsIn {
    conversation_id: String,
    text: String,
    provider_id: Option<String>,
    model: Option<String>,
    #[serde(default)]
    budget_override: bool,
    #[serde(default)]
    regenerate: bool,
    #[serde(default)]
    orbit_session_id: Option<String>,
}

#[tauri::command]
fn chat_cancel(state: State<'_, AppState>, conversation_id: String) -> bool {
    state.atlas.cancel_conversation(&conversation_id)
}

// ---------------- approvals & tasks ----------------

#[tauri::command]
fn approvals_pending(state: State<'_, AppState>) -> R<Vec<atlas_core::approvals::Approval>> {
    state.atlas.pending_approvals()
}
#[tauri::command]
fn approval_decide(state: State<'_, AppState>, id: String, approve: bool) -> R<()> {
    state.atlas.decide_approval(&id, approve)
}
#[tauri::command]
fn tasks_list(state: State<'_, AppState>, status: Option<String>, limit: Option<u32>) -> R<Vec<atlas_core::tasks::Task>> {
    state.atlas.tasks(status.as_deref(), limit.unwrap_or(100))
}
#[tauri::command]
fn task_detail(state: State<'_, AppState>, id: String) -> R<atlas_core::tasks::TaskDetail> {
    state.atlas.task_detail(&id)
}
#[tauri::command]
fn task_cancel(state: State<'_, AppState>, id: String) -> R<bool> {
    state.atlas.cancel_task(&id)
}
#[tauri::command]
fn task_dismiss(state: State<'_, AppState>, id: String) -> R<()> {
    state.atlas.dismiss_task(&id)
}
#[tauri::command]
async fn task_retry_step(state: State<'_, AppState>, step_id: String) -> R<Value> {
    state.atlas.retry_step(&step_id).await
}
/// Read-only check of a step left uncertain by a restart. Never runs the step.
#[tauri::command]
fn task_reconcile_step(state: State<'_, AppState>, step_id: String) -> R<Value> {
    state.atlas.reconcile_step(&step_id)
}
/// Record the owner's decision on an uncertain step after its check.
#[tauri::command]
fn task_resolve_step(state: State<'_, AppState>, step_id: String, decision: atlas_core::tasks::StepDecision) -> R<Value> {
    state.atlas.resolve_step(&step_id, decision)
}
#[tauri::command]
fn emergency_stop(state: State<'_, AppState>) -> R<usize> {
    state.atlas.emergency_stop()
}
#[tauri::command]
fn active_turns(state: State<'_, AppState>) -> Vec<Value> {
    state.atlas.active_turns()
}

// ---------------- memory & projects ----------------

#[tauri::command]
fn memories_list(state: State<'_, AppState>, scope: Option<String>) -> R<Vec<atlas_core::memory::Memory>> {
    match scope.as_deref() {
        None | Some("all") => state.atlas.memories(None),
        Some("global") => state.atlas.memories(Some(None)),
        Some(project) => state.atlas.memories(Some(Some(project))),
    }
}
#[tauri::command]
fn memory_create(state: State<'_, AppState>, project_id: Option<String>, kind: MemoryKind, content: String, pinned: Option<bool>) -> R<atlas_core::memory::Memory> {
    state.atlas.create_memory(project_id.as_deref(), kind, &content, pinned.unwrap_or(false))
}
#[derive(Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct MemoryPatch {
    content: Option<String>,
    kind: Option<MemoryKind>,
    pinned: Option<bool>,
    /// Present → change scope; null → global.
    #[serde(default, deserialize_with = "double_option")]
    project_id: Option<Option<String>>,
}
/// Distinguishes a missing field (None) from an explicit null (Some(None)).
fn double_option<'de, D, T>(d: D) -> Result<Option<Option<T>>, D::Error>
where
    D: serde::Deserializer<'de>,
    T: Deserialize<'de>,
{
    Option::<T>::deserialize(d).map(Some)
}

#[tauri::command]
fn memory_update(state: State<'_, AppState>, id: String, patch: MemoryPatch) -> R<atlas_core::memory::Memory> {
    let project = patch.project_id.as_ref().map(|o| o.as_deref());
    state.atlas.update_memory(&id, patch.content.as_deref(), patch.kind, patch.pinned, project)
}
#[tauri::command]
fn memory_confirm(state: State<'_, AppState>, id: String) -> R<atlas_core::memory::Memory> {
    state.atlas.confirm_memory(&id)
}

#[tauri::command]
fn memory_mark_outdated(state: State<'_, AppState>, id: String) -> R<atlas_core::memory::Memory> {
    state.atlas.mark_memory_outdated(&id)
}

#[tauri::command]
fn memory_restore(state: State<'_, AppState>, id: String) -> R<atlas_core::memory::Memory> {
    state.atlas.restore_memory(&id)
}

#[tauri::command]
fn memory_replace(state: State<'_, AppState>, id: String, content: String) -> R<atlas_core::memory::Memory> {
    state.atlas.replace_memory(&id, &content)
}

#[tauri::command]
fn memory_history(state: State<'_, AppState>, id: String) -> R<Vec<atlas_core::memory::HistoryEntry>> {
    state.atlas.memory_history(&id)
}

#[tauri::command]
fn memory_similar(state: State<'_, AppState>, content: String, project_id: Option<String>, except: Option<String>) -> R<Vec<atlas_core::memory::Similar>> {
    state.atlas.memory_similar(&content, project_id.as_deref(), except.as_deref())
}

// ---------------- ORBIT (each operation is checked by atlas_core::orbit) ----------------

use atlas_core::orbit;

#[tauri::command]
fn orbit_sessions(state: State<'_, AppState>) -> R<Vec<orbit::SessionRow>> {
    orbit::list(&state.atlas.db)
}

#[tauri::command]
fn orbit_create(state: State<'_, AppState>, title: String, autonomy: String, project_id: Option<String>) -> R<orbit::Session> {
    let mut s = orbit::new_session(&title, &autonomy);
    // A session started from a project lives in it: its conversation carries the project's
    // instructions, memories and records.
    let conv = state.atlas.create_conversation(project_id.as_deref(), &format!("ORBIT \u{b7} {}", s.title))?;
    s.conversation_id = Some(conv.id);
    s.project_id = project_id;
    orbit::log(&mut s, "session.created", &title);
    orbit::save(&state.atlas.db, &mut s)?;
    Ok(s)
}

#[tauri::command]
fn orbit_get(state: State<'_, AppState>, id: String) -> R<orbit::Session> {
    orbit::get(&state.atlas.db, &id)
}

#[derive(Serialize)]
pub struct OrbitResult {
    session: orbit::Session,
    message: String,
}

#[tauri::command]
fn orbit_apply(state: State<'_, AppState>, id: String, action: orbit::Action) -> R<OrbitResult> {
    let mut s = orbit::get(&state.atlas.db, &id)?;
    let message = orbit::apply(&mut s, &action)?;
    orbit::save(&state.atlas.db, &mut s)?;
    Ok(OrbitResult { session: s, message })
}

/// After an ORBIT turn: read Atlas's last reply in the session's conversation (from storage, not from
/// the UI) and record a plan it contains as a new draft version authored by Atlas.
#[tauri::command]
fn orbit_propose(state: State<'_, AppState>, id: String) -> R<OrbitResult> {
    let mut s = orbit::get(&state.atlas.db, &id)?;
    let conv = s.conversation_id.clone().ok_or_else(|| AtlasError::NotFound("session conversation".into()))?;
    let rows = atlas_core::conversations::messages(&state.atlas.db, &conv)?;
    let reply = rows.iter().rev().find(|m| m.role == "assistant" && !m.content.trim().is_empty()).map(|m| m.content.clone()).unwrap_or_default();
    let message = match orbit::extract_plan(&reply) {
        Some(p) if !p.tasks.is_empty() => {
            let prev = orbit::active_plan(&s);
            let changes = prev.as_ref().map(|old| orbit::compare(old, &p)).unwrap_or_default();
            let v = orbit::add_version(&mut s, p, "atlas", if prev.is_some() { "Revised in conversation" } else { "Proposed in conversation" });
            orbit::save(&state.atlas.db, &mut s)?;
            if changes.is_empty() { format!("Plan version {v} is a draft. Change anything, then approve it.") } else { format!("Plan updated to version {v}: {}", changes.into_iter().take(6).collect::<Vec<_>>().join("; ")) }
        }
        _ => String::new(),
    };
    Ok(OrbitResult { session: s, message })
}

/// Run a "todo" step: it creates one task in Tasks with the step's title, then records the step done.
#[tauri::command]
fn orbit_run_todo(state: State<'_, AppState>, id: String, node: String) -> R<OrbitResult> {
    let mut s = orbit::get(&state.atlas.db, &id)?;
    let n = s.workflow.as_ref().and_then(|w| w.nodes.iter().find(|x| x.id == node)).cloned().ok_or_else(|| AtlasError::NotFound("workflow step".into()))?;
    if n.operation != "todo" || n.status != "running" {
        return Err(AtlasError::Conflict("this step is not a running task step".into()));
    }
    let todo = state.atlas.todo_create(atlas_core::todos::NewTodo { title: n.title.clone(), notes: n.detail.clone(), source: Some("atlas".into()), conversation_id: s.conversation_id.clone(), ..Default::default() })?;
    orbit::apply(&mut s, &orbit::Action::StepFinished { node, ok: true, output: format!("Added to Tasks: {}", todo.title), error: String::new() })?;
    orbit::save(&state.atlas.db, &mut s)?;
    Ok(OrbitResult { session: s, message: "Added to Tasks.".into() })
}

#[tauri::command]
fn orbit_delete(state: State<'_, AppState>, id: String) -> R<bool> {
    orbit::delete(&state.atlas.db, &id)
}

// ---------------- Specialists ----------------

#[tauri::command]
fn specialists_overview(state: State<'_, AppState>) -> R<Value> {
    state.atlas.specialists_overview()
}

#[tauri::command]
fn specialist_set_enabled(state: State<'_, AppState>, id: String, enabled: bool) -> R<()> {
    state.atlas.specialist_set_enabled(&id, enabled)
}

/// Start a mission (runs in the background; progress arrives through the "specialists" topic).
#[tauri::command]
async fn specialist_mission_start(state: State<'_, AppState>, objective: String, specialists: Vec<String>, project_id: Option<String>, forge_project_id: Option<String>) -> R<atlas_core::specialists::Mission> {
    state.atlas.start_mission(atlas_core::specialists::NewMission {
        objective: &objective,
        workflow: specialists,
        origin: "user",
        conversation_id: None,
        project_id: project_id.as_deref(),
        forge_project_id: forge_project_id.as_deref(),
    })
}

#[tauri::command]
fn specialist_mission_get(state: State<'_, AppState>, id: String) -> R<atlas_core::specialists::Mission> {
    state.atlas.mission(&id)
}

#[tauri::command]
fn specialist_mission_cancel(state: State<'_, AppState>, id: String) -> R<bool> {
    state.atlas.cancel_mission(&id)
}

// ---------------- Trust Center (read-only views; changes go through the ordinary commands) ----------------

#[tauri::command]
fn trust_overview(state: State<'_, AppState>) -> R<Value> {
    state.atlas.trust_overview()
}

#[tauri::command]
fn trust_timeline(state: State<'_, AppState>, filter: Option<atlas_core::audit::PageFilter>) -> R<Vec<atlas_core::audit::AuditEvent>> {
    state.atlas.trust_timeline(&filter.unwrap_or_default())
}

/// Export the activity record (content-free) to a file the owner chooses.
#[tauri::command]
async fn trust_export(app: AppHandle, state: State<'_, AppState>, days: Option<u32>) -> R<Option<String>> {
    let json = state.atlas.trust_export(days.unwrap_or(30))?;
    match save_file(&app, "Export Atlas activity", "atlas-activity", "json").await? {
        Some(p) => {
            std::fs::write(&p, json)?;
            Ok(Some(p.to_string_lossy().to_string()))
        }
        None => Ok(None),
    }
}

#[tauri::command]
fn trust_clear(state: State<'_, AppState>, days: u32, confirm: String) -> R<usize> {
    if confirm != "CLEAR" {
        return Err(AtlasError::Validation("type CLEAR to confirm".into()));
    }
    state.atlas.trust_clear(days)
}

#[tauri::command]
fn memory_delete(state: State<'_, AppState>, id: String) -> R<()> {
    state.atlas.delete_memory(&id)
}
#[tauri::command]
fn memory_delete_all(state: State<'_, AppState>, confirm: String) -> R<usize> {
    if confirm != "DELETE" {
        return Err(AtlasError::Validation("confirmation text did not match".into()));
    }
    state.atlas.delete_all_memories()
}
#[tauri::command]
fn memory_search(state: State<'_, AppState>, query: String, project_id: Option<String>) -> R<Vec<atlas_core::memory::Retrieved>> {
    state.atlas.search_memories(&query, project_id.as_deref())
}
#[tauri::command]
async fn memory_export(app: AppHandle, state: State<'_, AppState>) -> R<Option<String>> {
    let data = json!({"format": "atlas-memories", "format_version": 1, "exported_at": atlas_core::storage::now(), "memories": state.atlas.memories(None)?});
    match save_file(&app, "Export memories", "atlas-memories.json", "json").await? {
        Some(p) => {
            std::fs::write(&p, serde_json::to_string_pretty(&data)?)?;
            Ok(Some(p.to_string_lossy().to_string()))
        }
        None => Ok(None),
    }
}
#[tauri::command]
fn projects_list(state: State<'_, AppState>, include_archived: Option<bool>) -> R<Vec<atlas_core::projects::Project>> {
    state.atlas.projects(include_archived.unwrap_or(true))
}
#[tauri::command]
fn project_create(state: State<'_, AppState>, name: String, description: String, instructions: String) -> R<atlas_core::projects::Project> {
    state.atlas.create_project(&name, &description, &instructions)
}
#[tauri::command]
fn project_update(state: State<'_, AppState>, id: String, name: String, description: String, instructions: String, archived: bool) -> R<atlas_core::projects::Project> {
    state.atlas.update_project(&id, &name, &description, &instructions, archived)
}
#[tauri::command]
fn project_overview(state: State<'_, AppState>, id: String) -> R<atlas_core::projects::Overview> {
    state.atlas.project_overview(&id)
}
#[tauri::command]
fn project_summaries(state: State<'_, AppState>, limit: Option<usize>) -> R<Vec<atlas_core::projects::Summary>> {
    state.atlas.project_summaries(limit.unwrap_or(4))
}
#[tauri::command]
fn project_set_brief(state: State<'_, AppState>, id: String, brief: String) -> R<atlas_core::projects::Project> {
    state.atlas.project_set_brief(&id, &brief)
}
#[tauri::command]
fn project_item_add(state: State<'_, AppState>, project_id: String, kind: atlas_core::projects::ItemKind, title: String, body: Option<String>, due_date: Option<String>) -> R<atlas_core::projects::ProjectItem> {
    state.atlas.project_item_add(&project_id, kind, &title, body.as_deref().unwrap_or(""), due_date.as_deref())
}
#[tauri::command]
fn project_item_update(state: State<'_, AppState>, id: String, patch: atlas_core::projects::ItemPatch) -> R<atlas_core::projects::ProjectItem> {
    state.atlas.project_item_update(&id, patch)
}
#[tauri::command]
fn project_item_delete(state: State<'_, AppState>, id: String) -> R<()> {
    state.atlas.project_item_delete(&id)
}
#[tauri::command]
fn orbit_set_project(state: State<'_, AppState>, id: String, project_id: Option<String>) -> R<orbit::Session> {
    state.atlas.orbit_set_project(&id, project_id.as_deref())
}
#[tauri::command]
fn project_delete(state: State<'_, AppState>, id: String) -> R<()> {
    state.atlas.delete_project(&id)
}
#[tauri::command]
async fn project_export(app: AppHandle, state: State<'_, AppState>, id: String) -> R<Option<String>> {
    let a = &state.atlas;
    let p = atlas_core::projects::get(&a.db, &id)?;
    let convs = a.conversations(Some(&id), true, 10_000, 0)?;
    let mut cv = Vec::new();
    for c in convs {
        let msgs: Vec<Value> = a
            .messages(&c.id)?
            .into_iter()
            .filter(|m| m.role == "user" || m.role == "assistant")
            .map(|m| json!({"role": m.role, "content": m.content, "created_at": m.created_at}))
            .collect();
        cv.push(json!({"conversation": c, "messages": msgs}));
    }
    // format_version 2 (ATLAS 1.0) adds the project records and their history.
    let data = json!({
        "format": "atlas-project", "format_version": 2, "project": p,
        "records": atlas_core::projects::items(&a.db, &id)?,
        "record_history": atlas_core::projects::item_events(&a.db, &id, 500)?,
        "memories": a.memories(Some(Some(&id)))?, "conversations": cv
    });
    match save_file(&app, "Export project", &format!("{}.json", sanitize_file_name(&p.name)), "json").await? {
        Some(path) => {
            std::fs::write(&path, serde_json::to_string_pretty(&data)?)?;
            Ok(Some(path.to_string_lossy().to_string()))
        }
        None => Ok(None),
    }
}

// ---------------- files shared outside the workspace ----------------

#[tauri::command]
async fn file_share_pick(app: AppHandle, state: State<'_, AppState>) -> R<Option<atlas_core::grants::Grant>> {
    let exts: Vec<String> = atlas_core::workspace::TEXT_EXTENSIONS.iter().map(|s| s.to_string()).collect();
    match pick_file(&app, "Share a text file with Atlas", Some(("Text files", exts))).await? {
        Some(p) => Ok(Some(state.atlas.add_grant(&p)?)),
        None => Ok(None),
    }
}
#[tauri::command]
fn grants_list(state: State<'_, AppState>) -> R<Vec<atlas_core::grants::Grant>> {
    state.atlas.grants()
}
#[tauri::command]
fn grant_revoke(state: State<'_, AppState>, id: String) -> R<()> {
    state.atlas.revoke_grant(&id)
}

// ---------------- usage, map ----------------

#[tauri::command]
fn usage_summary(state: State<'_, AppState>) -> R<atlas_core::usage::UsageSummary> {
    state.atlas.usage()
}
#[tauri::command]
fn map_graph(state: State<'_, AppState>) -> R<atlas_core::map::Graph> {
    state.atlas.map_graph()
}

// ---------------- export, backup, restore ----------------

#[tauri::command]
async fn export_all(app: AppHandle, state: State<'_, AppState>) -> R<Option<String>> {
    let data = state.atlas.export_json()?;
    match save_file(&app, "Export all data", "atlas-export.json", "json").await? {
        Some(p) => {
            std::fs::write(&p, serde_json::to_string_pretty(&data)?)?;
            Ok(Some(p.to_string_lossy().to_string()))
        }
        None => Ok(None),
    }
}

#[tauri::command]
async fn backup_create(app: AppHandle, state: State<'_, AppState>) -> R<Option<String>> {
    let name = format!("atlas-backup-{}.atlasbak", chrono_date());
    match save_file(&app, "Save backup", &name, "atlasbak").await? {
        Some(p) => {
            if p.exists() {
                std::fs::remove_file(&p)?; // the user confirmed overwrite in the native dialog
            }
            state.atlas.backup_to(&p)?;
            Ok(Some(p.to_string_lossy().to_string()))
        }
        None => Ok(None),
    }
}

fn chrono_date() -> String {
    atlas_core::storage::now().chars().take(10).collect()
}

/// Step 1 of restore: the user picks a file; Atlas validates it and reports what it contains.
#[tauri::command]
async fn backup_inspect(app: AppHandle, state: State<'_, AppState>) -> R<Option<Value>> {
    let Some(p) = pick_file(&app, "Choose a backup to restore", Some(("Atlas backup", vec!["atlasbak".into()]))).await? else {
        return Ok(None);
    };
    let conn = atlas_core::storage::validate_backup(&p)?;
    let count = |t: &str| conn.query_row(&format!("SELECT count(*) FROM {t}"), [], |r| r.get::<_, i64>(0)).unwrap_or(0);
    let info = json!({
        "file": p.file_name().map(|n| n.to_string_lossy().to_string()),
        "schema_version": conn.query_row("PRAGMA user_version", [], |r| r.get::<_, i64>(0)).unwrap_or(0),
        "conversations": count("conversations"),
        "memories": count("memories"),
        "projects": count("projects"),
        "providers": count("providers"),
    });
    *state.pending_restore.lock().map_err(|_| AtlasError::Internal("lock".into()))? = Some(p);
    Ok(Some(info))
}

/// Step 2: replace current data with the inspected backup (after explicit confirmation).
#[tauri::command]
fn backup_restore_confirm(state: State<'_, AppState>) -> R<()> {
    let p = state
        .pending_restore
        .lock()
        .map_err(|_| AtlasError::Internal("lock".into()))?
        .take()
        .ok_or_else(|| AtlasError::Validation("choose a backup first".into()))?;
    state.atlas.restore_from(&p)
}

#[tauri::command]
fn credentials_remove_all(state: State<'_, AppState>, confirm: String) -> R<()> {
    if confirm != "REMOVE" {
        return Err(AtlasError::Validation("confirmation text did not match".into()));
    }
    state.atlas.remove_all_credentials()
}

// ---------------- pricing ----------------

#[tauri::command]
fn pricing_schedule(state: State<'_, AppState>) -> Value {
    state.atlas.pricing_schedule()
}

// ---------------- Atlas Forge ----------------
// Project folders only ever come from the native folder dialog the owner operated. Every other
// Forge path is relative to a registered project and confined by the core.

#[tauri::command]
fn forge_projects(state: State<'_, AppState>) -> R<Vec<atlas_core::forge::ForgeProject>> {
    state.atlas.forge_projects()
}

#[tauri::command]
async fn forge_project_pick(app: AppHandle, state: State<'_, AppState>, test_command: Option<String>) -> R<Option<atlas_core::forge::ForgeProject>> {
    match pick_folder(&app, "Choose a project folder for Atlas Forge").await? {
        Some(dir) => Ok(Some(state.atlas.forge_add_project("", &dir, test_command.as_deref(), None)?)),
        None => Ok(None),
    }
}

#[tauri::command]
fn forge_project_update(state: State<'_, AppState>, id: String, name: String, test_command: Option<String>, build_command: Option<String>) -> R<atlas_core::forge::ForgeProject> {
    state.atlas.forge_update_project(&id, &name, test_command.as_deref(), build_command.as_deref())
}

#[tauri::command]
fn forge_project_remove(state: State<'_, AppState>, id: String) -> R<()> {
    state.atlas.forge_remove_project(&id)
}

#[tauri::command]
fn forge_tree(state: State<'_, AppState>, project_id: String, path: Option<String>, depth: Option<u32>) -> R<Value> {
    state.atlas.forge_tree(&project_id, path.as_deref().unwrap_or("."), depth.unwrap_or(1))
}

#[tauri::command]
fn forge_read_file(state: State<'_, AppState>, project_id: String, path: String) -> R<Value> {
    state.atlas.forge_read_file(&project_id, &path)
}

#[tauri::command]
fn forge_session_create(state: State<'_, AppState>, project_id: String, discipline: atlas_core::forge::Discipline) -> R<atlas_core::conversations::Conversation> {
    state.atlas.forge_create_session(&project_id, discipline)
}

#[tauri::command]
fn forge_sessions(state: State<'_, AppState>, project_id: String) -> R<Vec<atlas_core::conversations::Conversation>> {
    state.atlas.forge_sessions(&project_id)
}

#[tauri::command]
fn forge_set_discipline(state: State<'_, AppState>, conversation_id: String, discipline: atlas_core::forge::Discipline) -> R<atlas_core::conversations::Conversation> {
    state.atlas.forge_set_discipline(&conversation_id, discipline)
}

/// A command the owner typed in the Forge terminal (no shell; time and output limits apply).
#[tauri::command]
async fn forge_run(state: State<'_, AppState>, project_id: String, command: String) -> R<atlas_core::forge::RunRecord> {
    state.atlas.clone().forge_run(&project_id, &command).await
}

#[tauri::command]
fn forge_run_cancel(state: State<'_, AppState>, run_id: String) -> bool {
    state.atlas.forge_cancel_run(&run_id)
}

#[tauri::command]
fn forge_runs(state: State<'_, AppState>, project_id: String) -> R<Vec<atlas_core::forge::RunRecord>> {
    state.atlas.forge_runs(&project_id)
}

#[tauri::command]
async fn forge_git_status(state: State<'_, AppState>, project_id: String) -> R<atlas_core::forge::git::Status> {
    state.atlas.clone().forge_git_status(&project_id).await
}

#[tauri::command]
async fn forge_git_diff(state: State<'_, AppState>, project_id: String, path: Option<String>) -> R<String> {
    state.atlas.clone().forge_git_diff(&project_id, path.as_deref()).await
}

#[tauri::command]
async fn forge_git_log(state: State<'_, AppState>, project_id: String) -> R<Vec<atlas_core::forge::git::Commit>> {
    state.atlas.clone().forge_git_log(&project_id).await
}

#[tauri::command]
async fn forge_git_commit(state: State<'_, AppState>, project_id: String, message: String, paths: Vec<String>) -> R<String> {
    state.atlas.clone().forge_git_commit(&project_id, &message, &paths).await
}

#[tauri::command]
async fn forge_git_branch(state: State<'_, AppState>, project_id: String, name: String) -> R<()> {
    state.atlas.clone().forge_git_branch(&project_id, &name).await
}

#[tauri::command]
fn forge_changes(state: State<'_, AppState>, project_id: String) -> R<Vec<atlas_core::forge::Change>> {
    state.atlas.forge_changes(&project_id)
}

#[tauri::command]
fn forge_change_diff(state: State<'_, AppState>, change_id: String) -> R<String> {
    state.atlas.forge_change_diff(&change_id)
}

#[tauri::command]
fn forge_revert(state: State<'_, AppState>, change_id: String) -> R<atlas_core::forge::Change> {
    state.atlas.forge_revert(&change_id)
}

// ---------------- sibling link & mission ledger ----------------
// The shell only passes typed requests through; pairing, authentication and the mission state
// machine live in the core. Sibling secrets never reach the frontend.

#[tauri::command]
fn siblings_list(state: State<'_, AppState>) -> R<Vec<atlas_core::sibling::Sibling>> {
    state.atlas.siblings()
}

#[tauri::command]
async fn sibling_pair(state: State<'_, AppState>, endpoint: String, code: String) -> R<atlas_core::sibling::Sibling> {
    state.atlas.clone().sibling_pair(&endpoint, &code).await
}

#[tauri::command]
async fn sibling_refresh(state: State<'_, AppState>, id: String) -> R<atlas_core::sibling::Sibling> {
    state.atlas.clone().sibling_refresh(&id).await
}

#[tauri::command]
fn sibling_revoke(state: State<'_, AppState>, id: String) -> R<atlas_core::sibling::Sibling> {
    state.atlas.sibling_revoke(&id)
}

#[tauri::command]
fn sibling_forget(state: State<'_, AppState>, id: String) -> R<()> {
    state.atlas.sibling_forget(&id)
}

#[tauri::command]
fn missions_list(state: State<'_, AppState>) -> R<Vec<atlas_core::sibling::missions::Mission>> {
    state.atlas.missions()
}

#[tauri::command]
fn mission_detail(state: State<'_, AppState>, id: String) -> R<Value> {
    state.atlas.mission_detail(&id)
}

#[derive(Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct MissionIn {
    title: String,
    mode: atlas_core::sibling::missions::Mode,
    objective: String,
    shared_context: String,
    sibling_id: Option<String>,
    forge_project_id: Option<String>,
    conversation_id: Option<String>,
}

#[tauri::command]
fn mission_create(state: State<'_, AppState>, mission: MissionIn) -> R<atlas_core::sibling::missions::Mission> {
    state.atlas.mission_create(atlas_core::sibling::missions::NewMission {
        title: &mission.title,
        mode: mission.mode,
        objective: &mission.objective,
        shared_context: &mission.shared_context,
        sibling_id: mission.sibling_id.as_deref(),
        forge_project_id: mission.forge_project_id.as_deref(),
        conversation_id: mission.conversation_id.as_deref(),
    })
}

#[tauri::command]
fn mission_update(state: State<'_, AppState>, id: String, title: String, objective: String, shared_context: String, sibling_id: Option<String>) -> R<atlas_core::sibling::missions::Mission> {
    state.atlas.mission_update_draft(&id, &title, &objective, &shared_context, sibling_id.as_deref())
}

#[tauri::command]
fn mission_transition(state: State<'_, AppState>, id: String, to: atlas_core::sibling::missions::MissionState) -> R<atlas_core::sibling::missions::Mission> {
    state.atlas.mission_transition(&id, to)
}

/// The owner approved sending the mission's shown payload to the sibling.
#[tauri::command]
async fn mission_send(state: State<'_, AppState>, id: String) -> R<atlas_core::sibling::missions::Mission> {
    state.atlas.clone().mission_send(&id).await
}

#[tauri::command]
async fn mission_message(state: State<'_, AppState>, id: String, text: String) -> R<atlas_core::sibling::missions::Mission> {
    state.atlas.clone().mission_message(&id, &text).await
}

#[tauri::command]
async fn mission_accept(state: State<'_, AppState>, id: String, note: String) -> R<atlas_core::sibling::missions::Mission> {
    state.atlas.clone().mission_accept(&id, &note).await
}

#[tauri::command]
async fn mission_cancel(state: State<'_, AppState>, id: String) -> R<atlas_core::sibling::missions::Mission> {
    state.atlas.clone().mission_cancel(&id).await
}

#[tauri::command]
async fn mission_sync(state: State<'_, AppState>, id: String) -> R<atlas_core::sibling::missions::Mission> {
    state.atlas.clone().mission_sync(&id).await
}

#[tauri::command]
fn mission_note(state: State<'_, AppState>, id: String, text: String) -> R<()> {
    state.atlas.mission_note(&id, &text)
}

// ---------------- voice (local speech; no audio is stored or logged) ----------------

#[tauri::command]
fn voice_status(state: State<'_, AppState>) -> R<atlas_core::voice::VoiceStatus> {
    state.atlas.voice_status()
}

#[tauri::command]
async fn voice_install(state: State<'_, AppState>, id: String, on_progress: Channel<atlas_core::voice::download::Progress>) -> R<atlas_core::voice::VoiceStatus> {
    let atlas = state.atlas.clone();
    atlas
        .voice_install(&id, &mut |p| {
            let _ = on_progress.send(p);
        })
        .await
}

#[tauri::command]
fn voice_install_cancel(state: State<'_, AppState>, id: String) -> bool {
    state.atlas.voice_cancel_install(&id)
}

#[tauri::command]
fn voice_remove(state: State<'_, AppState>, id: String) -> R<atlas_core::voice::VoiceStatus> {
    state.atlas.voice_remove(&id)
}

#[tauri::command]
fn voice_verify(state: State<'_, AppState>, id: String) -> R<Vec<String>> {
    state.atlas.voice_verify(&id)
}

/// Returns a WAV file's bytes (binary response, not JSON).
#[tauri::command]
async fn voice_synthesize(state: State<'_, AppState>, text: String, speed: Option<f32>) -> R<tauri::ipc::Response> {
    let atlas = state.atlas.clone();
    let wav = atlas.voice_synthesize(&text, speed).await?;
    Ok(tauri::ipc::Response::new(wav))
}

#[tauri::command]
fn voice_stop_speech(state: State<'_, AppState>) {
    state.atlas.voice_stop_speech();
}

/// The body is the raw recording (16-bit little-endian samples); the `x-sample-rate` header gives
/// its rate. It is transcribed in memory and discarded.
#[tauri::command]
async fn voice_transcribe(state: State<'_, AppState>, request: tauri::ipc::Request<'_>) -> R<atlas_core::voice::stt::Transcript> {
    let tauri::ipc::InvokeBody::Raw(bytes) = request.body() else {
        return Err(AtlasError::Validation("the recording must be sent as raw audio".into()));
    };
    let rate = request
        .headers()
        .get("x-sample-rate")
        .and_then(|v| v.to_str().ok())
        .and_then(|v| v.parse::<u32>().ok())
        .ok_or_else(|| AtlasError::Validation("the recording's sample rate is missing".into()))?;
    // The recording followed the wake word: a leading "Atlas" is not part of the request.
    let after_wake = request.headers().get("x-after-wake").and_then(|v| v.to_str().ok()) == Some("1");
    let atlas = state.atlas.clone();
    let bytes = bytes.clone();
    atlas.voice_transcribe(&bytes, rate, after_wake).await
}

#[tauri::command]
fn voice_cancel_transcription(state: State<'_, AppState>) -> bool {
    state.atlas.voice_cancel_transcription()
}

#[tauri::command]
async fn voice_benchmark(state: State<'_, AppState>) -> R<atlas_core::voice::BenchmarkReport> {
    let atlas = state.atlas.clone();
    atlas.voice_benchmark().await
}
