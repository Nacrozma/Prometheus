//! The wake word in the core: off by default, refused in Private mode, the model and engine required
//! (installed through the verified download path), detection through the test-build stand-in
//! spotter, the cooldown, what is ignored while speaking or already listening, and the counts.

use atlas_core::credentials::MemorySecrets;
use atlas_core::error::AtlasError;
use atlas_core::events::RecordingBus;
use atlas_core::presence::{PresenceEvent, PresenceState, TalkSource};
use atlas_core::voice::kws::Sensitivity;
use atlas_core::voice::{catalog, Override};
use atlas_core::{Atlas, AtlasConfig};
use sha2::{Digest, Sha256};
use std::sync::Arc;
use wiremock::matchers::{method, path};
use wiremock::{Mock, MockServer, ResponseTemplate};

fn atlas(dir: &std::path::Path) -> Arc<Atlas> {
    Atlas::new(AtlasConfig {
        db_path: None,
        secrets: Arc::new(MemorySecrets::default()),
        bus: Arc::new(RecordingBus::default()),
        factory: None,
        version: "test".into(),
        data_dir: Some(dir.to_path_buf()),
    })
    .unwrap()
}

fn tar_bz2(entries: &[(&str, &[u8])]) -> Vec<u8> {
    let enc = bzip2::write::BzEncoder::new(Vec::new(), bzip2::Compression::fast());
    let mut b = tar::Builder::new(enc);
    for (p, data) in entries {
        let mut h = tar::Header::new_gnu();
        h.set_size(data.len() as u64);
        h.set_mode(0o644);
        h.set_cksum();
        b.append_data(&mut h, p, *data).unwrap();
    }
    b.into_inner().unwrap().finish().unwrap()
}

async fn install(a: &Atlas, server: &MockServer, id: &str, body: Vec<u8>) {
    let route = format!("/{id}.tar.bz2");
    Mock::given(method("GET")).and(path(route.clone())).respond_with(ResponseTemplate::new(200).set_body_bytes(body.clone())).mount(server).await;
    a.voice.set_override(id, Override { url: format!("{}{route}", server.uri()), sha256: hex::encode(Sha256::digest(&body)), bytes: body.len() as u64 + 2_000_000 });
    a.voice_install(id, &mut |_| {}).await.unwrap();
}

/// 16-bit little-endian samples of a tone (the stand-in spotter's "keyword" is 880 Hz).
fn tone(hz: f32, ms: u32) -> Vec<u8> {
    (0..16 * ms).flat_map(|i| (((2.0 * std::f32::consts::PI * hz * i as f32 / 16_000.0).sin() * 0.3 * 32767.0) as i16).to_le_bytes()).collect()
}

/// Feed audio in 100 ms blocks, as the window does; returns how many blocks reported a wake.
fn feed(a: &Atlas, pcm: &[u8]) -> (usize, Vec<&'static str>) {
    let mut detected = 0;
    let mut ignored = vec![];
    for block in pcm.chunks(3_200) {
        let r = a.wake_feed(block, 16_000).unwrap();
        detected += r.detected as usize;
        ignored.extend(r.ignored);
    }
    (detected, ignored)
}

fn set(a: &Atlas, f: impl FnOnce(&mut atlas_core::presence::PresenceSettings)) {
    let mut s = a.settings().unwrap();
    f(&mut s.presence);
    a.update_settings(s).unwrap();
}

#[tokio::test]
async fn the_wake_word_is_off_by_default_needs_its_files_and_is_refused_in_private_mode() {
    let dir = tempfile::tempdir().unwrap();
    let a = atlas(dir.path());
    a.voice.use_fixtures(true);
    let st = a.wake_status().unwrap();
    assert!(!st.enabled && !st.active && st.blocked.is_none());
    assert_eq!(st.sensitivity, Sensitivity::Balanced);
    assert_eq!(st.cooldown_ms, 2_000);
    assert!(matches!(a.wake_feed(&tone(880.0, 100), 16_000), Err(AtlasError::PermissionDenied(_))), "off: audio is refused");

    set(&a, |p| p.wake_word = true);
    let st = a.wake_status().unwrap();
    assert!(st.enabled && !st.ready && !st.active);
    assert!(st.blocked.unwrap().contains("Download the wake-word model"));
    assert!(matches!(a.wake_feed(&tone(880.0, 100), 16_000), Err(AtlasError::NotFound(_))), "no model: nothing pretends to listen");

    let server = MockServer::start().await;
    let model = tar_bz2(&[("kws/tokens.txt", "<blk> 0\n▁AT 1\nLA 2\nS 3\n".as_bytes()), ("kws/encoder.int8.onnx", b"stand-in")]);
    install(&a, &server, catalog::WAKE_MODEL_ID, model).await;
    if catalog::engine(catalog::ArtifactKind::TtsEngine).is_some() {
        let st = a.wake_status().unwrap();
        assert!(st.blocked.unwrap().contains("speech output engine"), "the spotter runs on the speech engine");
        let engine = catalog::engine(catalog::ArtifactKind::TtsEngine).unwrap();
        install(&a, &server, engine.id, tar_bz2(&[("pkg/lib/blob", b"stand-in engine")])).await;
    }
    let st = a.wake_status().unwrap();
    assert!(st.ready && st.active && st.blocked.is_none(), "{st:?}");

    // Private mode: refused, the spotter released, and the status says why.
    feed(&a, &tone(180.0, 300));
    assert!(a.wake_status().unwrap().loaded);
    a.set_private_mode(true).unwrap();
    let st = a.wake_status().unwrap();
    assert!(!st.active && !st.loaded);
    assert!(st.blocked.unwrap().contains("Private mode"));
    assert!(matches!(a.wake_feed(&tone(880.0, 100), 16_000), Err(AtlasError::PermissionDenied(_))));
    a.set_private_mode(false).unwrap();

    // Badly formed audio is refused before it reaches the spotter.
    assert!(matches!(a.wake_feed(&tone(880.0, 100), 48_000), Err(AtlasError::Validation(_))));
    assert!(matches!(a.wake_feed(&[0u8; 3], 16_000), Err(AtlasError::Validation(_))));
    assert!(matches!(a.wake_feed(&tone(180.0, 1_200), 16_000), Err(AtlasError::Validation(_))), "at most one second per block");

    // Removing voice files releases the spotter first (a loaded library cannot be deleted on Windows).
    feed(&a, &tone(180.0, 200));
    assert!(a.wake_status().unwrap().loaded);
    a.voice_remove(catalog::WAKE_MODEL_ID).unwrap();
    assert!(!a.wake_status().unwrap().loaded);
    assert!(!a.wake_status().unwrap().ready);
}

#[tokio::test]
async fn a_wake_moves_presence_once_and_repeats_speech_and_busy_moments_are_ignored_and_counted() {
    let dir = tempfile::tempdir().unwrap();
    let a = atlas(dir.path());
    a.voice.use_fixtures(true);
    let server = MockServer::start().await;
    install(&a, &server, catalog::WAKE_MODEL_ID, tar_bz2(&[("kws/tokens.txt", b"x 0")])).await;
    if let Some(engine) = catalog::engine(catalog::ArtifactKind::TtsEngine) {
        install(&a, &server, engine.id, tar_bz2(&[("pkg/lib/blob", b"stand-in engine")])).await;
    }
    set(&a, |p| {
        p.wake_word = true;
        p.wake_cooldown_ms = 500;
    });

    // Ordinary sound: nothing.
    assert_eq!(feed(&a, &tone(180.0, 1_000)).0, 0);
    // The keyword: one wake, Presence shows it, and listening for the request is accepted.
    assert_eq!(feed(&a, &tone(880.0, 600)).0, 1);
    assert_eq!(a.presence_status().unwrap().state, PresenceState::WakeDetected);
    a.presence_event(&PresenceEvent::ListenStart { source: TalkSource::Wake }).unwrap();
    assert_eq!(a.presence_status().unwrap().state, PresenceState::Listening);

    // Heard again at once: inside the cooldown, ignored and counted.
    feed(&a, &vec![0u8; 6_400]);
    let (n, why) = feed(&a, &tone(880.0, 500));
    assert_eq!((n, why.as_slice()), (0, ["cooldown"].as_slice()));
    // After the cooldown, while still listening: busy, ignored.
    std::thread::sleep(std::time::Duration::from_millis(550));
    feed(&a, &vec![0u8; 6_400]);
    assert_eq!(feed(&a, &tone(880.0, 500)).1, vec!["busy"]);
    a.presence_event(&PresenceEvent::ListenCancel).unwrap();
    a.wake_outcome(false);

    // While ATLAS is speaking (its own voice could say the name): ignored.
    std::thread::sleep(std::time::Duration::from_millis(550));
    a.presence_event(&PresenceEvent::SpeakStart).unwrap();
    feed(&a, &vec![0u8; 6_400]);
    assert_eq!(feed(&a, &tone(880.0, 500)).1, vec!["speaking"]);
    a.presence_event(&PresenceEvent::SpeakEnd).unwrap();

    // Idle again: a second real wake.
    feed(&a, &vec![0u8; 6_400]);
    assert_eq!(feed(&a, &tone(880.0, 500)).0, 1);
    a.wake_outcome(true);

    let st = a.wake_status().unwrap();
    let s = &st.stats;
    assert_eq!((s.detections, s.ignored_cooldown, s.ignored_busy, s.ignored_speaking), (2, 1, 1, 1), "{s:?}");
    assert_eq!((s.with_request, s.no_request), (1, 1));
    assert!(s.audio_seconds > 4.0 && s.last_detection_at.is_some());
    assert!(s.ms_per_100ms_median.is_some() && s.load_percent.is_some());
    assert_eq!(st.engine.as_deref(), Some("test-build stand-in (880 Hz tone)"));

    // A wake the window never followed up does not block the next one for good.
    a.presence_event(&PresenceEvent::ListenCancel).unwrap();
    let reset = a.wake_reset_stats().unwrap();
    assert_eq!(reset.stats.detections, 0);
}

#[test]
fn wake_settings_are_validated_and_old_settings_files_get_the_defaults() {
    let a = Atlas::new(AtlasConfig {
        db_path: None,
        secrets: Arc::new(MemorySecrets::default()),
        bus: Arc::new(RecordingBus::default()),
        factory: None,
        version: "test".into(),
        data_dir: None,
    })
    .unwrap();
    for bad in [0, 499, 10_001] {
        let mut s = a.settings().unwrap();
        s.presence.wake_cooldown_ms = bad;
        assert!(a.update_settings(s).is_err(), "{bad} ms must be refused");
    }
    let mut s = a.settings().unwrap();
    s.presence.wake_sensitivity = Sensitivity::High;
    s.presence.wake_cooldown_ms = 3_000;
    let saved = a.update_settings(s).unwrap();
    assert_eq!((saved.presence.wake_sensitivity, saved.presence.wake_cooldown_ms), (Sensitivity::High, 3_000));
    // A Phase B settings object (no wake fields) still reads, with the wake word off.
    let p: atlas_core::presence::PresenceSettings = serde_json::from_str(r#"{"private":false,"talk_shortcut_enabled":true,"talk_shortcut":"Ctrl+Shift+Space"}"#).unwrap();
    assert!(!p.wake_word && p.wake_cooldown_ms == 2_000 && p.wake_sensitivity == Sensitivity::Balanced);
}

#[tokio::test]
async fn push_to_talk_keeps_the_wake_word_from_listening_and_mode_changes_are_recorded() {
    let dir = tempfile::tempdir().unwrap();
    let a = atlas(dir.path());
    a.voice.use_fixtures(true);
    let server = MockServer::start().await;
    install(&a, &server, catalog::WAKE_MODEL_ID, tar_bz2(&[("kws/tokens.txt", b"x 0")])).await;
    if let Some(engine) = catalog::engine(catalog::ArtifactKind::TtsEngine) {
        install(&a, &server, engine.id, tar_bz2(&[("pkg/lib/blob", b"stand-in engine")])).await;
    }
    use atlas_core::presence::ConversationMode;
    assert_eq!(a.settings().unwrap().presence.mode, ConversationMode::Review, "reviewing is the default");
    set(&a, |p| {
        p.wake_word = true;
        p.mode = ConversationMode::HandsFree;
    });
    assert!(a.wake_status().unwrap().active);
    assert!(a.settings().unwrap().voice.auto_send, "kept in step for older readers");
    assert_eq!(feed(&a, &tone(880.0, 600)).0, 1);
    assert!(a.wake_status().unwrap().loaded);

    // Push-to-talk: the wake word is still on, but does not listen, and the core refuses its audio.
    set(&a, |p| p.mode = ConversationMode::PushToTalk);
    let st = a.wake_status().unwrap();
    assert!(st.enabled && !st.active && !st.loaded, "{st:?}");
    assert!(st.blocked.unwrap().contains("Push-to-talk"));
    assert!(matches!(a.wake_feed(&tone(880.0, 100), 16_000), Err(AtlasError::PermissionDenied(_))));

    // Review: it listens again; review does not send automatically.
    set(&a, |p| p.mode = ConversationMode::Review);
    assert!(a.wake_status().unwrap().active);
    assert!(!a.settings().unwrap().voice.auto_send);
    let modes: Vec<String> = atlas_core::audit::recent(&a.db, 100, None)
        .unwrap()
        .into_iter()
        .filter(|e| e.kind == "presence.mode_changed")
        .map(|e| e.detail["mode"].as_str().unwrap_or_default().to_string())
        .collect();
    assert_eq!(modes, ["review", "push_to_talk", "hands_free"], "newest first");
}

#[test]
fn settings_from_before_modes_keep_what_they_did() {
    use atlas_core::presence::ConversationMode;
    use atlas_core::settings::Settings;
    let mut sent: Settings = serde_json::from_str(r#"{"voice":{"enabled":true,"auto_send":true}}"#).unwrap();
    sent.migrate_conversation_mode(r#"{"voice":{"enabled":true,"auto_send":true}}"#);
    assert_eq!(sent.presence.mode, ConversationMode::PushToTalk, "sending automatically was push-to-talk");
    let mut reviewed: Settings = serde_json::from_str(r#"{"voice":{"enabled":true}}"#).unwrap();
    reviewed.migrate_conversation_mode(r#"{"voice":{"enabled":true}}"#);
    assert_eq!(reviewed.presence.mode, ConversationMode::Review);
    // A saved mode is never overwritten by the old flag.
    let raw = r#"{"voice":{"auto_send":true},"presence":{"mode":"hands_free"}}"#;
    let mut chosen: Settings = serde_json::from_str(raw).unwrap();
    chosen.migrate_conversation_mode(raw);
    assert_eq!(chosen.presence.mode, ConversationMode::HandsFree);
    assert!(chosen.presence.acknowledge_wake, "the acknowledgement tone is on by default");
}
