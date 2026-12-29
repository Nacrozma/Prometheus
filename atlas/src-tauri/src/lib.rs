//! ATLAS Co-Pilot desktop shell. A thin layer: it owns the window, native dialogs and the IPC
//! command surface, and delegates every operation to `atlas-core`, the trusted core.

mod commands;
mod selfcheck;
#[cfg(feature = "e2e")]
mod e2e;
pub mod orb;
pub mod presence;

use atlas_core::events::{ChangeEvent, EventBus};
use atlas_core::{Atlas, AtlasConfig};
use std::path::PathBuf;
use std::sync::{Arc, Mutex};
use tauri::{Emitter, Manager, WebviewUrl, WebviewWindowBuilder};

pub struct AppState {
    pub atlas: Arc<Atlas>,
    /// Backup file the user picked and Atlas validated, awaiting explicit confirmation.
    pub pending_restore: Mutex<Option<PathBuf>>,
    /// Files the owner chose in the native "Import documents" dialog this session. Only these can
    /// be imported into the Knowledge Vault (the window cannot name arbitrary paths).
    pub vault_picked: Mutex<std::collections::HashSet<PathBuf>>,
}

struct TauriBus(tauri::AppHandle);

impl EventBus for TauriBus {
    fn changed(&self, event: ChangeEvent) {
        let _ = self.0.emit("atlas://changed", event);
    }
}

fn data_dir(app: &tauri::AppHandle) -> PathBuf {
    if let Ok(dir) = std::env::var("ATLAS_DATA_DIR") {
        return PathBuf::from(dir);
    }
    app.path().app_data_dir().unwrap_or_else(|_| PathBuf::from("atlas-data"))
}

/// WebView2 arguments (Windows release builds): Tauri's defaults, plus autoplay, because Atlas speaks replies that
/// arrive after the click that asked for them.
#[cfg(all(windows, not(feature = "e2e")))]
const WEBVIEW2_ARGS: &str = "--disable-features=msWebOOUI,msPdfOOUI,msSmartScreenProtection --autoplay-policy=no-user-gesture-required";

/// The WebView2 set-up every window gets. Webviews that share a data folder must be created with the same
/// environment options, or WebView2 refuses the second one (0x8007139F), so the main window and the orb both
/// come through here. Under test, the options are the ones msedgedriver asked for.
#[allow(unused_mut)]
pub(crate) fn webview2_options<'a, R: tauri::Runtime, M: Manager<R>>(mut b: WebviewWindowBuilder<'a, R, M>) -> WebviewWindowBuilder<'a, R, M> {
    #[cfg(all(windows, feature = "e2e"))]
    {
        b = e2e::webview2_automation(b);
    }
    #[cfg(all(windows, not(feature = "e2e")))]
    {
        b = b.additional_browser_args(WEBVIEW2_ARGS);
    }
    b
}

/// Only the bundled app (or the dev server) may load in the window. Everything else — such as
/// a link inside a model response — is refused; external links open in the system browser
/// through the `open_external` command after the user clicks them.
pub(crate) fn navigation_allowed(url: &tauri::Url) -> bool {
    match url.scheme() {
        "tauri" | "asset" => true,
        "http" | "https" => matches!(url.host_str(), Some("tauri.localhost") | Some("localhost") | Some("127.0.0.1"))
            && (url.host_str() == Some("tauri.localhost") || cfg!(debug_assertions)),
        _ => false,
    }
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    // `--self-check <report.json>`: verify the data folder and exit before anything else starts
    // (no window, tray, shortcut or background work; never reads credentials).
    let args: Vec<String> = std::env::args().collect();
    if let Some(report) = selfcheck::requested(&args) {
        std::process::exit(selfcheck::run(&report, env!("CARGO_PKG_VERSION")));
    }
    let builder = tauri::Builder::default();
    // A second launch brings the running Atlas forward instead of starting another copy
    // (two copies would share one database and one tray icon). Must be the first plugin.
    #[cfg(all(not(feature = "e2e"), any(windows, target_os = "macos")))]
    let builder = builder.plugin(tauri_plugin_single_instance::init(|app, _args, _cwd| presence::summon(app, false)));
    builder
        .plugin(tauri_plugin_dialog::init())
        .plugin(tauri_plugin_opener::init())
        .plugin(tauri_plugin_notification::init())
        .plugin(
            tauri_plugin_global_shortcut::Builder::new()
                .with_handler(|app, shortcut, event| {
                    // Only Atlas's two shortcuts (summon and talk) are ever registered.
                    if event.state() != tauri_plugin_global_shortcut::ShortcutState::Pressed {
                        return;
                    }
                    let Some(p) = app.try_state::<presence::Presence>() else { return };
                    match p.which(shortcut) {
                        Some(presence::Which::Talk) => presence::talk(app, false),
                        Some(presence::Which::Summon) => presence::summon(app, p.listen_on_summon()),
                        None => {}
                    }
                })
                .build(),
        )
        .setup(|app| {
            let handle = app.handle().clone();
            let dir = data_dir(&handle);
            std::fs::create_dir_all(&dir)?;

            #[cfg(feature = "e2e")]
            e2e::before_start(&dir);
            #[cfg(feature = "e2e")]
            let (secrets, factory) = e2e::services();
            #[cfg(not(feature = "e2e"))]
            let (secrets, factory): (atlas_core::credentials::SharedSecrets, Option<Arc<dyn atlas_core::providers::ProviderFactory>>) =
                (Arc::new(atlas_core::credentials::OsKeyring), None);

            let atlas = Atlas::new(AtlasConfig {
                db_path: Some(dir.join("atlas.db")),
                secrets,
                bus: Arc::new(TauriBus(handle.clone())),
                factory,
                version: app.package_info().version.to_string(),
                data_dir: Some(dir),
            })
            .map_err(|e| format!("Atlas could not open its database: {e}"))?;
            #[cfg(feature = "e2e")]
            e2e::seed(&atlas);
            // Sibling link upkeep: poll running missions (read-only) and refresh sibling health.
            // With no sibling paired this does nothing; Atlas never depends on it.
            let bg = atlas.clone();
            tauri::async_runtime::spawn(async move {
                loop {
                    // Reminders and notices; failures are recorded and never stop the loop.
                    if let Err(e) = bg.scheduler_tick() {
                        eprintln!("[atlas] scheduler: {e}");
                    }
                    bg.sibling_sync_once().await;
                    tokio::time::sleep(std::time::Duration::from_secs(2)).await;
                }
            });
            atlas.notifications.set_notifier(Arc::new(presence::ShellNotifier(handle.clone())));
            let saved = atlas.settings().unwrap_or_default();
            let (desktop, workshop, presence_settings) = (saved.desktop.clone(), saved.workshop.clone(), saved.presence.clone());
            app.manage(AppState { atlas, pending_restore: Mutex::new(None), vault_picked: Mutex::new(Default::default()) });
            let presence = presence::Presence::default();
            presence.build_tray(&handle);
            app.manage(presence);

            let window = webview2_options(WebviewWindowBuilder::new(app, "main", WebviewUrl::App("index.html".into())));
            window
                .title("ATLAS Co-Pilot")
                .inner_size(1320.0, 860.0)
                .min_inner_size(760.0, 560.0)
                .background_color(tauri::window::Color(7, 11, 20, 255))
                // Dark title bar on Windows 10/11 from the first frame; the UI updates it with the theme.
                .theme(Some(tauri::Theme::Dark))
                .on_navigation(navigation_allowed)
                .build()?;
            // Tray visibility and the global shortcut follow the saved settings.
            app.state::<presence::Presence>().apply(&handle, &desktop, &presence_settings);
            // The floating orb, when the owner turned it on.
            orb::sync(&handle, &workshop);
            Ok(())
        })
        .on_window_event(|window, event| {
            // "Keep running in the tray": closing the window hides it; Quit is in the tray menu.
            if let tauri::WindowEvent::CloseRequested { api, .. } = event
                && window.label() == "main"
                && window.app_handle().try_state::<presence::Presence>().is_some_and(|p| p.hides_on_close())
            {
                api.prevent_close();
                let _ = window.hide();
            }
        })
        .invoke_handler(commands::handler())
        .build(tauri::generate_context!())
        .expect("error while running ATLAS Co-Pilot")
        .run(|app, event| {
            if let tauri::RunEvent::Exit = event
                && let Some(p) = app.try_state::<presence::Presence>()
            {
                p.shutdown(app);
            }
        });
}

#[cfg(test)]
mod tests {
    use super::navigation_allowed;

    #[test]
    fn navigation_guard() {
        assert!(navigation_allowed(&"tauri://localhost/index.html".parse().unwrap()));
        assert!(navigation_allowed(&"http://tauri.localhost/index.html".parse().unwrap()));
        assert!(!navigation_allowed(&"https://evil.example.com/".parse().unwrap()));
        assert!(!navigation_allowed(&"file:///etc/passwd".parse().unwrap()));
        assert!(!navigation_allowed(&"javascript:alert(1)".parse().unwrap()));
    }
}
