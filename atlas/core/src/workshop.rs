//! The Spatial Workshop: its settings, the saved card layouts, and the read-only file access its
//! previews need.
//!
//! Nothing here can change a file, a project record, a task or an approval. A layout is only
//! presentation: where a card sits, how large it is, which group it belongs to and whether it was
//! put aside. Moving a card never moves a file. Layouts are kept in `atlas_meta` (one key per
//! scope), like the session-recap marker, so the workshop needs no schema change.
//!
//! The optional hand tracking runs a pinned MediaPipe hand-landmark model in the webview. The model
//! is downloaded only when the owner asks, verified against its SHA-256 like the voice files, and
//! handed to the webview as bytes; camera frames never leave the computer.

use crate::error::{AtlasError, Result};
use crate::storage::{now, Db};
use crate::voice::catalog::{Archive, Artifact, ArtifactKind};
use rusqlite::OptionalExtension;
use serde::{Deserialize, Serialize};
use std::path::Path;

// ---------------------------------------------------------------- settings

#[derive(Debug, Clone, Copy, Serialize, Deserialize, PartialEq, Eq)]
#[serde(rename_all = "snake_case")]
pub enum OrbSize {
    Small,
    Medium,
    Large,
}

impl OrbSize {
    /// The orb window's edge, in logical pixels.
    pub fn px(self) -> f64 {
        match self {
            OrbSize::Small => 112.0,
            OrbSize::Medium => 148.0,
            OrbSize::Large => 196.0,
        }
    }
}

#[derive(Debug, Clone, Copy, Serialize, Deserialize, PartialEq, Eq)]
#[serde(rename_all = "snake_case")]
pub enum Intensity {
    Full,
    Calm,
}

#[derive(Debug, Clone, Copy, Serialize, Deserialize, PartialEq)]
pub struct OrbPosition {
    pub x: i32,
    pub y: i32,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
#[serde(default)]
pub struct HandTrackingSettings {
    /// Experimental. Enabling this only makes the "Start hand tracking" control available; the
    /// camera is opened only when the owner presses it, and closed when they stop or leave.
    pub enabled: bool,
    /// 1 (needs deliberate movement) ..= 10 (reacts to small movements).
    pub sensitivity: u32,
    /// Pinch threshold from calibration: thumb-to-index distance as a fraction of hand size.
    pub pinch_threshold: Option<f32>,
    pub show_hints: bool,
}

impl Default for HandTrackingSettings {
    fn default() -> Self {
        Self { enabled: false, sensitivity: 5, pinch_threshold: None, show_hints: true }
    }
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
#[serde(default)]
pub struct WorkshopSettings {
    /// Show the Workshop in the navigation.
    pub enabled: bool,
    /// The floating ATLAS orb (a small always-on-top window).
    pub orb_enabled: bool,
    pub orb_size: OrbSize,
    /// Where the owner last left the orb (physical pixels on the virtual desktop).
    pub orb_position: Option<OrbPosition>,
    pub intensity: Intensity,
    /// Open the Workshop instead of Home when ATLAS starts.
    pub open_on_start: bool,
    /// Remember where cards were placed.
    pub remember_layouts: bool,
    pub hand_tracking: HandTrackingSettings,
}

impl Default for WorkshopSettings {
    fn default() -> Self {
        Self {
            enabled: true,
            orb_enabled: false,
            orb_size: OrbSize::Medium,
            orb_position: None,
            intensity: Intensity::Full,
            open_on_start: false,
            remember_layouts: true,
            hand_tracking: HandTrackingSettings::default(),
        }
    }
}

impl WorkshopSettings {
    pub fn validate(&self) -> Result<()> {
        let h = &self.hand_tracking;
        if !(1..=10).contains(&h.sensitivity) {
            return Err(AtlasError::Validation("gesture sensitivity must be between 1 and 10".into()));
        }
        if let Some(t) = h.pinch_threshold
            && (!t.is_finite() || !(0.05..=0.8).contains(&t))
        {
            return Err(AtlasError::Validation("the calibrated pinch threshold is out of range; calibrate again".into()));
        }
        if let Some(p) = self.orb_position
            && (p.x.abs() > 100_000 || p.y.abs() > 100_000)
        {
            return Err(AtlasError::Validation("the orb position is not valid".into()));
        }
        Ok(())
    }
}

// ---------------------------------------------------------------- layouts

/// Most cards one layout keeps.
pub const MAX_CARDS: usize = 600;
const MAX_KEY: usize = 1024;
const COORD_LIMIT: f64 = 200_000.0;
const KEY_PREFIXES: &[&str] = &["file:", "dir:", "item:", "task:", "project:", "vault:", "mission:", "session:"];

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
pub struct CardPlacement {
    /// What the card shows: `file:<workspace-relative path>`, `item:<project record id>`,
    /// `task:<id>`, `project:<id>`, `vault:<id>`, `mission:<id>`, `session:<id>` or `dir:<path>`.
    pub key: String,
    pub x: f64,
    pub y: f64,
    #[serde(default = "one")]
    pub scale: f64,
    #[serde(default)]
    pub group: Option<String>,
    /// Put aside with a flick or "Put aside": hidden from the canvas, nothing else changes.
    #[serde(default)]
    pub hidden: bool,
    /// A workspace file the owner placed on this canvas (as opposed to one shown automatically).
    #[serde(default)]
    pub pinned: bool,
}

fn one() -> f64 {
    1.0
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
pub struct Viewport {
    pub x: f64,
    pub y: f64,
    pub zoom: f64,
}

impl Default for Viewport {
    fn default() -> Self {
        Self { x: 0.0, y: 0.0, zoom: 1.0 }
    }
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
pub struct Layout {
    /// `workspace` or `project:<id>`.
    pub scope: String,
    pub cards: Vec<CardPlacement>,
    #[serde(default)]
    pub viewport: Viewport,
    #[serde(default)]
    pub updated_at: Option<String>,
}

fn meta_key(scope: &str) -> String {
    format!("workshop.layout:{scope}")
}

fn check_scope(db: &Db, scope: &str) -> Result<()> {
    if scope == "workspace" {
        return Ok(());
    }
    match scope.strip_prefix("project:") {
        Some(id) if !id.is_empty() && id.len() <= 64 => {
            crate::projects::get(db, id)?;
            Ok(())
        }
        _ => Err(AtlasError::Validation("a layout belongs to the workspace or to one project".into())),
    }
}

fn check_layout(l: &Layout) -> Result<()> {
    if l.cards.len() > MAX_CARDS {
        return Err(AtlasError::Validation(format!("a workshop layout keeps at most {MAX_CARDS} cards")));
    }
    let finite = |v: f64, lim: f64| v.is_finite() && v.abs() <= lim;
    if !finite(l.viewport.x, COORD_LIMIT) || !finite(l.viewport.y, COORD_LIMIT) || !(0.1..=4.0).contains(&l.viewport.zoom) {
        return Err(AtlasError::Validation("the canvas view is out of range".into()));
    }
    let mut seen = std::collections::HashSet::new();
    for c in &l.cards {
        if c.key.is_empty() || c.key.len() > MAX_KEY || c.key.chars().any(char::is_control) || !KEY_PREFIXES.iter().any(|p| c.key.starts_with(p)) {
            return Err(AtlasError::Validation("a card does not refer to a known kind of object".into()));
        }
        if !seen.insert(c.key.as_str()) {
            return Err(AtlasError::Validation("a card appears twice in the layout".into()));
        }
        if !finite(c.x, COORD_LIMIT) || !finite(c.y, COORD_LIMIT) || !c.scale.is_finite() || !(0.25..=4.0).contains(&c.scale) {
            return Err(AtlasError::Validation("a card position or size is out of range".into()));
        }
        if c.group.as_ref().is_some_and(|g| g.chars().count() > 60 || g.chars().any(char::is_control)) {
            return Err(AtlasError::Validation("group names are limited to 60 characters".into()));
        }
    }
    Ok(())
}

/// The saved layout for `scope`, or an empty one.
pub fn layout(db: &Db, scope: &str) -> Result<Layout> {
    check_scope(db, scope)?;
    let raw: Option<String> = db.conn()?.query_row("SELECT value FROM atlas_meta WHERE key = ?1", [meta_key(scope)], |r| r.get(0)).optional()?;
    let empty = || Layout { scope: scope.into(), cards: vec![], viewport: Viewport::default(), updated_at: None };
    Ok(match raw.and_then(|r| serde_json::from_str::<Layout>(&r).ok()) {
        // A damaged or out-of-range document is replaced by an empty layout, never an error.
        Some(l) if check_layout(&l).is_ok() => Layout { scope: scope.into(), ..l },
        _ => empty(),
    })
}

pub fn save_layout(db: &Db, mut l: Layout) -> Result<Layout> {
    check_scope(db, &l.scope)?;
    check_layout(&l)?;
    l.updated_at = Some(now());
    let raw = serde_json::to_string(&l).map_err(|e| AtlasError::Internal(e.to_string()))?;
    db.conn()?.execute(
        "INSERT INTO atlas_meta(key, value) VALUES (?1, ?2) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        [meta_key(&l.scope), raw],
    )?;
    Ok(l)
}

/// Forget a project's layout (the project was deleted).
pub fn forget_project(db: &Db, project_id: &str) -> Result<()> {
    db.conn()?.execute("DELETE FROM atlas_meta WHERE key = ?1", [meta_key(&format!("project:{project_id}"))])?;
    Ok(())
}

// ---------------------------------------------------------------- read-only previews

/// What a workspace file can be previewed as.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum AssetKind {
    Image,
    Model,
}

const IMAGE_LIMIT: u64 = 25 * 1024 * 1024;
const MODEL_LIMIT: u64 = 60 * 1024 * 1024;
const DOCUMENT_LIMIT: u64 = 40 * 1024 * 1024;
const DOCUMENT_PREVIEW_CHARS: usize = 24_000;

/// The MIME type and kind of a previewable binary file, by extension. SVG is excluded on purpose
/// (it can carry script); so are formats that reference other files (glTF with external buffers).
pub fn asset_type(path: &Path) -> Option<(&'static str, AssetKind)> {
    let ext = path.extension()?.to_str()?.to_ascii_lowercase();
    Some(match ext.as_str() {
        "png" => ("image/png", AssetKind::Image),
        "jpg" | "jpeg" => ("image/jpeg", AssetKind::Image),
        "gif" => ("image/gif", AssetKind::Image),
        "webp" => ("image/webp", AssetKind::Image),
        "bmp" => ("image/bmp", AssetKind::Image),
        "stl" => ("model/stl", AssetKind::Model),
        "obj" => ("model/obj", AssetKind::Model),
        "glb" => ("model/gltf-binary", AssetKind::Model),
        _ => return None,
    })
}

/// Read an image or 3D model inside the workspace for preview. Read-only, contained in the
/// workspace (no `..`, no links out), size-capped.
pub fn read_asset(workspace: &Path, rel: &str) -> Result<(Vec<u8>, &'static str)> {
    let p = crate::workspace::resolve_existing(workspace, rel)?;
    let (mime, kind) = asset_type(&p).ok_or_else(|| AtlasError::Validation("the workshop previews PNG, JPEG, GIF, WebP and BMP images and STL, OBJ and GLB models".into()))?;
    let meta = std::fs::metadata(&p).map_err(|e| AtlasError::Io(e.to_string()))?;
    if !meta.is_file() {
        return Err(AtlasError::Validation("that is not a file".into()));
    }
    let limit = if kind == AssetKind::Image { IMAGE_LIMIT } else { MODEL_LIMIT };
    if meta.len() > limit {
        return Err(AtlasError::Validation(format!("this file is too large to preview ({} MB; the limit is {} MB)", meta.len() / 1_048_576, limit / 1_048_576)));
    }
    let bytes = std::fs::read(&p).map_err(|e| AtlasError::Io(e.to_string()))?;
    Ok((bytes, mime))
}

#[derive(Debug, Clone, Serialize, PartialEq)]
pub struct DocumentPreview {
    pub path: String,
    pub text: String,
    pub pages: Option<u32>,
    pub truncated: bool,
    pub bytes: u64,
}

/// The text of a PDF or Word document inside the workspace (the Knowledge Vault's extractor).
pub fn preview_document(workspace: &Path, rel: &str) -> Result<DocumentPreview> {
    use crate::vault::extract::{extract, Kind};
    let p = crate::workspace::resolve_existing(workspace, rel)?;
    let ext = p.extension().and_then(|e| e.to_str()).unwrap_or("").to_ascii_lowercase();
    let kind = match ext.as_str() {
        "pdf" => Kind::Pdf,
        "docx" => Kind::Docx,
        _ => return Err(AtlasError::Validation("only PDF and Word (.docx) documents are previewed this way".into())),
    };
    let meta = std::fs::metadata(&p).map_err(|e| AtlasError::Io(e.to_string()))?;
    if !meta.is_file() || meta.len() > DOCUMENT_LIMIT {
        return Err(AtlasError::Validation(format!("documents up to {} MB can be previewed", DOCUMENT_LIMIT / 1_048_576)));
    }
    let bytes = std::fs::read(&p).map_err(|e| AtlasError::Io(e.to_string()))?;
    let ex = extract(kind, &bytes, &|| false)?;
    let mut text = String::new();
    let mut truncated = false;
    for s in &ex.sections {
        if !s.heading.is_empty() {
            text.push_str(&s.heading);
            text.push('\n');
        }
        text.push_str(&s.text);
        text.push_str("\n\n");
        if text.chars().count() > DOCUMENT_PREVIEW_CHARS {
            text = text.chars().take(DOCUMENT_PREVIEW_CHARS).collect();
            truncated = true;
            break;
        }
    }
    Ok(DocumentPreview { path: rel.into(), text: text.trim_end().into(), pages: ex.pages, truncated, bytes: meta.len() })
}

// ---------------------------------------------------------------- hand-tracking model

/// MediaPipe Hand Landmarker (float16, version 1). Apache-2.0. Downloaded only on request.
pub static HAND_MODEL: Artifact = Artifact {
    id: "vision-hand-landmarker-f16-v1",
    kind: ArtifactKind::VisionModel,
    name: "MediaPipe Hand Landmarker (float16, v1)",
    description: "Finds 21 points on each hand in camera frames, on your computer. Used only by the Workshop's experimental hand tracking.",
    url: "https://storage.googleapis.com/mediapipe-models/hand_landmarker/hand_landmarker/float16/1/hand_landmarker.task",
    sha256: "fbc2a30080c3c557093b5ddfc334698132eb341044ccee322ccf8bcf3607cde1",
    bytes: 7_819_105,
    archive: Archive::File,
    file_name: "hand_landmarker.task",
    platform: None,
    language: None,
    license: "Apache-2.0",
    license_url: "https://www.apache.org/licenses/LICENSE-2.0",
    source: "Google MediaPipe (storage.googleapis.com/mediapipe-models)",
    recommended: true,
    note: "",
};

#[derive(Debug, Clone, Serialize, PartialEq)]
pub struct HandModelStatus {
    pub installed: bool,
    pub damaged: bool,
    pub name: &'static str,
    pub bytes: u64,
    pub license: &'static str,
    pub source: &'static str,
    pub url: &'static str,
    pub sha256: &'static str,
}

pub fn hand_model_status(root: &Path) -> HandModelStatus {
    use crate::voice::download::{state, InstallState};
    let st = state(root, &HAND_MODEL);
    HandModelStatus {
        installed: st == InstallState::Installed,
        damaged: st == InstallState::Damaged,
        name: HAND_MODEL.name,
        bytes: HAND_MODEL.bytes,
        license: HAND_MODEL.license,
        source: HAND_MODEL.source,
        url: HAND_MODEL.url,
        sha256: HAND_MODEL.sha256,
    }
}

/// The installed model's bytes, re-verified against the pinned hash before they are handed out.
pub fn hand_model_bytes(root: &Path) -> Result<Vec<u8>> {
    use sha2::{Digest, Sha256};
    let path = crate::voice::download::install_dir(root, &HAND_MODEL).join(HAND_MODEL.file_name);
    let bytes = std::fs::read(&path).map_err(|_| AtlasError::NotFound("the hand-tracking model is not downloaded".into()))?;
    let hash = Sha256::digest(&bytes).iter().map(|b| format!("{b:02x}")).collect::<String>();
    if hash != HAND_MODEL.sha256 {
        return Err(AtlasError::Validation("the hand-tracking model file does not match its published hash; remove it and download it again".into()));
    }
    Ok(bytes)
}

// ---------------------------------------------------------------- Atlas entry points

impl crate::app::Atlas {
    fn workshop_root(&self) -> Result<std::path::PathBuf> {
        self.data_dir.as_ref().map(|d| d.join("workshop")).ok_or_else(|| AtlasError::Validation("the Workshop needs Atlas's data folder".into()))
    }

    pub fn workshop_hand_model_status(&self) -> Result<HandModelStatus> {
        Ok(hand_model_status(&self.workshop_root()?))
    }

    /// Download the pinned hand-landmark model: only on the owner's request, refused offline.
    pub async fn workshop_hand_model_install(&self, on: &mut (dyn FnMut(crate::voice::download::Progress) + Send)) -> Result<HandModelStatus> {
        if self.settings()?.network.offline_mode {
            return Err(AtlasError::PermissionDenied("offline mode is on, so Atlas will not download the hand-tracking model".into()));
        }
        let root = self.workshop_root()?;
        let a = &HAND_MODEL;
        let cancel = tokio_util::sync::CancellationToken::new();
        let r = crate::voice::download::install(&self.voice_http, a, a.url, &root, &cancel, on).await;
        match &r {
            Ok(_) => crate::audit::record(&self.db, "workshop.hand_model_installed", "info", None, None, serde_json::json!({"id": a.id, "sha256": a.sha256})),
            Err(e) => crate::audit::record(&self.db, "workshop.hand_model_install_failed", "warn", None, None, serde_json::json!({"id": a.id, "error": crate::redact::redact(&e.to_string())})),
        }
        r?;
        Ok(hand_model_status(&root))
    }

    pub fn workshop_hand_model_remove(&self) -> Result<HandModelStatus> {
        let root = self.workshop_root()?;
        crate::voice::download::remove(&root, &HAND_MODEL)?;
        crate::audit::record(&self.db, "workshop.hand_model_removed", "info", None, None, serde_json::json!({}));
        Ok(hand_model_status(&root))
    }

    pub fn workshop_hand_model_bytes(&self) -> Result<Vec<u8>> {
        hand_model_bytes(&self.workshop_root()?)
    }

    pub fn workshop_layout(&self, scope: &str) -> Result<Layout> {
        layout(&self.db, scope)
    }

    /// Store a layout, unless the owner turned "Remember layouts" off (then it is handed back unsaved).
    pub fn workshop_save_layout(&self, l: Layout) -> Result<Layout> {
        if !self.settings()?.workshop.remember_layouts {
            check_layout(&l)?;
            return Ok(l);
        }
        save_layout(&self.db, l)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn card(key: &str) -> CardPlacement {
        CardPlacement { key: key.into(), x: 10.0, y: 20.0, scale: 1.0, group: None, hidden: false, pinned: false }
    }

    fn db() -> Db {
        Db::open_in_memory().unwrap()
    }

    #[test]
    fn layouts_round_trip_and_stay_per_scope() {
        let db = db();
        let p = crate::projects::create(&db, "Rover", "", "").unwrap();
        let scope = format!("project:{}", p.id);
        assert!(layout(&db, &scope).unwrap().cards.is_empty());
        let saved = save_layout(&db, Layout { scope: scope.clone(), cards: vec![card("file:docs/a.md"), card("item:x")], viewport: Viewport::default(), updated_at: None }).unwrap();
        assert!(saved.updated_at.is_some());
        assert_eq!(layout(&db, &scope).unwrap().cards.len(), 2);
        assert!(layout(&db, "workspace").unwrap().cards.is_empty());
        forget_project(&db, &p.id).unwrap();
        assert!(layout(&db, &scope).unwrap().cards.is_empty());
    }

    #[test]
    fn layouts_are_validated() {
        let db = db();
        let bad = |cards: Vec<CardPlacement>| save_layout(&db, Layout { scope: "workspace".into(), cards, viewport: Viewport::default(), updated_at: None }).is_err();
        assert!(bad(vec![card("shell:rm -rf")]));
        assert!(bad(vec![card("file:a"), card("file:a")]));
        assert!(bad(vec![CardPlacement { x: f64::NAN, ..card("file:a") }]));
        assert!(bad(vec![CardPlacement { scale: 9.0, ..card("file:a") }]));
        assert!(bad((0..=MAX_CARDS).map(|i| card(&format!("file:{i}"))).collect()));
        assert!(save_layout(&db, Layout { scope: "project:nope".into(), cards: vec![], viewport: Viewport::default(), updated_at: None }).is_err());
        assert!(save_layout(&db, Layout { scope: "elsewhere".into(), cards: vec![], viewport: Viewport::default(), updated_at: None }).is_err());
    }

    #[test]
    fn a_damaged_layout_reads_as_empty() {
        let db = db();
        db.conn().unwrap().execute("INSERT INTO atlas_meta(key, value) VALUES ('workshop.layout:workspace', '{not json')", []).unwrap();
        assert!(layout(&db, "workspace").unwrap().cards.is_empty());
    }

    #[test]
    fn assets_are_contained_typed_and_read_only() {
        let dir = tempfile::tempdir().unwrap();
        let ws = dir.path().join("ws");
        std::fs::create_dir_all(ws.join("models")).unwrap();
        std::fs::write(ws.join("models/part.stl"), b"solid x\nendsolid x\n").unwrap();
        std::fs::write(ws.join("pic.svg"), b"<svg/>").unwrap();
        std::fs::write(dir.path().join("secret.png"), b"x").unwrap();
        let (bytes, mime) = read_asset(&ws, "models/part.stl").unwrap();
        assert_eq!(mime, "model/stl");
        assert!(bytes.starts_with(b"solid"));
        assert!(read_asset(&ws, "pic.svg").is_err(), "svg is not previewed");
        assert!(read_asset(&ws, "../secret.png").is_err(), "outside the workspace");
        assert!(read_asset(&ws, "missing.png").is_err());
    }

    #[test]
    fn settings_defaults_are_private() {
        let s = WorkshopSettings::default();
        assert!(s.enabled);
        assert!(!s.orb_enabled, "the orb is opt-in");
        assert!(!s.hand_tracking.enabled, "the camera is off by default");
        assert!(s.validate().is_ok());
        let mut bad = s.clone();
        bad.hand_tracking.sensitivity = 0;
        assert!(bad.validate().is_err());
        let mut bad = s;
        bad.hand_tracking.pinch_threshold = Some(f32::NAN);
        assert!(bad.validate().is_err());
    }

    #[test]
    fn the_hand_model_is_refused_when_missing_or_altered() {
        let dir = tempfile::tempdir().unwrap();
        assert!(!hand_model_status(dir.path()).installed);
        assert!(hand_model_bytes(dir.path()).is_err());
        let d = crate::voice::download::install_dir(dir.path(), &HAND_MODEL);
        std::fs::create_dir_all(&d).unwrap();
        std::fs::write(d.join(HAND_MODEL.file_name), b"not the model").unwrap();
        assert!(hand_model_bytes(dir.path()).is_err(), "hash mismatch is refused");
    }
}
