//! The wake word, as the core runs it.
//!
//! The window captures the microphone (the same stream, device and echo cancellation as talking)
//! and, while the wake word is on, sends short blocks of 16 kHz audio here. The core decides
//! everything else: it refuses audio while the wake word is off or Private mode is on, runs the
//! keyword spotter, ignores repeats inside the cooldown and anything heard while ATLAS is speaking,
//! moves Presence to `wake_detected` and keeps the counts the diagnostics show. Blocks are decoded
//! in memory and dropped; nothing is stored, logged or sent.

use crate::app::Atlas;
use crate::error::{AtlasError, Result};
use crate::events::{notify, Topic};
use crate::presence::{Playback, PresenceEvent, PresenceSnapshot};
use crate::voice::kws::{KeywordSpotter, Sensitivity, SAMPLE_RATE};
use crate::voice::ArtifactStatus;
use serde::Serialize;
use serde_json::json;
use std::collections::VecDeque;
use std::sync::Mutex;
use std::time::Instant;

/// Longest block accepted in one call (one second).
pub const MAX_BLOCK_SAMPLES: usize = SAMPLE_RATE as usize;
/// Processing times kept for the median and 95th percentile.
const TIMING_WINDOW: usize = 600;

#[derive(Debug, Clone, Default, Serialize, PartialEq)]
pub struct WakeStats {
    /// Audio analysed since the counts were reset.
    pub audio_seconds: f64,
    pub detections: u64,
    /// Heard again inside the cooldown after a wake.
    pub ignored_cooldown: u64,
    /// Heard while ATLAS was speaking (talking over ATLAS arrives in a later phase).
    pub ignored_speaking: u64,
    /// Heard while the microphone was already in use for a request.
    pub ignored_busy: u64,
    /// Wakes followed by a request, and wakes followed by silence (likely false wakes).
    pub with_request: u64,
    pub no_request: u64,
    pub last_detection_at: Option<String>,
    /// Processing time per 100 ms of audio, over the recent blocks.
    pub ms_per_100ms_median: Option<f64>,
    pub ms_per_100ms_p95: Option<f64>,
    /// Processing time as a share of the audio's own duration (CPU use of one core, roughly).
    pub load_percent: Option<f64>,
}

#[derive(Default)]
struct Inner {
    spotter: Option<(Sensitivity, Box<dyn KeywordSpotter>)>,
    engine: Option<&'static str>,
    last_wake: Option<Instant>,
    stats: WakeStats,
    /// (processing ms, audio ms) of recent blocks.
    timing: VecDeque<(f64, f64)>,
    error: Option<String>,
}

#[derive(Default)]
pub struct WakeMonitor {
    inner: Mutex<Inner>,
}

impl WakeMonitor {
    /// Release the spotter (and the memory its model holds). The next block loads it again.
    pub fn unload(&self) {
        if let Ok(mut i) = self.inner.lock() {
            i.spotter = None;
            i.engine = None;
            i.error = None;
        }
    }

    fn stats(&self) -> WakeStats {
        let i = self.inner.lock().expect("wake");
        let mut s = i.stats.clone();
        if !i.timing.is_empty() {
            let mut per100: Vec<f64> = i.timing.iter().map(|(p, a)| if *a > 0.0 { p * 100.0 / a } else { 0.0 }).collect();
            per100.sort_by(|a, b| a.total_cmp(b));
            let q = |f: f64| per100[((per100.len() - 1) as f64 * f).round() as usize];
            s.ms_per_100ms_median = Some(round3(q(0.5)));
            s.ms_per_100ms_p95 = Some(round3(q(0.95)));
            let (p, a) = i.timing.iter().fold((0.0, 0.0), |(p, a), (x, y)| (p + x, a + y));
            s.load_percent = (a > 0.0).then(|| round3(p * 100.0 / a));
        }
        s
    }
}

fn round3(x: f64) -> f64 {
    (x * 1000.0).round() / 1000.0
}

#[derive(Debug, Clone, Serialize)]
pub struct WakeStatus {
    /// The owner turned the wake word on.
    pub enabled: bool,
    pub private: bool,
    /// The conversation mode; push-to-talk keeps the wake word from listening.
    pub mode: crate::presence::ConversationMode,
    pub sensitivity: Sensitivity,
    pub cooldown_ms: u32,
    pub model: ArtifactStatus,
    /// The speech engine whose library runs the spotter is installed.
    pub engine_ready: bool,
    /// The model and engine are installed, so the wake word can run.
    pub ready: bool,
    /// The window should be monitoring now: on, ready and not Private.
    pub active: bool,
    /// Why it cannot run, in plain words, when it is on but cannot.
    pub blocked: Option<String>,
    /// The spotter is loaded in memory.
    pub loaded: bool,
    pub engine: Option<String>,
    pub error: Option<String>,
    pub fixtures: bool,
    pub stats: WakeStats,
}

#[derive(Debug, Clone, Serialize)]
pub struct WakeFeed {
    /// The wake word was heard and accepted: start listening for the request.
    pub detected: bool,
    /// The wake word was heard but not acted on, and why.
    pub ignored: Option<&'static str>,
    pub presence: PresenceSnapshot,
}

impl Atlas {
    pub fn wake_status(&self) -> Result<WakeStatus> {
        let s = self.settings()?;
        let p = &s.presence;
        let model = self.voice.wake_model_status();
        let model_ok = model.state == crate::voice::download::InstallState::Installed;
        let engine_ready = self.voice.wake_engine_ready();
        let ready = model_ok && engine_ready;
        let blocked = if !p.wake_word {
            None
        } else if p.private {
            Some("Private mode is on, so the microphone is off.".to_string())
        } else if !p.mode.allows_wake_word() {
            Some("Push-to-talk mode: the wake word waits until you choose Hands-free or Review.".to_string())
        } else if !self.voice.wake_supported() {
            Some("The wake word is not available on this platform yet.".to_string())
        } else if !model_ok {
            Some("Download the wake-word model first (about 17 MB).".to_string())
        } else if !engine_ready {
            Some("The wake word runs on the speech output engine: set up speech output in Settings → Voice.".to_string())
        } else {
            None
        };
        let (loaded, engine, error) = {
            let i = self.wake.inner.lock().expect("wake");
            (i.spotter.is_some(), i.engine.map(String::from), i.error.clone())
        };
        Ok(WakeStatus {
            enabled: p.wake_word,
            private: p.private,
            mode: p.mode,
            sensitivity: p.wake_sensitivity,
            cooldown_ms: p.wake_cooldown_ms,
            model,
            engine_ready,
            ready,
            active: p.wake_word && ready && !p.private && p.mode.allows_wake_word(),
            blocked,
            loaded,
            engine,
            error,
            fixtures: self.voice.fixtures(),
            stats: self.wake.stats(),
        })
    }

    /// Analyse one block of 16 kHz, 16-bit little-endian mono audio. Blocking (the first block
    /// loads the model): call it from a blocking thread.
    pub fn wake_feed(&self, pcm_le: &[u8], sample_rate: u32) -> Result<WakeFeed> {
        let s = self.settings()?;
        let p = &s.presence;
        if p.private {
            self.wake.unload();
            return Err(AtlasError::PermissionDenied("Private mode is on, so the microphone is off. Turn Private mode off to use the wake word.".into()));
        }
        if !p.wake_word {
            self.wake.unload();
            return Err(AtlasError::PermissionDenied("the wake word is off".into()));
        }
        if !p.mode.allows_wake_word() {
            self.wake.unload();
            return Err(AtlasError::PermissionDenied("push-to-talk mode: the wake word does not listen".into()));
        }
        if sample_rate != SAMPLE_RATE {
            return Err(AtlasError::Validation(format!("wake-word audio must be {SAMPLE_RATE} Hz")));
        }
        if pcm_le.len() % 2 != 0 || pcm_le.len() / 2 > MAX_BLOCK_SAMPLES {
            return Err(AtlasError::Validation("wake-word audio must be whole 16-bit samples, at most one second at a time".into()));
        }
        let samples: Vec<f32> = pcm_le.chunks_exact(2).map(|b| i16::from_le_bytes([b[0], b[1]]) as f32 / 32768.0).collect();
        let audio_ms = samples.len() as f64 * 1000.0 / SAMPLE_RATE as f64;

        // Load the spotter (first block, or after the sensitivity changed) without holding the lock,
        // so the status can be read meanwhile.
        let loaded = self.wake.inner.lock().expect("wake").spotter.as_ref().map(|(sens, _)| *sens);
        if loaded != Some(p.wake_sensitivity) {
            let built = self.voice.wake_spotter(p.wake_sensitivity);
            let mut i = self.wake.inner.lock().expect("wake");
            match built {
                Ok(sp) => {
                    i.engine = Some(sp.name());
                    i.spotter = Some((p.wake_sensitivity, sp));
                    i.error = None;
                }
                Err(e) => {
                    i.spotter = None;
                    i.error = Some(e.to_string());
                    return Err(e);
                }
            }
        }
        let heard = {
            let mut i = self.wake.inner.lock().expect("wake");
            let t0 = Instant::now();
            let heard = i.spotter.as_mut().map(|(_, sp)| sp.accept(&samples)).unwrap_or(false);
            let ms = t0.elapsed().as_secs_f64() * 1000.0;
            i.timing.push_back((ms, audio_ms));
            while i.timing.len() > TIMING_WINDOW {
                i.timing.pop_front();
            }
            i.stats.audio_seconds = round3(i.stats.audio_seconds + audio_ms / 1000.0);
            heard
        };

        let activity = self.presence_activity();
        let snap = self.presence.snapshot(activity)?;
        if !heard {
            return Ok(WakeFeed { detected: false, ignored: None, presence: snap });
        }
        let ignore = |why: &'static str, wake: &WakeMonitor, snap: PresenceSnapshot| {
            let mut i = wake.inner.lock().expect("wake");
            match why {
                "cooldown" => i.stats.ignored_cooldown += 1,
                "speaking" => i.stats.ignored_speaking += 1,
                _ => i.stats.ignored_busy += 1,
            }
            Ok(WakeFeed { detected: false, ignored: Some(why), presence: snap })
        };
        let in_cooldown = self.wake.inner.lock().expect("wake").last_wake.is_some_and(|t| t.elapsed().as_millis() < p.wake_cooldown_ms as u128);
        if in_cooldown {
            return ignore("cooldown", &self.wake, snap);
        }
        if matches!(snap.playback, Playback::Speaking | Playback::Interrupted) {
            return ignore("speaking", &self.wake, snap);
        }
        match self.presence.apply(&PresenceEvent::Wake, activity) {
            Ok(snap) => {
                {
                    let mut i = self.wake.inner.lock().expect("wake");
                    i.last_wake = Some(Instant::now());
                    i.stats.detections += 1;
                    i.stats.last_detection_at = Some(chrono::Utc::now().to_rfc3339_opts(chrono::SecondsFormat::Secs, true));
                    if let Some((_, sp)) = i.spotter.as_mut() {
                        sp.reset();
                    }
                }
                notify(&self.bus, Topic::Presence, None);
                Ok(WakeFeed { detected: true, ignored: None, presence: snap })
            }
            Err(AtlasError::Conflict(_)) => ignore("busy", &self.wake, snap),
            Err(e) => Err(e),
        }
    }

    /// The window reports what followed a wake: a request, or silence (a likely false wake).
    pub fn wake_outcome(&self, request: bool) {
        if let Ok(mut i) = self.wake.inner.lock() {
            if request {
                i.stats.with_request += 1;
            } else {
                i.stats.no_request += 1;
            }
        }
    }

    pub fn wake_reset_stats(&self) -> Result<WakeStatus> {
        if let Ok(mut i) = self.wake.inner.lock() {
            i.stats = WakeStats::default();
            i.timing.clear();
        }
        crate::audit::record(&self.db, "presence.wake_stats_reset", "info", None, None, json!({}));
        self.wake_status()
    }
}
