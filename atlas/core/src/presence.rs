//! Presence: the one authority for ATLAS's voice lifecycle.
//!
//! The core owns the state. The window and the floating orb only display it, and the window must
//! ask here before it opens the microphone. Two parts make up the state:
//!
//! * the **voice phase**, which changes only through validated transitions: what the microphone is
//!   doing (`capture`) and what the speakers are doing (`playback`), plus an optional error;
//! * **activity**, read from the core's own records when the state is asked for: running turns,
//!   running tool steps and missions, and approvals actually waiting for an answer.
//!
//! The visible state (`PresenceState`) is a pure function of both, so it can never claim something
//! no real event supports. Private mode is part of the owner's settings and is enforced here:
//! while it is on, nothing that would capture audio is accepted.

use crate::desktop::parse_shortcut;
use crate::error::{AtlasError, Result};
use serde::{Deserialize, Serialize};
use std::collections::VecDeque;
use std::sync::Mutex;
use std::time::{Instant, SystemTime, UNIX_EPOCH};

/// The default system-wide talk shortcut. Inside the window the same combination already starts
/// and stops listening; turning the global shortcut on makes it work from any app.
pub const DEFAULT_TALK_SHORTCUT: &str = "Ctrl+Shift+Space";

/// How many recent transitions are kept for diagnostics and latency measurements.
const HISTORY: usize = 64;
/// A wake that was not followed by listening within this time is stale.
const STALE_WAKE: std::time::Duration = std::time::Duration::from_secs(5);

/// How a spoken request reaches the conversation. Private mode is the fourth choice the owner sees;
/// it is kept separately (`private`) so leaving it returns to the mode chosen before.
#[derive(Debug, Clone, Copy, Serialize, Deserialize, PartialEq, Eq, Default)]
#[serde(rename_all = "snake_case")]
pub enum ConversationMode {
    /// Say "ATLAS" and speak: the recording ends by itself, the request is sent, and the reply is
    /// read aloud when a voice is installed. Needs the wake word.
    HandsFree,
    /// Talk while the microphone is on (button or talk shortcut); stopping it sends the request.
    /// The wake word does not listen in this mode.
    PushToTalk,
    /// The recognised request waits in the message box to be edited and sent. The default, and
    /// the workflow ATLAS had before modes existed.
    #[default]
    Review,
}

impl ConversationMode {
    /// Whether a recognised request is sent without pressing Send (when it is not in doubt).
    pub fn sends_automatically(self) -> bool {
        self != ConversationMode::Review
    }
    /// Whether the wake word may listen in this mode.
    pub fn allows_wake_word(self) -> bool {
        self != ConversationMode::PushToTalk
    }
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
#[serde(default)]
pub struct PresenceSettings {
    /// Private mode: the microphone may not be used for anything (talk, wake word) until the owner
    /// turns this off. Replies typed in the window still work and may still be read aloud.
    pub private: bool,
    /// Register the talk shortcut system-wide. Off until the owner turns it on.
    pub talk_shortcut_enabled: bool,
    /// The talk shortcut, e.g. "Ctrl+Shift+Space".
    pub talk_shortcut: String,
    /// Listen for the wake word "ATLAS". Off until the owner turns it on; never while Private.
    pub wake_word: bool,
    pub wake_sensitivity: crate::voice::kws::Sensitivity,
    /// After a wake, further detections within this time are ignored (and counted).
    pub wake_cooldown_ms: u32,
    /// How spoken requests are sent. Settings written before modes existed are migrated from
    /// `voice.auto_send` when loaded (see `Settings::load`).
    pub mode: ConversationMode,
    /// Answer a wake with a short, quiet tone so the owner knows ATLAS is listening.
    pub acknowledge_wake: bool,
}

pub const WAKE_COOLDOWN_RANGE: std::ops::RangeInclusive<u32> = 500..=10_000;

impl Default for PresenceSettings {
    fn default() -> Self {
        Self {
            private: false,
            talk_shortcut_enabled: false,
            talk_shortcut: DEFAULT_TALK_SHORTCUT.into(),
            wake_word: false,
            wake_sensitivity: Default::default(),
            wake_cooldown_ms: 2_000,
            mode: ConversationMode::Review,
            acknowledge_wake: true,
        }
    }
}

impl PresenceSettings {
    /// Validated even while the shortcut is off, so a bad value can never be enabled later.
    pub fn validate(&self) -> Result<()> {
        parse_talk_shortcut(&self.talk_shortcut)?;
        if !WAKE_COOLDOWN_RANGE.contains(&self.wake_cooldown_ms) {
            return Err(AtlasError::Validation(format!(
                "the wake-word cooldown must be between {} and {} seconds",
                WAKE_COOLDOWN_RANGE.start() / 1000,
                WAKE_COOLDOWN_RANGE.end() / 1000
            )));
        }
        Ok(())
    }
}

/// Parse and normalise the talk shortcut. Same rules as the summon shortcut (see
/// [`parse_shortcut`]); Ctrl+Shift+Space is allowed here because talking is what it already does.
pub fn parse_talk_shortcut(s: &str) -> Result<String> {
    parse_shortcut(s).map_err(|e| match e {
        AtlasError::Validation(m) => AtlasError::Validation(m.replacen("shortcut", "talk shortcut", 1)),
        other => other,
    })
}

/// What the microphone is doing.
#[derive(Debug, Clone, Copy, Serialize, Deserialize, PartialEq, Eq)]
#[serde(rename_all = "snake_case")]
pub enum Capture {
    Off,
    /// The wake word was heard; a request is about to be captured.
    WakeDetected,
    Listening,
    Transcribing,
}

/// What the speakers are doing.
#[derive(Debug, Clone, Copy, Serialize, Deserialize, PartialEq, Eq)]
#[serde(rename_all = "snake_case")]
pub enum Playback {
    Idle,
    Speaking,
    /// Speech was stopped by the owner (talking over it, Esc or Stop) and has not settled yet.
    Interrupted,
}

/// The one state the window, the orb and the tray show.
#[derive(Debug, Clone, Copy, Serialize, Deserialize, PartialEq, Eq)]
#[serde(rename_all = "snake_case")]
pub enum PresenceState {
    Idle,
    WakeDetected,
    Listening,
    Transcribing,
    Thinking,
    Speaking,
    Interrupted,
    Working,
    AwaitingApproval,
    Private,
    Error,
}

/// Where a request to listen came from (recorded in the history; never changes the rules).
#[derive(Debug, Clone, Copy, Serialize, Deserialize, PartialEq, Eq)]
#[serde(rename_all = "snake_case")]
pub enum TalkSource {
    /// The Talk button or the in-window shortcut.
    Window,
    /// The system-wide talk shortcut.
    GlobalShortcut,
    /// The summon shortcut with "start listening when summoned", or the tray's Talk item.
    Summon,
    /// The wake word.
    Wake,
}

/// Something that happened to the voice. Sent by the window (which runs the microphone and the
/// speakers) or by the core itself.
#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
#[serde(tag = "kind", rename_all = "snake_case")]
pub enum PresenceEvent {
    /// The wake word was heard (Phase C).
    Wake,
    /// Ask to open the microphone for a request. Refused in Private mode.
    ListenStart { source: TalkSource },
    /// The owner finished speaking; the recording goes to speech recognition.
    ListenEnd,
    /// Capture or recognition was abandoned (Esc, Cancel, the microphone was lost).
    ListenCancel,
    /// Speech recognition finished (with or without words).
    Transcribed,
    /// Speech output began.
    SpeakStart,
    /// Speech output finished by itself.
    SpeakEnd,
    /// The owner stopped speech output.
    Interrupt,
    /// The short "interrupted" moment is over.
    Settle,
    /// A voice failure, in plain words for the owner.
    Failure { reason: String },
    /// The owner dismissed the error.
    ClearError,
}

impl PresenceEvent {
    fn name(&self) -> &'static str {
        match self {
            Self::Wake => "wake",
            Self::ListenStart { .. } => "listen_start",
            Self::ListenEnd => "listen_end",
            Self::ListenCancel => "listen_cancel",
            Self::Transcribed => "transcribed",
            Self::SpeakStart => "speak_start",
            Self::SpeakEnd => "speak_end",
            Self::Interrupt => "interrupt",
            Self::Settle => "settle",
            Self::Failure { .. } => "failure",
            Self::ClearError => "clear_error",
        }
    }
}

/// Real activity read from the core's records (never from the window).
#[derive(Debug, Clone, Copy, Default, Serialize, PartialEq, Eq)]
pub struct Activity {
    pub turns: usize,
    pub working: usize,
    pub approvals: usize,
}

#[derive(Debug, Clone, Serialize, PartialEq)]
pub struct Transition {
    /// Milliseconds since the Unix epoch.
    pub at_ms: u64,
    pub event: &'static str,
    pub from: PresenceState,
    pub to: PresenceState,
    /// False when the event was refused (the reason is in `note`).
    pub accepted: bool,
    pub note: Option<String>,
}

#[derive(Debug, Clone, Serialize, PartialEq)]
pub struct PresenceSnapshot {
    pub state: PresenceState,
    pub capture: Capture,
    pub playback: Playback,
    pub private: bool,
    /// The microphone is in use for a request right now (shown as an indicator everywhere).
    pub mic_live: bool,
    /// Whether a request to listen would be accepted now.
    pub can_listen: bool,
    pub error: Option<String>,
    pub activity: Activity,
    /// Increases with every accepted voice transition.
    pub seq: u64,
    /// When the voice phase last changed (ms since the Unix epoch).
    pub since_ms: u64,
}

#[derive(Debug)]
struct Inner {
    capture: Capture,
    playback: Playback,
    error: Option<String>,
    private: bool,
    seq: u64,
    since_ms: u64,
    history: VecDeque<Transition>,
    /// Monotonic clock for the time an accepted transition took to apply (diagnostics).
    last_change: Instant,
}

/// The state machine. One per running ATLAS; cheap to query.
#[derive(Debug)]
pub struct PresenceEngine {
    inner: Mutex<Inner>,
}

fn now_ms() -> u64 {
    SystemTime::now().duration_since(UNIX_EPOCH).map(|d| d.as_millis() as u64).unwrap_or(0)
}

/// The visible state, from the voice phase and the real activity. Order matters: what the owner is
/// doing with the microphone comes first, then what ATLAS is saying, then what needs the owner,
/// then failures, then background work.
pub fn resolve(capture: Capture, playback: Playback, error: Option<&str>, private: bool, a: Activity) -> PresenceState {
    match capture {
        Capture::WakeDetected => return PresenceState::WakeDetected,
        Capture::Listening => return PresenceState::Listening,
        Capture::Transcribing => return PresenceState::Transcribing,
        Capture::Off => {}
    }
    match playback {
        Playback::Speaking => return PresenceState::Speaking,
        Playback::Interrupted => return PresenceState::Interrupted,
        Playback::Idle => {}
    }
    if a.approvals > 0 {
        PresenceState::AwaitingApproval
    } else if error.is_some() {
        PresenceState::Error
    } else if a.working > 0 {
        PresenceState::Working
    } else if a.turns > 0 {
        PresenceState::Thinking
    } else if private {
        PresenceState::Private
    } else {
        PresenceState::Idle
    }
}

impl PresenceEngine {
    pub fn new(private: bool) -> Self {
        Self {
            inner: Mutex::new(Inner {
                capture: Capture::Off,
                playback: Playback::Idle,
                error: None,
                private,
                seq: 0,
                since_ms: now_ms(),
                history: VecDeque::with_capacity(HISTORY),
                last_change: Instant::now(),
            }),
        }
    }

    fn lock(&self) -> Result<std::sync::MutexGuard<'_, Inner>> {
        self.inner.lock().map_err(|_| AtlasError::Internal("presence lock".into()))
    }

    pub fn snapshot(&self, activity: Activity) -> Result<PresenceSnapshot> {
        let s = self.lock()?;
        Ok(Self::snap(&s, activity))
    }

    fn snap(s: &Inner, activity: Activity) -> PresenceSnapshot {
        PresenceSnapshot {
            state: resolve(s.capture, s.playback, s.error.as_deref(), s.private, activity),
            capture: s.capture,
            playback: s.playback,
            private: s.private,
            mic_live: matches!(s.capture, Capture::WakeDetected | Capture::Listening),
            can_listen: !s.private && matches!(s.capture, Capture::Off | Capture::WakeDetected),
            error: s.error.clone(),
            activity,
            seq: s.seq,
            since_ms: s.since_ms,
        }
    }

    /// Apply an event. A refused event changes nothing, is recorded in the history and returns
    /// `PermissionDenied` (Private mode) or `Conflict` (not possible in the current phase, such as
    /// a stale "transcribed" after the owner cancelled).
    pub fn apply(&self, event: &PresenceEvent, activity: Activity) -> Result<PresenceSnapshot> {
        let mut s = self.lock()?;
        let from = resolve(s.capture, s.playback, s.error.as_deref(), s.private, activity);
        let (capture, playback, error) = match Self::next(&s, event) {
            Ok(n) => n,
            Err(e) => {
                let note = Some(e.to_string());
                Self::record(&mut s, event.name(), from, from, false, note);
                return Err(e);
            }
        };
        let changed = (capture, playback, &error) != (s.capture, s.playback, &s.error);
        if matches!(event, PresenceEvent::Wake) {
            s.last_change = Instant::now(); // a fresh wake restarts the stale-wake clock
        }
        if changed {
            s.capture = capture;
            s.playback = playback;
            s.error = error;
            s.seq += 1;
            s.since_ms = now_ms();
            s.last_change = Instant::now();
        }
        let to = resolve(s.capture, s.playback, s.error.as_deref(), s.private, activity);
        Self::record(&mut s, event.name(), from, to, true, None);
        Ok(Self::snap(&s, activity))
    }

    /// The transition table. Returns the next (capture, playback, error) or why it is refused.
    fn next(s: &Inner, event: &PresenceEvent) -> Result<(Capture, Playback, Option<String>)> {
        use Capture as C;
        use Playback as P;
        let private_refusal = || AtlasError::PermissionDenied("Private mode is on, so the microphone is off. Turn Private mode off to talk.".into());
        let (cap, play, err) = (s.capture, s.playback, s.error.clone());
        Ok(match event {
            PresenceEvent::Wake => {
                if s.private {
                    return Err(private_refusal());
                }
                match cap {
                    C::Off => (C::WakeDetected, play, err),
                    // A wake the window never followed up (closed, crashed) must not block the next.
                    C::WakeDetected if s.last_change.elapsed() >= STALE_WAKE => (C::WakeDetected, play, err),
                    _ => return Err(AtlasError::Conflict("the microphone is already in use".into())),
                }
            }
            PresenceEvent::ListenStart { .. } => {
                if s.private {
                    return Err(private_refusal());
                }
                match cap {
                    // A new request clears an old error.
                    C::Off | C::WakeDetected => (C::Listening, play, None),
                    C::Listening => return Err(AtlasError::Conflict("already listening".into())),
                    C::Transcribing => return Err(AtlasError::Conflict("still recognising the last request".into())),
                }
            }
            PresenceEvent::ListenEnd => match cap {
                C::Listening => (C::Transcribing, play, err),
                _ => return Err(AtlasError::Conflict("not listening".into())),
            },
            PresenceEvent::ListenCancel => (C::Off, play, err),
            PresenceEvent::Transcribed => match cap {
                C::Transcribing => (C::Off, play, err),
                // Cancelled meanwhile, or Private mode was turned on: the result must be dropped.
                _ => return Err(AtlasError::Conflict("that recording was cancelled".into())),
            },
            PresenceEvent::SpeakStart => (cap, P::Speaking, err),
            PresenceEvent::SpeakEnd => match play {
                P::Speaking => (cap, P::Idle, err),
                other => (cap, other, err),
            },
            PresenceEvent::Interrupt => match play {
                P::Speaking => (cap, P::Interrupted, err),
                other => (cap, other, err),
            },
            PresenceEvent::Settle => match play {
                P::Interrupted => (cap, P::Idle, err),
                other => (cap, other, err),
            },
            PresenceEvent::Failure { reason } => {
                let reason: String = reason.chars().filter(|c| !c.is_control()).take(300).collect();
                let reason = if reason.trim().is_empty() { "Something went wrong with voice.".to_string() } else { reason };
                (C::Off, play, Some(reason))
            }
            PresenceEvent::ClearError => (cap, play, None),
        })
    }

    /// Turn Private mode on or off (called when the owner's setting changes). Turning it on closes
    /// any capture at once; the window sees `capture: off` and stops its microphone.
    pub fn set_private(&self, on: bool, activity: Activity) -> Result<PresenceSnapshot> {
        let mut s = self.lock()?;
        let from = resolve(s.capture, s.playback, s.error.as_deref(), s.private, activity);
        if s.private != on {
            s.private = on;
            if on {
                s.capture = Capture::Off;
            }
            s.seq += 1;
            s.since_ms = now_ms();
            s.last_change = Instant::now();
        }
        let to = resolve(s.capture, s.playback, s.error.as_deref(), s.private, activity);
        Self::record(&mut s, if on { "private_on" } else { "private_off" }, from, to, true, None);
        Ok(Self::snap(&s, activity))
    }

    pub fn is_private(&self) -> bool {
        self.inner.lock().map(|s| s.private).unwrap_or(true)
    }

    /// Recent transitions, oldest first.
    pub fn history(&self) -> Vec<Transition> {
        self.inner.lock().map(|s| s.history.iter().cloned().collect()).unwrap_or_default()
    }

    fn record(s: &mut Inner, event: &'static str, from: PresenceState, to: PresenceState, accepted: bool, note: Option<String>) {
        if s.history.len() == HISTORY {
            s.history.pop_front();
        }
        s.history.push_back(Transition { at_ms: now_ms(), event, from, to, accepted, note });
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use PresenceEvent as E;
    use PresenceState as S;

    const NONE: Activity = Activity { turns: 0, working: 0, approvals: 0 };
    fn listen() -> E {
        E::ListenStart { source: TalkSource::Window }
    }

    #[test]
    fn a_spoken_request_goes_through_the_full_lifecycle() {
        let p = PresenceEngine::new(false);
        assert_eq!(p.snapshot(NONE).unwrap().state, S::Idle);
        assert_eq!(p.apply(&listen(), NONE).unwrap().state, S::Listening);
        assert!(p.snapshot(NONE).unwrap().mic_live);
        assert_eq!(p.apply(&E::ListenEnd, NONE).unwrap().state, S::Transcribing);
        assert!(!p.snapshot(NONE).unwrap().mic_live, "recognition runs after the microphone closed");
        assert_eq!(p.apply(&E::Transcribed, NONE).unwrap().state, S::Idle);
        // The turn the request started is real activity, read from the core.
        let turn = Activity { turns: 1, ..NONE };
        assert_eq!(p.snapshot(turn).unwrap().state, S::Thinking);
        assert_eq!(p.apply(&E::SpeakStart, turn).unwrap().state, S::Speaking);
        assert_eq!(p.apply(&E::SpeakEnd, NONE).unwrap().state, S::Idle);
        let h = p.history();
        assert_eq!(h.iter().map(|t| t.event).collect::<Vec<_>>(), ["listen_start", "listen_end", "transcribed", "speak_start", "speak_end"]);
        assert!(h.iter().all(|t| t.accepted));
    }

    #[test]
    fn activity_is_shown_by_priority_and_never_invented() {
        let p = PresenceEngine::new(false);
        assert_eq!(p.snapshot(Activity { working: 2, ..NONE }).unwrap().state, S::Working);
        assert_eq!(p.snapshot(Activity { turns: 1, working: 1, approvals: 1 }).unwrap().state, S::AwaitingApproval);
        // What the owner is doing with the microphone comes first.
        p.apply(&listen(), NONE).unwrap();
        assert_eq!(p.snapshot(Activity { turns: 1, working: 1, approvals: 1 }).unwrap().state, S::Listening);
        assert_eq!(resolve(Capture::Off, Playback::Idle, Some("x"), false, Activity { working: 1, ..NONE }), S::Error);
        assert_eq!(resolve(Capture::Off, Playback::Idle, None, true, NONE), S::Private);
        assert_eq!(resolve(Capture::Off, Playback::Idle, None, true, Activity { turns: 1, ..NONE }), S::Thinking, "typed requests still work in Private mode");
    }

    #[test]
    fn private_mode_refuses_every_capture_and_closes_an_open_one() {
        let p = PresenceEngine::new(false);
        p.apply(&listen(), NONE).unwrap();
        let s = p.set_private(true, NONE).unwrap();
        assert_eq!((s.state, s.capture, s.mic_live, s.can_listen), (S::Private, Capture::Off, false, false));
        for e in [listen(), E::ListenStart { source: TalkSource::GlobalShortcut }, E::ListenStart { source: TalkSource::Summon }, E::Wake] {
            let err = p.apply(&e, NONE).unwrap_err();
            assert!(matches!(err, AtlasError::PermissionDenied(_)), "{e:?} must be refused, got {err}");
        }
        // A recording that was in flight cannot be finished or submitted.
        assert!(matches!(p.apply(&E::ListenEnd, NONE), Err(AtlasError::Conflict(_))));
        assert!(matches!(p.apply(&E::Transcribed, NONE), Err(AtlasError::Conflict(_))));
        // Output still works: a typed reply may be read aloud.
        assert_eq!(p.apply(&E::SpeakStart, NONE).unwrap().state, S::Speaking);
        p.apply(&E::SpeakEnd, NONE).unwrap();
        assert!(p.history().iter().any(|t| !t.accepted && t.event == "wake"));
        let s = p.set_private(false, NONE).unwrap();
        assert!(s.can_listen);
        assert_eq!(p.apply(&listen(), NONE).unwrap().state, S::Listening);
    }

    #[test]
    fn impossible_and_stale_events_are_refused_without_changing_anything() {
        let p = PresenceEngine::new(false);
        assert!(matches!(p.apply(&E::ListenEnd, NONE), Err(AtlasError::Conflict(_))));
        assert!(matches!(p.apply(&E::Transcribed, NONE), Err(AtlasError::Conflict(_))));
        p.apply(&listen(), NONE).unwrap();
        assert!(matches!(p.apply(&listen(), NONE), Err(AtlasError::Conflict(_))), "never two captures at once");
        assert!(matches!(p.apply(&E::Wake, NONE), Err(AtlasError::Conflict(_))));
        p.apply(&E::ListenEnd, NONE).unwrap();
        // Cancelled while recognising: the late result is refused, so it can never be sent.
        p.apply(&E::ListenCancel, NONE).unwrap();
        let seq = p.snapshot(NONE).unwrap().seq;
        assert!(matches!(p.apply(&E::Transcribed, NONE), Err(AtlasError::Conflict(_))));
        assert_eq!(p.snapshot(NONE).unwrap().seq, seq);
        assert_eq!(p.snapshot(NONE).unwrap().state, S::Idle);
    }

    #[test]
    fn interruption_wake_word_and_errors() {
        let p = PresenceEngine::new(false);
        p.apply(&E::SpeakStart, NONE).unwrap();
        assert_eq!(p.apply(&E::Interrupt, NONE).unwrap().state, S::Interrupted);
        // Talking right after interrupting is allowed (barge-in, Phase E).
        assert_eq!(p.apply(&listen(), NONE).unwrap().state, S::Listening);
        p.apply(&E::ListenCancel, NONE).unwrap();
        assert_eq!(p.apply(&E::Settle, NONE).unwrap().state, S::Idle);
        // Interrupt and settle are harmless when nothing is playing.
        assert_eq!(p.apply(&E::Interrupt, NONE).unwrap().state, S::Idle);

        assert_eq!(p.apply(&E::Wake, NONE).unwrap().state, S::WakeDetected);
        assert!(p.snapshot(NONE).unwrap().mic_live);
        assert_eq!(p.apply(&E::ListenStart { source: TalkSource::Wake }, NONE).unwrap().state, S::Listening);

        let s = p.apply(&E::Failure { reason: "The microphone was disconnected.\u{7}".into() }, NONE).unwrap();
        assert_eq!((s.state, s.capture), (S::Error, Capture::Off));
        assert_eq!(s.error.as_deref(), Some("The microphone was disconnected."), "control characters are removed");
        // A new request clears the error; so does dismissing it.
        assert_eq!(p.apply(&listen(), NONE).unwrap().error, None);
        p.apply(&E::Failure { reason: " ".into() }, NONE).unwrap();
        assert_eq!(p.snapshot(NONE).unwrap().error.as_deref(), Some("Something went wrong with voice."));
        assert_eq!(p.apply(&E::ClearError, NONE).unwrap().state, S::Idle);
    }

    #[test]
    fn history_is_bounded() {
        let p = PresenceEngine::new(false);
        for _ in 0..100 {
            p.apply(&E::SpeakStart, NONE).unwrap();
            p.apply(&E::SpeakEnd, NONE).unwrap();
        }
        assert_eq!(p.history().len(), HISTORY);
    }

    #[test]
    fn events_and_states_use_stable_names_on_the_wire() {
        let e: PresenceEvent = serde_json::from_str(r#"{"kind":"listen_start","source":"global_shortcut"}"#).unwrap();
        assert_eq!(e, E::ListenStart { source: TalkSource::GlobalShortcut });
        assert!(serde_json::from_str::<PresenceEvent>(r#"{"kind":"approve_everything"}"#).is_err());
        assert_eq!(serde_json::to_string(&S::AwaitingApproval).unwrap(), "\"awaiting_approval\"");
        assert_eq!(serde_json::to_string(&S::WakeDetected).unwrap(), "\"wake_detected\"");
    }

    #[test]
    fn talk_shortcut_rules() {
        assert_eq!(parse_talk_shortcut("ctrl+shift+space").unwrap(), "Ctrl+Shift+Space");
        assert_eq!(parse_talk_shortcut("Ctrl+Alt+T").unwrap(), "Ctrl+Alt+T");
        for bad in ["Ctrl+C", "Alt+F4", "Space", "Ctrl+Space"] {
            let e = parse_talk_shortcut(bad).unwrap_err().to_string();
            assert!(e.contains("talk shortcut"), "{bad}: {e}");
        }
        assert!(PresenceSettings::default().validate().is_ok());
        assert!(PresenceSettings { talk_shortcut: "Ctrl+V".into(), ..Default::default() }.validate().is_err());
    }
}
