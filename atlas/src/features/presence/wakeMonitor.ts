/**
 * The window's half of the wake word: while the owner has it on (and the core says it can run), the
 * microphone is open and ~100 ms blocks of 16 kHz audio go to the core's keyword spotter. Nothing
 * is kept: each block is sent, analysed in memory and dropped, and only the last second is held
 * here (to hand over as pre-roll when "ATLAS" is heard, so the request's first words are not lost).
 *
 * The core is the authority: it refuses blocks while the wake word is off or Private mode is on,
 * ignores repeats inside the cooldown and while ATLAS is speaking, and moves Presence to
 * `wake_detected`. This module only reports what happened.
 *
 * Test builds use a silent stand-in microphone; `tone(true)` adds the 880 Hz test tone that the
 * core's stand-in spotter treats as the keyword.
 */
import { audio, resample, toInt16 } from "@/features/voice/audioEngine";
import { api, AtlasError } from "@/lib/bridge";

const STT_RATE = 16_000;
/** Most audio waiting to be sent while a block is being analysed (older audio is dropped). */
const MAX_BACKLOG_MS = 1_000;

export type MonitorPhase = "off" | "starting" | "monitoring" | "suspended" | "error";

export interface MonitorOptions {
  deviceId?: string | null;
  fixture?: boolean;
}

export class WakeMonitor {
  phase: MonitorPhase = "off";
  error: string | null = null;
  /** Called once per accepted wake; `handoff` returns the audio heard since and stops the monitor. */
  onWake: ((handoff: () => Float32Array[]) => void) | null = null;
  /** Called when a block is refused (the wake word turned off, Private mode), with the reason. */
  onRefused: ((reason: string) => void) | null = null;
  private listeners = new Set<() => void>();
  private stream: MediaStream | null = null;
  private nodes: AudioNode[] = [];
  private sources: AudioScheduledSourceNode[] = [];
  private toneGain: GainNode | null = null;
  private worklet: AudioWorkletNode | null = null;
  private processor: ScriptProcessorNode | null = null;
  private pending: Float32Array[] = [];
  private pendingSamples = 0;
  private recent: Float32Array[] = [];
  private recentSamples = 0;
  private handingOff: Float32Array[] | null = null;
  private inflight = false;
  private generation = 0;
  private rate = 48_000;

  subscribe(fn: () => void) {
    this.listeners.add(fn);
    return () => this.listeners.delete(fn);
  }

  private set(phase: MonitorPhase, error: string | null = null) {
    this.phase = phase;
    this.error = error;
    for (const fn of this.listeners) fn();
  }

  get running() {
    return this.phase === "monitoring" || this.phase === "suspended" || this.phase === "starting";
  }

  async start(opts: MonitorOptions = {}) {
    if (this.running) return;
    const gen = ++this.generation;
    this.set("starting");
    const ctx = audio.context();
    await ctx.resume().catch(() => {});
    this.rate = ctx.sampleRate;
    try {
      let source: AudioNode;
      if (opts.fixture) {
        // Test builds: near-silence, plus the 880 Hz test tone while `tone(true)`.
        const osc = ctx.createOscillator();
        osc.frequency.value = 880;
        const g = ctx.createGain();
        g.gain.value = 0;
        osc.connect(g);
        osc.start();
        this.sources = [osc];
        this.toneGain = g;
        source = g;
      } else {
        if (!navigator.mediaDevices?.getUserMedia) throw new AtlasError("unavailable", "This window has no microphone access.");
        this.stream = await navigator.mediaDevices.getUserMedia({
          audio: { deviceId: opts.deviceId ? { exact: opts.deviceId } : undefined, channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true },
        });
        for (const t of this.stream.getAudioTracks()) t.onended = () => this.fail("The microphone was disconnected, so Atlas stopped listening for “ATLAS”.");
        source = ctx.createMediaStreamSource(this.stream);
      }
      if (gen !== this.generation) return this.release();
      const mute = ctx.createGain();
      mute.gain.value = 0;
      this.nodes = [source, mute];
      if (await audio.loadWorklet(ctx)) {
        this.worklet = new AudioWorkletNode(ctx, "atlas-capture", { numberOfInputs: 1, numberOfOutputs: 1, channelCount: 1, channelCountMode: "explicit" });
        this.worklet.port.onmessage = (ev: MessageEvent<Float32Array>) => this.push(ev.data, gen);
        source.connect(this.worklet);
        this.worklet.connect(mute).connect(ctx.destination);
      } else {
        this.processor = ctx.createScriptProcessor(2048, 1, 1);
        this.processor.onaudioprocess = (ev) => this.push(new Float32Array(ev.inputBuffer.getChannelData(0)), gen);
        source.connect(this.processor);
        this.processor.connect(mute).connect(ctx.destination);
      }
      if (gen !== this.generation) return this.release();
      // A window that has not been clicked yet may not be allowed to run audio: say so honestly.
      this.set(ctx.state === "running" ? "monitoring" : "suspended");
      if (ctx.state !== "running") this.resumeOnGesture(gen);
    } catch (e) {
      this.release();
      if (gen === this.generation) this.set("error", e instanceof AtlasError ? e.message : micError(e));
    }
  }

  stop() {
    this.generation++;
    this.release();
    if (this.phase !== "off") this.set("off");
  }

  /** Test builds only: sound (or silence) the stand-in microphone's 880 Hz keyword tone. */
  tone(on: boolean) {
    if (this.toneGain) this.toneGain.gain.value = on ? 0.3 : 0;
  }

  private resumeOnGesture(gen: number) {
    const go = () => {
      window.removeEventListener("pointerdown", go, true);
      window.removeEventListener("keydown", go, true);
      if (gen !== this.generation) return;
      void audio
        .context()
        .resume()
        .then(() => {
          if (gen === this.generation && this.phase === "suspended") this.set("monitoring");
        });
    };
    window.addEventListener("pointerdown", go, true);
    window.addEventListener("keydown", go, true);
  }

  private push(block: Float32Array, gen: number) {
    if (gen !== this.generation) return;
    if (this.handingOff) {
      this.handingOff.push(block);
      return;
    }
    // The last second, for pre-roll only; overwritten continuously.
    this.recent.push(block);
    this.recentSamples += block.length;
    while (this.recentSamples - (this.recent[0]?.length ?? 0) > this.rate) this.recentSamples -= this.recent.shift()!.length;

    this.pending.push(block);
    this.pendingSamples += block.length;
    while (this.pendingSamples - (this.pending[0]?.length ?? 0) > (this.rate * MAX_BACKLOG_MS) / 1000) {
      const old = this.pending.shift()!;
      this.pendingSamples -= old.length;
      old.fill(0);
    }
    void this.flush(gen);
  }

  /** Send every whole 100 ms block waiting, one request at a time. */
  private async flush(gen: number) {
    const per = Math.round(this.rate / 10);
    if (this.inflight || this.pendingSamples < per) return;
    this.inflight = true;
    try {
      while (gen === this.generation && !this.handingOff && this.pendingSamples >= per) {
        const whole = Math.floor(this.pendingSamples / per) * per;
        const samples = take(this.pending, whole);
        this.pendingSamples -= whole;
        const pcm = toInt16(resample(samples, this.rate, STT_RATE));
        samples.fill(0);
        let r;
        try {
          r = await api.wakeFeed(pcm);
        } finally {
          pcm.fill(0);
        }
        if (gen !== this.generation) return;
        if (r.detected) {
          this.beginHandoff();
          return;
        }
      }
    } catch (e) {
      if (gen !== this.generation) return;
      const msg = e instanceof AtlasError ? e.message : "The wake-word check failed.";
      if (e instanceof AtlasError && e.code === "permission_denied") {
        this.stop();
        this.onRefused?.(msg);
      } else {
        this.stop();
        this.set("error", msg);
      }
    } finally {
      this.inflight = false;
    }
  }

  private beginHandoff() {
    // Keep the microphone open and collect what follows "ATLAS" until the recording takes over.
    // The keyword itself is not handed over (the spotter fires once it has ended).
    this.handingOff = [];
    this.recent = [];
    this.recentSamples = 0;
    for (const p of this.pending) p.fill(0);
    this.pending = [];
    this.pendingSamples = 0;
    let taken = false;
    const handoff = () => {
      if (taken) return [];
      taken = true;
      const out = [...(this.handingOff ?? [])];
      this.stop();
      return out;
    };
    this.onWake?.(handoff);
  }

  private fail(message: string) {
    this.stop();
    this.set("error", message);
  }

  private release() {
    this.worklet?.port.postMessage("stop");
    if (this.worklet) this.worklet.port.onmessage = null;
    this.worklet?.disconnect();
    this.worklet = null;
    if (this.processor) this.processor.onaudioprocess = null;
    this.processor?.disconnect();
    this.processor = null;
    for (const n of this.nodes) n.disconnect();
    this.nodes = [];
    for (const s of this.sources) {
      try {
        s.stop();
      } catch {
        /* stopped */
      }
    }
    this.sources = [];
    this.toneGain = null;
    for (const t of this.stream?.getTracks() ?? []) {
      t.onended = null;
      t.stop();
    }
    this.stream = null;
    for (const c of [...this.pending, ...this.recent]) c.fill(0);
    this.pending = [];
    this.pendingSamples = 0;
    this.recent = [];
    this.recentSamples = 0;
    this.handingOff = null;
  }
}

/** Remove exactly `n` samples from the front of a list of blocks. */
export function take(blocks: Float32Array[], n: number): Float32Array {
  const out = new Float32Array(n);
  let o = 0;
  while (o < n && blocks.length) {
    const b = blocks[0]!;
    const k = Math.min(b.length, n - o);
    out.set(b.subarray(0, k), o);
    o += k;
    if (k === b.length) blocks.shift();
    else blocks[0] = b.subarray(k);
  }
  return out;
}

function micError(e: unknown): string {
  const name = e instanceof DOMException ? e.name : "";
  if (name === "NotAllowedError" || name === "SecurityError") return "Microphone access was declined, so Atlas cannot listen for “ATLAS”.";
  if (name === "NotFoundError" || name === "OverconstrainedError") return "No microphone was found. Connect one, or choose another in Settings → Voice.";
  if (name === "NotReadableError") return "The microphone is in use by another app.";
  return "The microphone could not be started for the wake word.";
}

export const wakeMonitor = new WakeMonitor();
