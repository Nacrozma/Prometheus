//! Real-engine validation (ignored by default; runs in CI, `atlas-voice-engines.yml`).
//!
//! Downloads the genuine pinned artifacts from their public sources, verifies them, synthesises
//! speech with sherpa-onnx + a Piper voice, transcribes that speech with whisper.cpp, and writes a
//! benchmark report (and the synthesised sample) to `ATLAS_VOICE_BENCH_OUT`. No microphone or
//! speaker is involved: this proves the engines, downloads and process handling on the CI machine,
//! not the owner's audio hardware.

use atlas_core::credentials::MemorySecrets;
use atlas_core::events::RecordingBus;
use atlas_core::voice::{catalog, wav, BENCHMARK_PHRASE};
use atlas_core::{Atlas, AtlasConfig};
use std::sync::Arc;
use std::time::{Duration, Instant};

#[tokio::test]
#[ignore = "downloads and runs the real speech engines (hundreds of MB); run in CI"]
async fn real_engines_speak_and_understand_and_report_benchmarks() {
    let keep = std::env::var("ATLAS_VOICE_BENCH_DATA").ok();
    let tmp = tempfile::tempdir().unwrap();
    let data = keep.map(std::path::PathBuf::from).unwrap_or_else(|| tmp.path().to_path_buf());
    let out = std::path::PathBuf::from(std::env::var("ATLAS_VOICE_BENCH_OUT").unwrap_or_else(|_| tmp.path().join("out").to_string_lossy().into_owned()));
    std::fs::create_dir_all(&out).unwrap();
    let a = Atlas::new(AtlasConfig {
        db_path: None,
        secrets: Arc::new(MemorySecrets::default()),
        bus: Arc::new(RecordingBus::default()),
        factory: None,
        version: "voice-bench".into(),
        data_dir: Some(data.clone()),
    })
    .unwrap();

    let models: Vec<String> = std::env::var("VOICE_BENCH_MODELS").unwrap_or_else(|_| "base".into()).split(',').map(|m| format!("stt-whisper-{}", m.trim())).collect();
    let tts_engine = catalog::engine(catalog::ArtifactKind::TtsEngine).expect("a speech output engine for this platform");
    let stt_engine = catalog::engine(catalog::ArtifactKind::SttEngine);
    let mut ids: Vec<String> = vec![tts_engine.id.into(), catalog::default_voice().id.into()];
    if let Some(e) = stt_engine {
        ids.push(e.id.into());
        ids.extend(models.iter().cloned());
    }
    let mut downloads = vec![];
    for id in &ids {
        let t = Instant::now();
        let mut last = 0u64;
        a.voice_install(id, &mut |p| {
            if let atlas_core::voice::download::Progress::Downloading { received, .. } = p {
                last = received;
            }
        })
        .await
        .unwrap_or_else(|e| panic!("install {id}: {e}"));
        assert!(a.voice_verify(id).unwrap().is_empty(), "{id} files match their hashes");
        downloads.push(serde_json::json!({"id": id, "bytes": last, "seconds": t.elapsed().as_secs_f64()}));
        println!("installed {id} ({} MB) in {:.1}s", last / 1_000_000, t.elapsed().as_secs_f64());
    }
    let status = a.voice_status().unwrap();
    assert!(status.tts_ready, "speech output ready");
    println!("hardware: {:?}", status.hardware);

    // Real synthesis: speech-like output, faster speed gives shorter audio.
    let t = Instant::now();
    let normal = wav::decode(&a.voice_synthesize(BENCHMARK_PHRASE, Some(1.0)).await.unwrap()).unwrap();
    let cold_ms = t.elapsed().as_millis();
    let t = Instant::now();
    let again = wav::decode(&a.voice_synthesize(BENCHMARK_PHRASE, Some(1.0)).await.unwrap()).unwrap();
    let warm_ms = t.elapsed().as_millis();
    let fast = wav::decode(&a.voice_synthesize(BENCHMARK_PHRASE, Some(1.5)).await.unwrap()).unwrap();
    assert!(normal.duration_ms() > 2_000 && normal.rms() > 0.02, "real speech: {} ms, rms {}", normal.duration_ms(), normal.rms());
    assert_eq!(normal.sample_rate, again.sample_rate);
    assert!(fast.duration_ms() < normal.duration_ms(), "speed 1.5 is shorter");
    std::fs::write(out.join("atlas-voice-sample.wav"), wav::encode(&normal)).unwrap();
    println!("synthesis: {} ms of audio, first call {cold_ms} ms, second {warm_ms} ms", normal.duration_ms());

    // Stopping a real synthesis is prompt and leaves no files.
    let a2 = a.clone();
    let long = "This is a long sentence that keeps going so that the engine has real work to do while we stop it. ".repeat(6);
    let h = tokio::spawn(async move { a2.voice_synthesize(&long, Some(1.0)).await });
    tokio::time::sleep(Duration::from_millis(150)).await;
    a.voice_stop_speech();
    let r = tokio::time::timeout(Duration::from_secs(5), h).await.expect("stop is prompt").unwrap();
    assert!(r.is_err(), "cancelled synthesis returns an error, not audio");
    assert_eq!(a.voice_status().unwrap().temp_audio_files, 0);

    // Real recognition of the real synthesised speech, for each installed model.
    let mut report = serde_json::json!({
        "platform": catalog::current_platform(),
        "hardware": status.hardware,
        "downloads": downloads,
        "voice": catalog::default_voice().id,
        "synthesis": {"audio_ms": normal.duration_ms(), "first_call_ms": cold_ms, "second_call_ms": warm_ms, "real_time_factor": warm_ms as f64 / normal.duration_ms() as f64},
    });
    if stt_engine.is_some() {
        assert!(status.stt_ready);
        let bench = a.voice_benchmark().await.unwrap();
        for m in &bench.models {
            println!("{}: {} ms ({:.2}× real time), {:.0}% words: \"{}\"", m.name, m.elapsed_ms, m.real_time_factor, m.word_accuracy * 100.0, m.transcript);
        }
        let base = bench.models.iter().find(|m| m.id == "stt-whisper-base").or(bench.models.first()).expect("a model ran");
        assert!(base.word_accuracy >= 0.7, "recognition understood the synthesised phrase: {base:?}");
        report["recognition"] = serde_json::to_value(&bench.models).unwrap();
        // The full round trip through the app's transcription entry point (16 kHz, raw bytes).
        let pcm16 = wav::resample(&normal, 16_000);
        let bytes: Vec<u8> = pcm16.samples.iter().flat_map(|s| s.to_le_bytes()).collect();
        let t = a.voice_transcribe(&bytes, 16_000, false).await.unwrap();
        assert!(!t.text.is_empty());
        report["transcribe_entry_point"] = serde_json::json!({"text": t.text, "elapsed_ms": t.elapsed_ms});
    } else {
        report["recognition"] = serde_json::json!("not available on this platform (whisper.cpp publishes Windows binaries only)");
    }
    assert_eq!(a.voice_status().unwrap().temp_audio_files, 0, "no temporary audio left behind");
    let pretty = serde_json::to_string_pretty(&report).unwrap();
    std::fs::write(out.join("voice-benchmark.json"), &pretty).unwrap();
    println!("{pretty}");
}

/// The wake word with the real keyword spotter: the genuine sherpa-onnx engine (its C API loaded
/// in-process) and the pinned model, fed speech synthesised by the real voices through the same
/// entry point the window uses (`wake_feed`, 100 ms blocks). Synthetic speech, not a person in a
/// room: this proves loading, decoding and the thresholds on the CI machine, not the owner's
/// microphone. Writes `wake-word.json` next to the voice benchmark.
#[tokio::test]
#[ignore = "downloads the real speech engine, two voices and the wake-word model; run in CI"]
async fn real_wake_word_hears_atlas_in_synthesised_speech() {
    use atlas_core::presence::{PresenceEvent, TalkSource};
    let tmp = tempfile::tempdir().unwrap();
    let out = std::path::PathBuf::from(std::env::var("ATLAS_VOICE_BENCH_OUT").unwrap_or_else(|_| tmp.path().join("out").to_string_lossy().into_owned()));
    std::fs::create_dir_all(&out).unwrap();
    let a = Atlas::new(AtlasConfig {
        db_path: None,
        secrets: Arc::new(MemorySecrets::default()),
        bus: Arc::new(RecordingBus::default()),
        factory: None,
        version: "wake-bench".into(),
        data_dir: Some(tmp.path().join("data")),
    })
    .unwrap();
    let engine = catalog::engine(catalog::ArtifactKind::TtsEngine).expect("a speech engine for this platform");
    let voices = ["voice-en_GB-alba-medium", "voice-en_US-lessac-medium"];
    for id in [engine.id, catalog::WAKE_MODEL_ID].into_iter().chain(voices) {
        a.voice_install(id, &mut |_| {}).await.unwrap_or_else(|e| panic!("install {id}: {e}"));
        assert!(a.voice_verify(id).unwrap().is_empty(), "{id} files match their hashes");
    }
    let mut s = a.settings().unwrap();
    s.presence.wake_word = true;
    s.presence.wake_cooldown_ms = 500;
    a.update_settings(s).unwrap();
    let st = a.wake_status().unwrap();
    assert!(st.active, "{st:?}");

    const POSITIVE: [&str; 5] = ["Atlas, what is on my list today?", "Atlas. Read me the last message.", "Hey Atlas, start a focus session.", "Atlas, remind me at five.", "Okay. Atlas, open the workshop."];
    const ORDINARY: [&str; 4] = [
        "The meeting moved to Thursday afternoon, so I will send the notes after lunch.",
        "Please water the plants and check whether the parcel arrived this morning.",
        "We should compare the two quotes before we decide on the new laptop.",
        "It rained all weekend, but the forecast for next week looks much better.",
    ];
    const DECOY: [&str; 3] = ["At last, the report is finished.", "That was a battle for us all.", "The outlet is on the left side."];

    let mut rows = vec![];
    let (mut heard, mut positives, mut ordinary_false, mut decoy_false) = (0, 0, 0, 0);
    for voice in voices {
        let mut vs = a.settings().unwrap();
        vs.voice.tts_voice = Some(voice.into());
        a.update_settings(vs).unwrap();
        for (kind, text) in POSITIVE.iter().map(|t| ("positive", *t)).chain(ORDINARY.iter().map(|t| ("ordinary", *t))).chain(DECOY.iter().map(|t| ("decoy", *t))) {
            let speech = wav::resample(&wav::decode(&a.voice_synthesize(text, Some(1.0)).await.unwrap()).unwrap(), 16_000);
            // Half a second of quiet either side, as between sentences.
            let mut samples = vec![0i16; 8_000];
            samples.extend_from_slice(&speech.samples);
            samples.extend(std::iter::repeat_n(0i16, 8_000));
            let bytes: Vec<u8> = samples.iter().flat_map(|s| s.to_le_bytes()).collect();
            let mut detected = false;
            for block in bytes.chunks(3_200) {
                let r = a.wake_feed(block, 16_000).unwrap();
                if r.detected {
                    detected = true;
                    // What the window does next, so the next sentence starts from idle.
                    a.presence_event(&PresenceEvent::ListenStart { source: TalkSource::Wake }).unwrap();
                    a.presence_event(&PresenceEvent::ListenCancel).unwrap();
                }
            }
            tokio::time::sleep(Duration::from_millis(550)).await; // past the cooldown
            match kind {
                "positive" => {
                    positives += 1;
                    heard += detected as u32;
                }
                "ordinary" => ordinary_false += detected as u32,
                _ => decoy_false += detected as u32,
            }
            println!("{voice} {kind:8} {} {text}", if detected { "WAKE" } else { "-   " });
            rows.push(serde_json::json!({"voice": voice, "kind": kind, "text": text, "detected": detected}));
        }
    }
    let stats = a.wake_status().unwrap().stats;
    let report = serde_json::json!({
        "platform": catalog::current_platform(),
        "engine": a.wake_status().unwrap().engine,
        "sensitivity": "balanced",
        "detected": heard, "positives": positives,
        "ordinary_false_wakes": ordinary_false, "ordinary_sentences": ORDINARY.len() * voices.len(),
        "decoy_false_wakes": decoy_false, "decoy_sentences": DECOY.len() * voices.len(),
        "audio_seconds": stats.audio_seconds,
        "ms_per_100ms_median": stats.ms_per_100ms_median,
        "ms_per_100ms_p95": stats.ms_per_100ms_p95,
        "load_percent": stats.load_percent,
        "rows": rows,
        "note": "Synthetic speech (Piper voices), no microphone or room: detection on real voices differs.",
    });
    let pretty = serde_json::to_string_pretty(&report).unwrap();
    std::fs::write(out.join("wake-word.json"), &pretty).unwrap();
    println!("{pretty}");
    assert!(heard * 10 >= positives * 6, "the real spotter hears “ATLAS” in most synthesised requests: {heard}/{positives}");
    assert_eq!(ordinary_false, 0, "ordinary speech never wakes ATLAS");
    assert!(stats.ms_per_100ms_p95.unwrap() < 50.0, "keeps up with the microphone: {stats:?}");
}
