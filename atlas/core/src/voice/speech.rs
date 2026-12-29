//! What a recording holds before and after recognition: how much of it is speech, whether it was
//! cut off, and whether a transcript looks complete enough to be sent without the owner reading it.
//!
//! * [`analyse`] is a small energy-based voice-activity check on 20 ms frames with an adaptive
//!   noise floor. A recording with no speech is not given to the recogniser at all (Whisper tends
//!   to invent "Thank you." for silence).
//! * [`doubt`] lists reasons not to send a transcript automatically: too little speech, a phrase
//!   recognisers produce from silence or noise, a repetition loop, more words than the speech could
//!   hold, garbled text, or a recording that ended while the owner was still speaking. A doubtful
//!   request is never dropped: it waits in the message box.
//!
//! These are heuristics, tested on synthetic signals; they have not been tuned on the owner's
//! microphone and room.

use super::wav::Pcm;
use serde::Serialize;

const FRAME_MS: usize = 20;
/// Below this RMS (about -42 dBFS) a frame is never speech.
const MIN_LEVEL: f32 = 0.008;
/// The speech threshold never rises above this, so a recording that is speech from start to end
/// (no quiet part to learn the floor from) still counts as speech.
const MAX_LEVEL: f32 = 0.03;
/// The threshold is this many times the noise floor, between the two limits above.
const FLOOR_FACTOR: f32 = 3.0;
/// Shorter runs of loud frames are clicks and bumps, not speech.
const MIN_RUN_FRAMES: usize = 5; // 100 ms
/// Speech in all of the last frames means the recording ended mid-word.
const TRAILING_FRAMES: usize = 3; // 60 ms
/// Less speech than this cannot hold a request worth sending unread.
pub const MIN_SPEECH_MS: u64 = 300;

#[derive(Debug, Clone, Copy, Serialize, PartialEq)]
pub struct SpeechAnalysis {
    pub total_ms: u64,
    /// Time in runs of speech of at least 100 ms.
    pub speech_ms: u64,
    /// The recording ended while speech was still going on.
    pub trailing_speech: bool,
    /// The level counted as speech (RMS, 0–1).
    pub threshold: f32,
    /// The estimated background level (RMS, 0–1).
    pub noise_floor: f32,
}

impl SpeechAnalysis {
    pub fn has_speech(&self) -> bool {
        self.speech_ms > 0
    }
}

pub fn analyse(pcm: &Pcm) -> SpeechAnalysis {
    let frame = (pcm.sample_rate as usize * FRAME_MS / 1000).max(1);
    let levels: Vec<f32> = pcm
        .samples
        .chunks(frame)
        .filter(|c| c.len() == frame)
        .map(|c| {
            let sum: f64 = c.iter().map(|&s| (s as f64 / 32768.0).powi(2)).sum();
            (sum / c.len() as f64).sqrt() as f32
        })
        .collect();
    let total_ms = pcm.duration_ms();
    if levels.is_empty() {
        return SpeechAnalysis { total_ms, speech_ms: 0, trailing_speech: false, threshold: MIN_LEVEL, noise_floor: 0.0 };
    }
    let mut sorted = levels.clone();
    sorted.sort_by(|a, b| a.partial_cmp(b).unwrap_or(std::cmp::Ordering::Equal));
    let noise_floor = sorted[sorted.len() / 10];
    let threshold = (noise_floor * FLOOR_FACTOR).clamp(MIN_LEVEL, MAX_LEVEL);
    let loud: Vec<bool> = levels.iter().map(|&l| l > threshold).collect();
    let mut speech_frames = 0usize;
    let mut run = 0usize;
    for &l in loud.iter().chain(std::iter::once(&false)) {
        if l {
            run += 1;
        } else {
            if run >= MIN_RUN_FRAMES {
                speech_frames += run;
            }
            run = 0;
        }
    }
    let tail = &loud[loud.len().saturating_sub(TRAILING_FRAMES)..];
    let trailing_speech = speech_frames > 0 && tail.len() == TRAILING_FRAMES && tail.iter().all(|&l| l);
    SpeechAnalysis { total_ms, speech_ms: (speech_frames * FRAME_MS) as u64, trailing_speech, threshold, noise_floor }
}

/// Phrases recognisers commonly produce from silence, breathing or background noise. Matched on the
/// whole transcript, lower-case, without punctuation.
const NOISE_PHRASES: &[&str] = &[
    "thank you",
    "thank you very much",
    "thanks",
    "thanks for watching",
    "thank you for watching",
    "thank you so much for watching",
    "please subscribe",
    "subscribe",
    "you",
    "bye",
    "bye bye",
    "so",
    "okay",
    "ok",
    "um",
    "uh",
    "hmm",
    "subtitles by the amara org community",
];

/// Why this transcript should not be sent unread, in words for the owner; `None` when it looks
/// complete. `text` is what will be sent (after the wake word was removed).
pub fn doubt(text: &str, a: &SpeechAnalysis) -> Option<String> {
    let text = text.trim();
    if text.is_empty() {
        return None; // nothing to send either way
    }
    if text.contains('\u{FFFD}') || text.chars().any(|c| c.is_control()) {
        return Some("the transcript looks garbled".into());
    }
    if a.trailing_speech {
        return Some("the recording ended while you were still speaking".into());
    }
    if a.speech_ms < MIN_SPEECH_MS {
        return Some("there was very little speech in the recording".into());
    }
    let words: Vec<String> = text
        .split_whitespace()
        .map(|w| w.chars().filter(|c| c.is_alphanumeric() || *c == '\'').collect::<String>().to_lowercase())
        .filter(|w| !w.is_empty())
        .collect();
    if words.is_empty() {
        return Some("the transcript has no words".into());
    }
    let normalised = words.join(" ");
    if a.speech_ms < 2_000 && NOISE_PHRASES.contains(&normalised.as_str()) {
        return Some(format!("“{text}” is what speech recognition often hears in background noise"));
    }
    if repeats(&words) {
        return Some("the transcript repeats itself, which usually means recognition went wrong".into());
    }
    // People say at most about 5 words a second; far more than that was not in the recording.
    let max_words = (a.speech_ms as f64 / 1000.0 * 6.0).ceil() as usize + 3;
    if words.len() > max_words {
        return Some("the transcript is longer than what was said".into());
    }
    None
}

/// The same word four times in a row, or the same 2–4 word phrase three times in a row.
fn repeats(words: &[String]) -> bool {
    for n in 1..=4usize {
        let times = if n == 1 { 4 } else { 3 };
        if words.len() < n * times {
            continue;
        }
        for start in 0..=words.len() - n * times {
            let first = &words[start..start + n];
            if (1..times).all(|k| &words[start + k * n..start + (k + 1) * n] == first) {
                return true;
            }
        }
    }
    false
}

#[cfg(test)]
mod tests {
    use super::*;

    const RATE: u32 = 16_000;

    fn silence(ms: usize, level: f32) -> Vec<i16> {
        // Deterministic noise at about `level` RMS.
        let mut x: u32 = 12345;
        (0..RATE as usize * ms / 1000)
            .map(|_| {
                x = x.wrapping_mul(1_103_515_245).wrapping_add(12_345);
                let u = ((x >> 16) & 0x7fff) as f32 / 32767.0 * 2.0 - 1.0;
                (u * level * 1.732 * 32767.0) as i16
            })
            .collect()
    }

    fn tone(ms: usize, amp: f32) -> Vec<i16> {
        (0..RATE as usize * ms / 1000).map(|i| ((i as f32 * 180.0 * std::f32::consts::TAU / RATE as f32).sin() * amp * 32767.0) as i16).collect()
    }

    fn pcm(parts: &[Vec<i16>]) -> Pcm {
        Pcm { sample_rate: RATE, samples: parts.concat() }
    }

    #[test]
    fn silence_and_room_noise_have_no_speech() {
        assert!(!analyse(&pcm(&[silence(2000, 0.0)])).has_speech());
        assert!(!analyse(&pcm(&[silence(2000, 0.004)])).has_speech());
        // A noisy room: the floor rises with it, so the noise is not taken for speech.
        let a = analyse(&pcm(&[silence(2000, 0.008)]));
        assert!(!a.has_speech(), "{a:?}");
    }

    #[test]
    fn speech_is_measured_clicks_are_not_and_a_cut_off_ending_is_seen() {
        let a = analyse(&pcm(&[silence(500, 0.003), tone(1200, 0.2), silence(800, 0.003)]));
        assert!((1100..=1260).contains(&a.speech_ms), "{a:?}");
        assert!(!a.trailing_speech);
        // A 40 ms click is not speech.
        let c = analyse(&pcm(&[silence(1000, 0.003), tone(40, 0.5), silence(1000, 0.003)]));
        assert_eq!(c.speech_ms, 0, "{c:?}");
        // Stopped mid-word.
        let cut = analyse(&pcm(&[silence(500, 0.003), tone(1000, 0.2)]));
        assert!(cut.trailing_speech);
        // All speech, no quiet part to learn from: still speech (the threshold is capped).
        let all = analyse(&pcm(&[tone(1500, 0.05)]));
        assert!(all.speech_ms >= 1400, "{all:?}");
        // Speech over steady background noise.
        let noisy = analyse(&pcm(&[silence(600, 0.01), tone(1000, 0.2), silence(600, 0.01)]));
        assert!((900..=1100).contains(&noisy.speech_ms), "{noisy:?}");
    }

    fn spoken(ms: u64) -> SpeechAnalysis {
        SpeechAnalysis { total_ms: ms + 1000, speech_ms: ms, trailing_speech: false, threshold: 0.02, noise_floor: 0.003 }
    }

    #[test]
    fn complete_requests_are_not_doubted() {
        for t in ["What is 6 times 7?", "Remind me to call the dentist at four.", "Open the Workshop", "What's the weather tomorrow?"] {
            assert_eq!(doubt(t, &spoken(1800)), None, "{t}");
        }
        assert_eq!(doubt("Thank you, that's all for today.", &spoken(2200)), None);
        assert_eq!(doubt("", &spoken(0)), None);
    }

    #[test]
    fn doubtful_transcripts_are_held_back_with_a_reason() {
        assert!(doubt("Thank you.", &spoken(900)).unwrap().contains("background noise"));
        assert!(doubt("Thanks for watching!", &spoken(1200)).is_some());
        assert!(doubt("What is", &spoken(200)).unwrap().contains("very little speech"));
        assert!(doubt("the the the the meeting", &spoken(2000)).unwrap().contains("repeats"));
        assert!(doubt("call mom call mom call mom", &spoken(2000)).unwrap().contains("repeats"));
        let long: String = (0..40).map(|i| format!("word{i} ")).collect();
        assert!(doubt(&long, &spoken(1500)).unwrap().contains("longer than"));
        assert!(doubt("caf\u{FFFD} order", &spoken(1500)).unwrap().contains("garbled"));
        let mut cut = spoken(1500);
        cut.trailing_speech = true;
        assert!(doubt("Remind me to", &cut).unwrap().contains("still speaking"));
    }
}
