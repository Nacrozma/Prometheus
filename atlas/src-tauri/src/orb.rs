//! The floating ATLAS orb: a small, transparent, always-on-top window that shows what ATLAS is
//! doing (listening, thinking, speaking, waiting for approval) and opens the main window.
//!
//! It is a view, not an engine. It has no conversation, memory, provider or tool of its own and
//! never decides anything: the main window derives the state from real events and relays it here
//! through `orb_set_state`, which this module re-emits to the orb window only. The orb's own
//! commands can only open the main window, hide the orb, and remember where it was dragged.

use atlas_core::error::AtlasError;
use atlas_core::workshop::{OrbPosition, WorkshopSettings};
use serde::{Deserialize, Serialize};
use tauri::{AppHandle, Emitter, Manager, PhysicalPosition, WebviewUrl, WebviewWindowBuilder};

pub const LABEL: &str = "orb";

/// What the orb shows. Only these values exist; the main window cannot send anything else.
#[derive(Debug, Clone, Copy, Serialize, Deserialize, PartialEq, Eq)]
#[serde(rename_all = "snake_case")]
pub enum OrbPhase {
    Idle,
    Listening,
    Thinking,
    Speaking,
    Approval,
    Offline,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
pub struct OrbState {
    pub phase: OrbPhase,
    /// Real audio loudness while listening or speaking, 0..1.
    pub level: f32,
    pub reduced_motion: bool,
    pub calm: bool,
}

impl OrbState {
    pub fn validated(mut self) -> Result<Self, AtlasError> {
        if !self.level.is_finite() {
            return Err(AtlasError::Validation("orb level must be a number".into()));
        }
        self.level = self.level.clamp(0.0, 1.0);
        Ok(self)
    }
}

/// Is `p` (the orb's top-left) on a connected monitor? A position saved on a monitor that is no
/// longer attached is ignored rather than leaving the orb off-screen.
fn on_a_monitor(app: &AppHandle, p: OrbPosition, edge: f64) -> bool {
    let Ok(monitors) = app.available_monitors() else { return false };
    monitors.iter().any(|m| {
        let (pos, size) = (m.position(), m.size());
        let e = (edge * m.scale_factor()) as i32;
        p.x >= pos.x && p.y >= pos.y && p.x + e <= pos.x + size.width as i32 && p.y + e <= pos.y + size.height as i32
    })
}

/// Bottom-right corner of the primary monitor, clear of the taskbar.
fn default_position(app: &AppHandle, edge: f64) -> Option<PhysicalPosition<i32>> {
    let m = app.primary_monitor().ok().flatten()?;
    let s = m.scale_factor();
    let e = (edge * s) as i32;
    let margin = (36.0 * s) as i32;
    Some(PhysicalPosition::new(m.position().x + m.size().width as i32 - e - margin, m.position().y + m.size().height as i32 - e - (96.0 * s) as i32))
}

/// Serialises orb changes, so two quick toggles cannot both try to create the window.
static SYNC: std::sync::Mutex<()> = std::sync::Mutex::new(());

/// `sync` for use inside a command. Creating a window from a synchronous command deadlocks on Windows
/// (WebView2; documented on `WebviewWindowBuilder::new`), so the change runs on its own thread and the command
/// returns at once.
pub fn sync_detached(app: &AppHandle, s: &WorkshopSettings) {
    let (app, s) = (app.clone(), s.clone());
    std::thread::spawn(move || sync(&app, &s));
}

/// Show, resize or close the orb so it matches the settings.
pub fn sync(app: &AppHandle, s: &WorkshopSettings) {
    let _one_at_a_time = SYNC.lock().unwrap_or_else(|e| e.into_inner());
    let edge = s.orb_size.px();
    let existing = app.get_webview_window(LABEL);
    if !s.orb_enabled {
        if let Some(w) = existing {
            let _ = w.close();
        }
        return;
    }
    if let Some(w) = existing {
        let _ = w.set_size(tauri::LogicalSize::new(edge, edge + 28.0));
        let _ = w.show();
        return;
    }
    let mut b = WebviewWindowBuilder::new(app, LABEL, WebviewUrl::App("orb.html".into()))
        .title("ATLAS orb")
        .inner_size(edge, edge + 28.0)
        .resizable(false)
        .decorations(false)
        .transparent(true)
        .shadow(false)
        .always_on_top(true)
        .skip_taskbar(true)
        // Never steal focus from what the owner is doing.
        .focused(false)
        .background_color(tauri::window::Color(0, 0, 0, 0))
        .on_navigation(crate::navigation_allowed);
    let pos = s.orb_position.filter(|p| on_a_monitor(app, *p, edge)).map(|p| PhysicalPosition::new(p.x, p.y)).or_else(|| default_position(app, edge));
    b = b.visible(false);
    #[cfg(all(windows, not(feature = "e2e")))]
    {
        b = b.additional_browser_args(crate::WEBVIEW2_ARGS);
    }
    match b.build() {
        Ok(w) => {
            if let Some(p) = pos {
                let _ = w.set_position(p);
            }
            let _ = w.show();
        }
        Err(e) => eprintln!("[atlas] the orb window could not be created: {e}"),
    }
}

/// Relay a state to the orb window (and nowhere else).
pub fn relay(app: &AppHandle, state: OrbState) {
    if app.get_webview_window(LABEL).is_some() {
        let _ = app.emit_to(LABEL, "atlas://orb", state);
    }
}

/// The orb's current top-left, to remember after a drag.
pub fn position(app: &AppHandle) -> Option<OrbPosition> {
    let p = app.get_webview_window(LABEL)?.outer_position().ok()?;
    Some(OrbPosition { x: p.x, y: p.y })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn states_are_clamped_and_checked() {
        let s = OrbState { phase: OrbPhase::Speaking, level: 3.0, reduced_motion: false, calm: false }.validated().unwrap();
        assert_eq!(s.level, 1.0);
        assert!(OrbState { phase: OrbPhase::Idle, level: f32::NAN, reduced_motion: false, calm: false }.validated().is_err());
        // Unknown phases do not deserialize.
        assert!(serde_json::from_str::<OrbState>(r#"{"phase":"approve_all","level":0,"reduced_motion":false,"calm":false}"#).is_err());
    }
}
