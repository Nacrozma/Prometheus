import { create } from "zustand";
import { audio, type PlaybackState } from "@/features/voice/audioEngine";
import { splitSentences, toSpeech } from "@/features/voice/speechText";
import { api, AtlasError } from "@/lib/bridge";
import type { ConversationMode, Settings, TalkSource, VoiceStatus } from "@/lib/schemas";

export type VoicePhase = "idle" | "listening" | "transcribing" | "processing" | "speaking" | "paused" | "interrupted" | "error" | "offline";

interface VoiceStore {
  status: VoiceStatus | null;
  settings: Settings["voice"] | null;
  capture: "off" | "listening" | "transcribing";
  playback: PlaybackState;
  caption: string;
  error: string | null;
  /**
   * A recognised request (nonce changes each time). `send`: the mode sends it without the owner
   * pressing Send. `doubt`: the mode would have sent it, but it looked incomplete or wrong, so it
   * waits in the box, and this says why.
   */
  draft: { text: string; nonce: number; send: boolean; doubt: string | null } | null;
  /** How spoken requests are sent (Settings → Presence). */
  mode: ConversationMode;
  /** Answer a wake with a short tone. */
  acknowledgeWake: boolean;
  setPresence: (p: Pick<Settings["presence"], "mode" | "acknowledge_wake">) => void;
  /** Atlas is answering a request that was spoken. */
  awaitingReply: boolean;
  interruptedAt: number;
  setStatus: (s: VoiceStatus) => void;
  setSettings: (v: Settings["voice"]) => void;
  /** How the current recording was started (a wake-word recording ends by itself after a pause). */
  source: TalkSource | null;
  /** Asks the core first (Presence); a refusal, such as Private mode, leaves the microphone off. */
  startListening: (source?: TalkSource, extra?: { preroll?: () => Float32Array[] }) => Promise<void>;
  stopListening: () => Promise<void>;
  /** The page that placed or sent a draft takes it, so a page opened later never applies it again. */
  consumeDraft: (nonce: number) => void;
  cancelListening: () => void;
  toggleListening: (source?: TalkSource) => Promise<void>;
  stopSpeaking: () => void;
  pause: () => void;
  resume: () => void;
  speakText: (markdown: string) => void;
  replay: () => void;
  setAwaitingReply: (on: boolean) => void;
  clearError: () => void;
}

let nonce = 0;
/** When listening was last toggled: the in-window and the system-wide talk shortcut can be the same
 *  keys, and one press must never start and immediately stop listening. */
let lastToggle = -Infinity;
const refusal = (e: unknown, fallback: string) => (e instanceof AtlasError ? e.message : fallback);
/** Tell the core about something that already happened (it cannot be refused in a way that matters). */
const told = (e: Parameters<typeof api.presenceEvent>[0]) => void api.presenceEvent(e).catch(() => undefined);

/**
 * End of speech when there is no button to release (after the wake word, and in Hands-free): the
 * recording stops after a second of quiet once speech was heard, and is cancelled if nothing is said
 * within four seconds. Loudness is the recording's own RMS level, compared with a threshold learned
 * from the first 300 ms (three times that background level, between 0.02 and 0.06), so a noisy room
 * needs louder speech and a quiet one does not. That first moment also covers the acknowledgement tone.
 */
export const WAKE_ENDPOINT = { speechLevel: 0.02, maxSpeechLevel: 0.06, floorFactor: 3, learnMs: 300, silenceMs: 1_000, noSpeechMs: 4_000, tickMs: 100 };

export type EndpointResult = "listening" | "ended" | "no_speech";

/** The end-of-speech decision, fed one loudness reading at a time (pure, so it can be tested). */
export class Endpointer {
  private learned: number[] = [];
  private spoke = 0;
  private lastLoud = 0;
  level: number = WAKE_ENDPOINT.speechLevel;
  constructor(
    private readonly started: number,
    private readonly cfg = WAKE_ENDPOINT,
  ) {}
  step(rms: number, now: number): EndpointResult {
    const c = this.cfg;
    if (now - this.started < c.learnMs) {
      this.learned.push(rms);
      const sorted = [...this.learned].sort((a, b) => a - b);
      const floor = sorted[Math.floor(sorted.length / 2)] ?? 0;
      this.level = Math.min(c.maxSpeechLevel, Math.max(c.speechLevel, floor * c.floorFactor));
      return "listening";
    }
    if (rms > this.level) {
      this.spoke ||= now;
      this.lastLoud = now;
    }
    if (!this.spoke && now - this.started > c.noSpeechMs) return "no_speech";
    if (this.spoke && now - this.lastLoud > c.silenceMs) return "ended";
    return "listening";
  }
}
let endpointTimer: ReturnType<typeof setInterval> | null = null;
function stopEndpointing() {
  if (endpointTimer) clearInterval(endpointTimer);
  endpointTimer = null;
}


export const useVoice = create<VoiceStore>((set, get) => {
  audio.subscribe(() => set({ playback: audio.state, caption: audio.caption, interruptedAt: audio.interruptedAt, ...(audio.error ? { error: audio.error } : {}) }));
  audio.onCaptureLost = (reason) => {
    if (reason.startsWith("Recordings are limited")) void get().stopListening().then(() => set({ error: reason }));
    else {
      audio.cancelCapture();
      set({ capture: "off", error: reason });
    }
  };
  return {
    status: null,
    settings: null,
    capture: "off",
    playback: "idle",
    caption: "",
    error: null,
    source: null,
    draft: null,
    mode: "review",
    acknowledgeWake: true,
    setPresence: (p) => set({ mode: p.mode, acknowledgeWake: p.acknowledge_wake }),
    awaitingReply: false,
    interruptedAt: 0,
    setStatus: (status) => set({ status }),
    setSettings: (v) => {
      audio.setVolume(v.volume / 100);
      audio.speed = v.speed;
      audio.preferOutput(v.output_device ?? null);
      set({ settings: v });
    },
    startListening: async (source = "window", extra = {}) => {
      const { status, settings, capture } = get();
      if (capture !== "off") return;
      if (!settings?.enabled) return set({ error: "Voice is off. Turn it on in Settings → Voice." });
      if (!status?.stt_ready) return set({ error: "Speech recognition isn't set up yet. Download the engine and a model in Settings → Voice." });
      set({ error: null });
      // The core decides whether the microphone may be used (Private mode, already busy).
      try {
        await api.presenceEvent({ kind: "listen_start", source });
      } catch (e) {
        return set({ error: refusal(e, "Atlas could not start listening.") });
      }
      try {
        const wake = source === "wake";
        // No button to release after a wake, nor in Hands-free: the recording ends by itself.
        const endsItself = wake || get().mode === "hands_free";
        await audio.startCapture({ deviceId: settings.input_device, fixture: status.fixtures, fixtureSpeechMs: endsItself && status.fixtures ? 1_200 : undefined, preroll: extra.preroll });
        set({ capture: "listening", source });
        if (endsItself) {
          const ep = new Endpointer(performance.now());
          stopEndpointing();
          endpointTimer = setInterval(() => {
            if (get().capture !== "listening" || get().source !== source) return stopEndpointing();
            const r = ep.step(audio.level(), performance.now());
            if (r === "no_speech") {
              stopEndpointing();
              if (wake) void api.wakeOutcome(false).catch(() => undefined);
              get().cancelListening();
              if (!wake) set({ error: "I didn't hear anything, so I stopped listening." });
            } else if (r === "ended") {
              stopEndpointing();
              if (wake) void api.wakeOutcome(true).catch(() => undefined);
              void get().stopListening();
            }
          }, WAKE_ENDPOINT.tickMs);
        }
      } catch (e) {
        told({ kind: "listen_cancel" });
        set({ capture: "off", error: e instanceof AtlasError ? e.message : "The microphone could not be started." });
      }
    },
    stopListening: async () => {
      if (get().capture !== "listening") return;
      stopEndpointing();
      const wake = get().source === "wake";
      const pcm = audio.stopCapture();
      // Refused when the core closed the capture meanwhile (Private mode): the recording is dropped.
      try {
        await api.presenceEvent({ kind: "listen_end" });
      } catch {
        pcm.fill(0);
        return set({ capture: "off" });
      }
      set({ capture: "transcribing" });
      try {
        const t = await api.voiceTranscribe(pcm, 16_000, wake);
        pcm.fill(0);
        if (get().capture !== "transcribing") return; // cancelled meanwhile
        // A stale result (cancelled, or Private mode turned on) is refused by the core and never used.
        try {
          await api.presenceEvent({ kind: "transcribed" });
        } catch {
          return set({ capture: "off" });
        }
        // The core removed a leading "Atlas" after a wake and judged whether the text looks complete.
        const text = t.text.trim();
        if (t.wake_word_only) set({ capture: "off", error: "I heard “ATLAS” but no request after it." });
        else if (!text) set({ capture: "off", error: "I didn't catch anything. Try again a little closer to the microphone." });
        else {
          const auto = get().mode !== "review";
          set({ capture: "off", draft: { text, nonce: ++nonce, send: auto && !t.doubt, doubt: auto ? t.doubt : null } });
        }
      } catch (e) {
        pcm.fill(0);
        if (e instanceof AtlasError && e.code === "cancelled") return set({ capture: "off" });
        told({ kind: "listen_cancel" });
        set({ capture: "off", error: e instanceof AtlasError ? e.message : "Speech recognition failed." });
      }
    },
    consumeDraft: (n) => {
      if (get().draft?.nonce === n) set({ draft: null });
    },
    cancelListening: () => {
      stopEndpointing();
      const c = get().capture;
      if (c === "listening") audio.cancelCapture();
      if (c === "transcribing") void api.voiceCancelTranscription().catch(() => {});
      if (c !== "off") told({ kind: "listen_cancel" });
      set({ capture: "off" });
    },
    toggleListening: async (source = "window") => {
      const now = performance.now();
      if (now - lastToggle < 350) return;
      lastToggle = now;
      if (get().capture === "listening") await get().stopListening();
      else if (get().capture === "off") await get().startListening(source);
    },
    stopSpeaking: () => {
      audio.stop(true);
      set({ awaitingReply: false });
    },
    pause: () => audio.pause(),
    resume: () => audio.resume(),
    speakText: (markdown) => {
      const { status } = get();
      if (!status?.tts_ready) return set({ error: "Speech output isn't set up yet. Download the engine and a voice in Settings → Voice." });
      set({ error: null });
      audio.speak(splitSentences(toSpeech(markdown)));
    },
    replay: () => {
      if (audio.lastSpoken.length) audio.speak([...audio.lastSpoken]);
    },
    setAwaitingReply: (awaitingReply) => set({ awaitingReply }),
    clearError: () => set({ error: null }),
  };
});

/** The single state the voice ring shows. */
export function voicePhase(s: Pick<VoiceStore, "status" | "settings" | "capture" | "playback" | "error" | "awaitingReply" | "interruptedAt">, now = performance.now()): VoicePhase {
  if (s.capture === "listening") return "listening";
  if (s.capture === "transcribing") return "transcribing";
  if (s.playback === "speaking") return "speaking";
  if (s.playback === "paused") return "paused";
  if (s.playback === "processing" || s.awaitingReply) return "processing";
  if (now - s.interruptedAt < 700) return "interrupted";
  if (s.error) return "error";
  if (!s.settings?.enabled || !s.status || (!s.status.tts_ready && !s.status.stt_ready)) return "offline";
  return "idle";
}
