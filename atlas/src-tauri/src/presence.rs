//! Desktop presence in the shell: the tray icon, the two system-wide shortcuts ("summon" and
//! "talk") and system notifications. The shell only carries out what the core's settings allow;
//! it holds no settings of its own, and whether the microphone may be used is decided by the
//! core's Presence state machine (`atlas_core::presence`).

use atlas_core::desktop::{DesktopSettings, Notifier, SystemNotice};
use atlas_core::presence::{ConversationMode, PresenceSettings};
use serde::Serialize;
use std::sync::Mutex;
use tauri::{AppHandle, Emitter, Manager};

/// Registers system-wide shortcuts. A trait so the bookkeeping can be tested without a desktop.
pub trait ShortcutBackend {
    fn register(&self, shortcut: &str) -> Result<(), String>;
    fn unregister(&self, shortcut: &str);
}

#[derive(Default, Debug, Clone, PartialEq)]
pub struct ShortcutState {
    /// The shortcut currently registered with the system, if any.
    pub registered: Option<String>,
    /// Why the wanted shortcut could not be registered.
    pub error: Option<String>,
}

/// Bring one registered shortcut in line with what the settings want. At most one combination is
/// registered per slot; an unchanged one is not registered twice; a failure leaves none registered
/// and says why.
pub fn reconcile(backend: &dyn ShortcutBackend, state: &mut ShortcutState, want: Option<&str>) {
    if state.registered.as_deref() == want {
        if want.is_none() {
            state.error = None;
        }
        return;
    }
    if let Some(old) = state.registered.take() {
        backend.unregister(&old);
    }
    state.error = None;
    if let Some(w) = want {
        match backend.register(w) {
            Ok(()) => state.registered = Some(w.to_string()),
            Err(e) => {
                state.error = Some(if e.to_lowercase().contains("already") || e.to_lowercase().contains("registered") {
                    format!("{w} is already used by another app. Choose a different shortcut.")
                } else {
                    format!("{w} could not be registered: {e}")
                })
            }
        }
    }
}

#[derive(Serialize, Clone, Debug)]
pub struct DesktopStatus {
    pub platform: &'static str,
    pub tray_supported: bool,
    pub tray_visible: bool,
    pub shortcut_supported: bool,
    pub shortcut_registered: Option<String>,
    pub shortcut_error: Option<String>,
    /// The system-wide talk shortcut, when registered.
    pub talk_registered: Option<String>,
    pub talk_error: Option<String>,
    pub notifications_supported: bool,
    /// Whether a second launch is redirected to the running Atlas.
    pub single_instance: bool,
    /// Honest platform limits, in plain words (empty when there are none).
    pub notes: Vec<String>,
    /// Test builds only: how many system notifications would have been shown.
    pub test_notifications_shown: Option<usize>,
}

#[derive(Default)]
pub struct Presence {
    shortcut: Mutex<ShortcutState>,
    talk: Mutex<ShortcutState>,
    private_item: Mutex<Option<tauri::menu::CheckMenuItem<tauri::Wry>>>,
    wake_item: Mutex<Option<tauri::menu::CheckMenuItem<tauri::Wry>>>,
    mode_items: Mutex<Vec<(ConversationMode, tauri::menu::CheckMenuItem<tauri::Wry>)>>,
    tray_visible: Mutex<bool>,
    tray_supported: Mutex<bool>,
    close_to_tray: Mutex<bool>,
    listen_on_summon: Mutex<bool>,
    quitting: Mutex<bool>,
    #[cfg(feature = "e2e")]
    pub test_shown: Mutex<Vec<SystemNotice>>,
}

fn wayland() -> bool {
    cfg!(target_os = "linux") && std::env::var("XDG_SESSION_TYPE").is_ok_and(|v| v.eq_ignore_ascii_case("wayland"))
}

struct PluginShortcuts<'a>(&'a AppHandle);

impl ShortcutBackend for PluginShortcuts<'_> {
    fn register(&self, shortcut: &str) -> Result<(), String> {
        use tauri_plugin_global_shortcut::GlobalShortcutExt;
        if wayland() {
            return Err("this desktop (Wayland) does not let apps register system-wide shortcuts".into());
        }
        let parsed: tauri_plugin_global_shortcut::Shortcut = shortcut.parse().map_err(|e| format!("{e}"))?;
        let gs = self.0.global_shortcut();
        if gs.is_registered(parsed) {
            return Ok(());
        }
        gs.register(parsed).map_err(|e| e.to_string())
    }
    fn unregister(&self, shortcut: &str) {
        use tauri_plugin_global_shortcut::GlobalShortcutExt;
        if let Ok(parsed) = shortcut.parse::<tauri_plugin_global_shortcut::Shortcut>() {
            let _ = self.0.global_shortcut().unregister(parsed);
        }
    }
}

const TRAY_ID: &str = "atlas";

impl Presence {
    /// Create the tray icon (hidden until the settings say otherwise).
    pub fn build_tray(&self, app: &AppHandle) {
        use tauri::menu::{CheckMenuItem, Menu, MenuItem, PredefinedMenuItem, Submenu};
        use tauri::tray::{MouseButton, MouseButtonState, TrayIconBuilder, TrayIconEvent};
        let built = (|| -> tauri::Result<()> {
            let open = MenuItem::with_id(app, "open", "Open Atlas", true, None::<&str>)?;
            let talk_item = MenuItem::with_id(app, "talk", "Talk to Atlas", true, None::<&str>)?;
            let private = CheckMenuItem::with_id(app, "private", "Private mode (microphone off)", true, false, None::<&str>)?;
            let wake = CheckMenuItem::with_id(app, "wake", "Listen for “ATLAS”", true, false, None::<&str>)?;
            let modes = [
                (ConversationMode::HandsFree, "mode_hands_free", "Hands-free"),
                (ConversationMode::PushToTalk, "mode_push_to_talk", "Push-to-talk"),
                (ConversationMode::Review, "mode_review", "Review before sending"),
            ]
            .into_iter()
            .map(|(m, id, label)| CheckMenuItem::with_id(app, id, label, true, m == ConversationMode::Review, None::<&str>).map(|i| (m, i)))
            .collect::<tauri::Result<Vec<_>>>()?;
            let mode_menu = Submenu::with_items(app, "Voice mode", true, &[&modes[0].1, &modes[1].1, &modes[2].1])?;
            let quit = MenuItem::with_id(app, "quit", "Quit Atlas", true, None::<&str>)?;
            let menu = Menu::with_items(app, &[&open, &talk_item, &mode_menu, &wake, &private, &PredefinedMenuItem::separator(app)?, &quit])?;
            if let Ok(mut slot) = self.mode_items.lock() {
                *slot = modes;
            }
            if let Ok(mut slot) = self.private_item.lock() {
                *slot = Some(private.clone());
            }
            if let Ok(mut slot) = self.wake_item.lock() {
                *slot = Some(wake.clone());
            }
            let mut b = TrayIconBuilder::with_id(TRAY_ID).tooltip("ATLAS Co-Pilot").menu(&menu).show_menu_on_left_click(false);
            if let Some(icon) = app.default_window_icon() {
                b = b.icon(icon.clone());
            }
            b.on_menu_event(|app, event| match event.id().as_ref() {
                "open" => summon(app, false),
                "talk" => self::talk(app, true),
                "private" => toggle_private(app),
                "wake" => toggle_wake(app),
                "mode_hands_free" => set_mode(app, ConversationMode::HandsFree),
                "mode_push_to_talk" => set_mode(app, ConversationMode::PushToTalk),
                "mode_review" => set_mode(app, ConversationMode::Review),
                "quit" => quit_app(app),
                _ => {}
            })
            .on_tray_icon_event(|tray, event| {
                if let TrayIconEvent::Click { button: MouseButton::Left, button_state: MouseButtonState::Up, .. } = event {
                    summon(tray.app_handle(), false);
                }
            })
            .build(app)?;
            if let Some(t) = app.tray_by_id(TRAY_ID) {
                let _ = t.set_visible(false);
            }
            Ok(())
        })();
        if let Ok(mut s) = self.tray_supported.lock() {
            *s = built.is_ok();
        }
    }

    /// Apply the owner's desktop settings: tray visibility, the two global shortcuts and the tray's
    /// Private mode tick.
    pub fn apply(&self, app: &AppHandle, d: &DesktopSettings, p: &PresenceSettings) {
        let supported = self.tray_supported.lock().map(|s| *s).unwrap_or(false);
        let show = supported && d.tray;
        if let Some(t) = app.tray_by_id(TRAY_ID) {
            let _ = t.set_visible(show);
        }
        if let Ok(mut v) = self.tray_visible.lock() {
            *v = show;
        }
        // Closing to the tray only makes sense while there is a tray icon to come back from.
        if let Ok(mut c) = self.close_to_tray.lock() {
            *c = show && d.close_to_tray;
        }
        if let Ok(mut l) = self.listen_on_summon.lock() {
            *l = d.shortcut_starts_listening;
        }
        if let (Ok(mut summon), Ok(mut talk)) = (self.shortcut.lock(), self.talk.lock()) {
            reconcile_both(&PluginShortcuts(app), &mut summon, d.shortcut_enabled.then_some(d.shortcut.as_str()), &mut talk, p.talk_shortcut_enabled.then_some(p.talk_shortcut.as_str()));
        }
        if let Ok(item) = self.private_item.lock()
            && let Some(item) = item.as_ref()
        {
            let _ = item.set_checked(p.private);
        }
        if let Ok(item) = self.wake_item.lock()
            && let Some(item) = item.as_ref()
        {
            let _ = item.set_checked(p.wake_word);
            // While Private mode is on the wake word cannot run, so it cannot be turned on here.
            let _ = item.set_enabled(!p.private || p.wake_word);
        }
        if let Ok(items) = self.mode_items.lock() {
            for (m, item) in items.iter() {
                // A check item toggles itself when clicked; the saved mode decides what stays ticked.
                let _ = item.set_checked(*m == p.mode);
            }
        }
    }

    /// Which of Atlas's shortcuts a system key press belongs to.
    pub fn which(&self, pressed: &tauri_plugin_global_shortcut::Shortcut) -> Option<Which> {
        let is = |slot: &Mutex<ShortcutState>| {
            slot.lock().ok().and_then(|s| s.registered.clone()).and_then(|r| r.parse::<tauri_plugin_global_shortcut::Shortcut>().ok()).is_some_and(|r| r.id() == pressed.id())
        };
        if is(&self.talk) {
            Some(Which::Talk)
        } else if is(&self.shortcut) {
            Some(Which::Summon)
        } else {
            None
        }
    }

    pub fn status(&self) -> DesktopStatus {
        let sc = self.shortcut.lock().map(|s| s.clone()).unwrap_or_default();
        let tk = self.talk.lock().map(|s| s.clone()).unwrap_or_default();
        let mut notes = Vec::new();
        if wayland() {
            notes.push("This desktop (Wayland) does not let apps register system-wide shortcuts. Use the tray icon instead.".to_string());
        }
        if cfg!(target_os = "linux") {
            notes.push("On Linux the tray icon needs a desktop with tray (AppIndicator) support; some, such as stock GNOME, hide it.".to_string());
            notes.push("On Linux a second launch opens a second Atlas window instead of returning to the first.".to_string());
        }
        if cfg!(target_os = "macos") {
            notes.push("Desktop presence on macOS is built but has not been tested by a person.".to_string());
        }
        DesktopStatus {
            platform: std::env::consts::OS,
            tray_supported: self.tray_supported.lock().map(|s| *s).unwrap_or(false),
            tray_visible: self.tray_visible.lock().map(|s| *s).unwrap_or(false),
            shortcut_supported: !wayland(),
            shortcut_registered: sc.registered,
            shortcut_error: sc.error,
            talk_registered: tk.registered,
            talk_error: tk.error,
            notifications_supported: true,
            single_instance: cfg!(all(not(feature = "e2e"), any(windows, target_os = "macos"))),
            notes,
            #[cfg(feature = "e2e")]
            test_notifications_shown: Some(self.test_shown.lock().map(|v| v.len()).unwrap_or(0)),
            #[cfg(not(feature = "e2e"))]
            test_notifications_shown: None,
        }
    }

    /// Whether closing the window should hide it instead of quitting.
    pub fn hides_on_close(&self) -> bool {
        let quitting = self.quitting.lock().map(|q| *q).unwrap_or(false);
        !quitting && self.close_to_tray.lock().map(|c| *c).unwrap_or(false)
    }

    pub fn listen_on_summon(&self) -> bool {
        self.listen_on_summon.lock().map(|l| *l).unwrap_or(false)
    }

    /// Release everything registered with the system (called on exit).
    pub fn shutdown(&self, app: &AppHandle) {
        for slot in [&self.shortcut, &self.talk] {
            if let Ok(mut st) = slot.lock() {
                reconcile(&PluginShortcuts(app), &mut st, None);
            }
        }
    }
}

/// Bring Atlas forward because the owner asked (shortcut, tray or a second launch). This is the
/// only place the window takes focus on its own.
pub fn summon(app: &AppHandle, listen: bool) {
    if let Some(w) = app.get_webview_window("main") {
        let _ = w.unminimize();
        let _ = w.show();
        let _ = w.set_focus();
    }
    let _ = app.emit("atlas://summon", serde_json::json!({ "listen": listen }));
}

/// The talk shortcut or the tray's Talk item. The core decides whether the microphone may be
/// used: in Private mode nothing is captured and the window only says why. With the window on
/// screen, listening starts or stops there without taking focus from the app in front; otherwise
/// Atlas is brought forward and starts listening.
pub fn talk(app: &AppHandle, from_tray: bool) {
    let private = app.try_state::<crate::AppState>().is_none_or(|s| s.atlas.presence.is_private());
    if private {
        let _ = app.emit("atlas://talk-refused", serde_json::json!({ "reason": "private" }));
        return;
    }
    let on_screen = app.get_webview_window("main").is_some_and(|w| w.is_visible().unwrap_or(false) && !w.is_minimized().unwrap_or(true));
    if on_screen && !from_tray {
        let _ = app.emit("atlas://talk", serde_json::json!({ "source": "global_shortcut" }));
    } else {
        summon(app, true);
    }
}

/// The tray's Private mode item: saved through the core like any setting.
fn toggle_private(app: &AppHandle) {
    let Some(state) = app.try_state::<crate::AppState>() else { return };
    let on = !state.atlas.presence.is_private();
    if let Ok(saved) = state.atlas.set_private_mode(on).and_then(|_| state.atlas.settings())
        && let Some(p) = app.try_state::<Presence>()
    {
        p.apply(app, &saved.desktop, &saved.presence);
    }
}

/// The tray's wake-word item: turns listening for "ATLAS" on or off, saved like any setting. The
/// window shows whether it can actually run (model and engine installed) and the indicator.
fn toggle_wake(app: &AppHandle) {
    let Some(state) = app.try_state::<crate::AppState>() else { return };
    let Ok(mut s) = state.atlas.settings() else { return };
    s.presence.wake_word = !s.presence.wake_word;
    if s.presence.wake_word && s.presence.private {
        s.presence.wake_word = false;
    }
    if let Ok(saved) = state.atlas.update_settings(s)
        && let Some(p) = app.try_state::<Presence>()
    {
        p.apply(app, &saved.desktop, &saved.presence);
    }
}

/// The tray's voice mode items: the same choice as in the window. Choosing a mode leaves Private
/// mode, and Hands-free turns the wake word on (that is what it means).
fn set_mode(app: &AppHandle, mode: ConversationMode) {
    let Some(state) = app.try_state::<crate::AppState>() else { return };
    let Ok(mut s) = state.atlas.settings() else { return };
    s.presence.mode = mode;
    s.presence.private = false;
    if mode == ConversationMode::HandsFree {
        s.presence.wake_word = true;
    }
    match state.atlas.update_settings(s) {
        Ok(saved) => {
            if let Some(p) = app.try_state::<Presence>() {
                p.apply(app, &saved.desktop, &saved.presence);
            }
        }
        Err(_) => {
            // Re-tick what is actually saved.
            if let (Ok(cur), Some(p)) = (state.atlas.settings(), app.try_state::<Presence>()) {
                p.apply(app, &cur.desktop, &cur.presence);
            }
        }
    }
}

/// Which of the two system-wide shortcuts was pressed.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Which {
    Summon,
    Talk,
}

/// Bring both shortcut slots in line with the settings. Slots whose wanted combination changed
/// are released first, so two shortcuts can swap combinations in one change without either
/// failing as "already used".
pub fn reconcile_both(backend: &dyn ShortcutBackend, summon: &mut ShortcutState, want_summon: Option<&str>, talk: &mut ShortcutState, want_talk: Option<&str>) {
    for (st, want) in [(&mut *summon, want_summon), (&mut *talk, want_talk)] {
        if st.registered.as_deref() != want
            && let Some(old) = st.registered.take()
        {
            backend.unregister(&old);
        }
    }
    reconcile(backend, summon, want_summon);
    reconcile(backend, talk, want_talk);
}

pub fn quit_app(app: &AppHandle) {
    if let Some(p) = app.try_state::<Presence>() {
        if let Ok(mut q) = p.quitting.lock() {
            *q = true;
        }
        p.shutdown(app);
    }
    app.exit(0);
}

/// Shows system notifications the core has already allowed.
pub struct ShellNotifier(pub AppHandle);

impl Notifier for ShellNotifier {
    fn in_front(&self) -> bool {
        self.0.get_webview_window("main").is_some_and(|w| w.is_visible().unwrap_or(false) && w.is_focused().unwrap_or(false) && !w.is_minimized().unwrap_or(false))
    }

    #[cfg(feature = "e2e")]
    fn show(&self, notice: &SystemNotice) -> bool {
        // Test builds record what would be shown instead of popping up real notifications.
        if let Some(p) = self.0.try_state::<Presence>()
            && let Ok(mut v) = p.test_shown.lock()
        {
            v.push(notice.clone());
            return true;
        }
        false
    }

    #[cfg(not(feature = "e2e"))]
    fn show(&self, notice: &SystemNotice) -> bool {
        use tauri_plugin_notification::NotificationExt;
        self.0.notification().builder().title(&notice.title).body(&notice.body).show().is_ok()
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::cell::RefCell;

    #[derive(Default)]
    struct Fake {
        taken: Vec<&'static str>,
        log: RefCell<Vec<String>>,
    }
    impl ShortcutBackend for Fake {
        fn register(&self, s: &str) -> Result<(), String> {
            self.log.borrow_mut().push(format!("register {s}"));
            if self.taken.contains(&s) { Err("HotKey already registered".into()) } else { Ok(()) }
        }
        fn unregister(&self, s: &str) {
            self.log.borrow_mut().push(format!("unregister {s}"));
        }
    }

    #[test]
    fn one_shortcut_at_a_time_no_duplicates_and_conflicts_are_reported() {
        let b = Fake { taken: vec!["Ctrl+Alt+T"], ..Default::default() };
        let mut st = ShortcutState::default();
        reconcile(&b, &mut st, None);
        assert!(b.log.borrow().is_empty(), "nothing is registered while the shortcut is off");

        reconcile(&b, &mut st, Some("Ctrl+Alt+Space"));
        reconcile(&b, &mut st, Some("Ctrl+Alt+Space"));
        assert_eq!(*b.log.borrow(), ["register Ctrl+Alt+Space"], "the same shortcut is never registered twice");
        assert_eq!(st.registered.as_deref(), Some("Ctrl+Alt+Space"));

        // Changing it releases the old one first.
        reconcile(&b, &mut st, Some("Ctrl+Alt+K"));
        assert_eq!(b.log.borrow()[1..], ["unregister Ctrl+Alt+Space", "register Ctrl+Alt+K"]);

        // A shortcut another app holds: nothing stays registered, and the owner is told why.
        reconcile(&b, &mut st, Some("Ctrl+Alt+T"));
        assert_eq!(st.registered, None);
        assert!(st.error.as_deref().unwrap().contains("already used by another app"));
        // Asking again retries (the other app may have released it); it is still reported.
        reconcile(&b, &mut st, Some("Ctrl+Alt+T"));
        assert!(st.error.is_some());

        // Turning it off clears the error and registers nothing.
        reconcile(&b, &mut st, None);
        assert_eq!(st, ShortcutState::default());
        let n = b.log.borrow().len();
        reconcile(&b, &mut st, None);
        assert_eq!(b.log.borrow().len(), n);
    }

    #[test]
    fn two_shortcuts_can_swap_combinations_in_one_change() {
        let b = Fake::default();
        let (mut summon, mut talk) = (ShortcutState::default(), ShortcutState::default());
        reconcile_both(&b, &mut summon, Some("Ctrl+Alt+Space"), &mut talk, Some("Ctrl+Shift+Space"));
        assert_eq!((summon.registered.as_deref(), talk.registered.as_deref()), (Some("Ctrl+Alt+Space"), Some("Ctrl+Shift+Space")));
        b.log.borrow_mut().clear();
        // Unchanged: nothing is registered again.
        reconcile_both(&b, &mut summon, Some("Ctrl+Alt+Space"), &mut talk, Some("Ctrl+Shift+Space"));
        assert!(b.log.borrow().is_empty());
        // Swapped: both are released before either is registered.
        reconcile_both(&b, &mut summon, Some("Ctrl+Shift+Space"), &mut talk, Some("Ctrl+Alt+Space"));
        let log = b.log.borrow().clone();
        assert_eq!(log[..2], ["unregister Ctrl+Alt+Space", "unregister Ctrl+Shift+Space"]);
        assert_eq!((summon.error.clone(), talk.error.clone()), (None, None));
        // Turning only the talk shortcut off leaves the summon shortcut alone.
        b.log.borrow_mut().clear();
        reconcile_both(&b, &mut summon, Some("Ctrl+Shift+Space"), &mut talk, None);
        assert_eq!(*b.log.borrow(), ["unregister Ctrl+Alt+Space"]);
        assert_eq!(talk, ShortcutState::default());
    }
}
