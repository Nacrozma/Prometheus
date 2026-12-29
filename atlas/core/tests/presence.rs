//! Presence (Phase B) through the real `Atlas`: the core owns the voice lifecycle, Private mode is
//! saved and enforced (it survives a restart and refuses recognition whatever the window sends),
//! activity comes from the core's own records, and the two system-wide shortcuts cannot clash.

use atlas_core::credentials::MemorySecrets;
use atlas_core::error::AtlasError;
use atlas_core::events::{RecordingBus, Topic};
use atlas_core::presence::{PresenceEvent as E, PresenceState as S, TalkSource};
use atlas_core::tasks;
use atlas_core::tools::{action_hash, PermissionClass};
use atlas_core::{audit, Atlas, AtlasConfig};
use serde_json::json;
use std::path::Path;
use std::sync::Arc;

fn start(db: &Path, bus: Arc<RecordingBus>) -> Arc<Atlas> {
    Atlas::new(AtlasConfig { db_path: Some(db.to_path_buf()), secrets: Arc::new(MemorySecrets::default()), bus, factory: None, version: "t".into(), data_dir: None }).unwrap()
}

fn listen() -> E {
    E::ListenStart { source: TalkSource::Window }
}

fn presence_events(bus: &RecordingBus) -> usize {
    bus.0.lock().unwrap().iter().filter(|e| e.topic == Topic::Presence).count()
}

#[test]
fn private_mode_is_saved_enforced_audited_and_survives_a_restart() {
    let dir = tempfile::tempdir().unwrap();
    let db = dir.path().join("atlas.db");
    let bus = Arc::new(RecordingBus::default());
    let a = start(&db, bus.clone());
    let s = a.settings().unwrap();
    assert!(!s.presence.private && !s.presence.talk_shortcut_enabled, "nothing is on by default");
    assert_eq!(s.presence.talk_shortcut, "Ctrl+Shift+Space");

    // Listening, then the owner turns Private mode on: the capture is closed at once.
    assert_eq!(a.presence_event(&listen()).unwrap().state, S::Listening);
    let snap = a.set_private_mode(true).unwrap();
    assert_eq!((snap.state, snap.mic_live, snap.can_listen), (S::Private, false, false));
    assert!(a.settings().unwrap().presence.private, "saved with the owner's settings");
    assert!(matches!(a.presence_event(&listen()), Err(AtlasError::PermissionDenied(_))));
    assert!(matches!(a.presence_event(&E::Wake), Err(AtlasError::PermissionDenied(_))));
    // The recording that was in flight can neither be finished nor recognised.
    assert!(matches!(a.presence_event(&E::ListenEnd), Err(AtlasError::Conflict(_))));
    let rt = tokio::runtime::Runtime::new().unwrap();
    let r = rt.block_on(a.voice_transcribe(&[0u8; 3200], 16_000, false));
    assert!(matches!(r, Err(AtlasError::PermissionDenied(_))), "recognition is refused in Private mode: {r:?}");

    let kinds: Vec<String> = audit::recent(&a.db, 50, None).unwrap().into_iter().map(|e| e.kind).collect();
    assert!(kinds.iter().any(|k| k == "presence.private_on"), "{kinds:?}");
    assert!(presence_events(&bus) >= 2, "listening and Private mode were announced");

    // After a restart the microphone is still off until the owner turns Private mode off.
    drop(a);
    let a = start(&db, Arc::new(RecordingBus::default()));
    assert_eq!(a.presence_status().unwrap().state, S::Private);
    assert!(matches!(a.presence_event(&listen()), Err(AtlasError::PermissionDenied(_))));
    a.set_private_mode(false).unwrap();
    assert_eq!(a.presence_event(&listen()).unwrap().state, S::Listening);
    let kinds: Vec<String> = audit::recent(&a.db, 50, None).unwrap().into_iter().map(|e| e.kind).collect();
    assert!(kinds.iter().any(|k| k == "presence.private_off"));
    // Refused events are kept in the diagnostic history, after the restart's own entries.
    assert!(a.presence_history().iter().any(|t| !t.accepted && t.event == "listen_start"));
}

#[test]
fn activity_comes_from_the_cores_records() {
    let dir = tempfile::tempdir().unwrap();
    let a = start(&dir.path().join("atlas.db"), Arc::new(RecordingBus::default()));
    assert_eq!(a.presence_status().unwrap().state, S::Idle);
    // A tool step marked running by the dispatcher is real work.
    let t = tasks::create(&a.db, None, "tidy the folder").unwrap();
    let input = json!({ "text": "x" });
    let step = tasks::add_step(&a.db, &t, "test.echo", "call", &input, PermissionClass::ReadOnly, &action_hash("test.echo", &input)).unwrap();
    tasks::update_step(&a.db, &step, "running", None, None, None, None).unwrap();
    let s = a.presence_status().unwrap();
    assert_eq!((s.state, s.activity.working), (S::Working, 1));
    // Listening comes before background work.
    assert_eq!(a.presence_event(&listen()).unwrap().state, S::Listening);
    a.presence_event(&E::ListenCancel).unwrap();
    tasks::update_step(&a.db, &step, "succeeded", None, None, None, None).unwrap();
    assert_eq!(a.presence_status().unwrap().state, S::Idle);
}

#[test]
fn shortcuts_are_validated_and_cannot_clash() {
    let dir = tempfile::tempdir().unwrap();
    let a = start(&dir.path().join("atlas.db"), Arc::new(RecordingBus::default()));
    let mut s = a.settings().unwrap();
    s.presence.talk_shortcut = "alt + ctrl + t".into();
    s.presence.talk_shortcut_enabled = true;
    let saved = a.update_settings(s).unwrap();
    assert_eq!(saved.presence.talk_shortcut, "Ctrl+Alt+T", "normalised");
    let kinds: Vec<audit::AuditEvent> = audit::recent(&a.db, 50, None).unwrap();
    assert!(kinds.iter().any(|e| e.kind == "desktop.permission_changed" && e.detail["setting"] == "talk_shortcut" && e.detail["enabled"] == true));

    // The same combination for both is refused, even while the summon shortcut is off.
    let mut s = a.settings().unwrap();
    s.desktop.shortcut = "Ctrl+Alt+T".into();
    let e = a.update_settings(s).unwrap_err();
    assert!(e.to_string().contains("must be different"), "{e}");
    // The summon shortcut may not take the talk keys; ordinary typing shortcuts are refused.
    for (summon, talk) in [("Ctrl+Shift+Space", "Ctrl+Alt+T"), ("Ctrl+Alt+Space", "Ctrl+C"), ("Ctrl+Alt+Space", "Alt+F4")] {
        let mut s = a.settings().unwrap();
        s.desktop.shortcut = summon.into();
        s.presence.talk_shortcut = talk.into();
        assert!(a.update_settings(s).is_err(), "{summon} / {talk} must be refused");
    }
    let s = a.settings().unwrap();
    assert_eq!((s.desktop.shortcut.as_str(), s.presence.talk_shortcut.as_str()), ("Ctrl+Alt+Space", "Ctrl+Alt+T"), "refusals change nothing");
}

#[test]
fn settings_written_before_presence_existed_still_load() {
    let old: atlas_core::settings::Settings = serde_json::from_str(r#"{"onboarding_completed":true}"#).unwrap();
    assert!(!old.presence.private && !old.presence.talk_shortcut_enabled);
    assert_eq!(old.presence.talk_shortcut, "Ctrl+Shift+Space");
}
