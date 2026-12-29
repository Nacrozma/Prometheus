import { act, fireEvent, render, screen } from "@testing-library/react";
import { TooltipProvider } from "@radix-ui/react-tooltip";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { Settings, WakeStatus } from "@/lib/schemas";

const wakeFeed = vi.fn();
const wakeStatus = vi.fn();
const settingsGet = vi.fn();
const updateSettings = vi.fn();
const voiceInstall = vi.fn();
const wakeResetStats = vi.fn();
vi.mock("@/lib/bridge", () => ({
  AtlasError: class AtlasError extends Error {
    constructor(
      public code: string,
      message: string,
    ) {
      super(message);
    }
  },
  isTauri: () => false,
  api: {
    wakeFeed: (...a: unknown[]) => wakeFeed(...a),
    wakeStatus: () => wakeStatus(),
    wakeResetStats: () => wakeResetStats(),
    settings: () => settingsGet(),
    updateSettings: (s: unknown) => updateSettings(s),
    voiceInstall: (...a: unknown[]) => voiceInstall(...a),
    presenceEvent: vi.fn().mockResolvedValue({}),
  },
}));
vi.mock("@/lib/events", () => ({ onChange: () => () => {} }));
vi.mock("sonner", () => ({ toast: Object.assign(vi.fn(), { success: vi.fn(), error: vi.fn() }) }));

// Web Audio stand-in: no worklet support, so the monitor uses a ScriptProcessor we can drive.
let processor: { onaudioprocess: ((ev: unknown) => void) | null } | null = null;
let gains: { gain: { value: number } }[] = [];
class FakeCtx {
  state = "running";
  sampleRate = 48_000;
  destination = {};
  currentTime = 0;
  createGain() {
    const g = { gain: { value: 1, setValueAtTime() {} }, connect: (x: unknown) => x, disconnect() {} };
    gains.push(g);
    return g;
  }
  createAnalyser() {
    return { fftSize: 512, smoothingTimeConstant: 0, connect: (x: unknown) => x, disconnect() {}, getFloatTimeDomainData: (b: Float32Array) => b.fill(0) };
  }
  createOscillator() {
    return { frequency: { value: 0 }, connect: (x: unknown) => x, disconnect() {}, start() {}, stop() {} };
  }
  createScriptProcessor() {
    processor = { onaudioprocess: null, connect: (x: unknown) => x, disconnect() {} } as never;
    return processor;
  }
  resume() {
    return Promise.resolve();
  }
}
(window as unknown as { AudioContext: unknown }).AudioContext = FakeCtx;

const { WakeMonitor, take } = await import("@/features/presence/wakeMonitor");
const { shouldMonitor, WakeIndicator, useWake } = await import("@/features/presence/WakeBridge");
const { wakeStateText, WakeSettings } = await import("@/features/presence/WakeSettings");
const { SettingsSchema, WakeStatusSchema } = await import("@/lib/schemas");

const flush = () => new Promise((r) => setTimeout(r, 0));
const status = (over: Partial<WakeStatus> = {}): WakeStatus =>
  WakeStatusSchema.parse({
    enabled: true,
    private: false,
    sensitivity: "balanced",
    cooldown_ms: 2000,
    model: {
      id: "wake-kws-zipformer-gigaspeech-3.3m",
      kind: "wake_model",
      name: "Wake word “ATLAS”",
      description: "",
      url: "https://github.com/x",
      sha256: "0".repeat(64),
      bytes: 17_626_723,
      platform: null,
      language: "en",
      license: "Apache-2.0",
      license_url: "",
      source: "",
      recommended: true,
      note: "Zipformer, 3.3M parameters, int8",
      state: "installed",
      installing: false,
    },
    engine_ready: true,
    ready: true,
    active: true,
    blocked: null,
    loaded: false,
    engine: null,
    error: null,
    fixtures: false,
    stats: { audio_seconds: 0, detections: 0, ignored_cooldown: 0, ignored_speaking: 0, ignored_busy: 0, with_request: 0, no_request: 0, last_detection_at: null, ms_per_100ms_median: null, ms_per_100ms_p95: null, load_percent: null },
    ...over,
  });
const feedResult = (detected: boolean) => ({ detected, ignored: null, presence: {} });

describe("wake-word monitor", () => {
  beforeEach(() => {
    wakeFeed.mockReset();
    processor = null;
  });

  const block = (n = 2048, v = 0.1) => ({ inputBuffer: { getChannelData: () => new Float32Array(n).fill(v) } });

  it("sends whole 100 ms blocks of 16 kHz audio, one request at a time", async () => {
    let release: (v: unknown) => void = () => {};
    wakeFeed.mockImplementation(() => new Promise((r) => (release = r)));
    const m = new WakeMonitor();
    await m.start({ fixture: true });
    expect(m.phase).toBe("monitoring");
    processor!.onaudioprocess!(block()); // 2048 samples at 48 kHz: under 100 ms, nothing sent yet
    expect(wakeFeed).not.toHaveBeenCalled();
    processor!.onaudioprocess!(block(3000));
    expect(wakeFeed).toHaveBeenCalledTimes(1);
    const pcm = wakeFeed.mock.calls[0]![0] as Int16Array;
    expect(pcm).toBeInstanceOf(Int16Array);
    expect(pcm.length).toBe(1600); // 100 ms at 16 kHz
    processor!.onaudioprocess!(block(4800)); // arrives while the first is being analysed
    expect(wakeFeed).toHaveBeenCalledTimes(1);
    release(feedResult(false));
    await flush();
    expect(wakeFeed).toHaveBeenCalledTimes(2);
    m.stop();
    expect(m.phase).toBe("off");
  });

  it("hands over what follows the wake word and stops, and stops when the core refuses", async () => {
    wakeFeed.mockResolvedValueOnce(feedResult(true));
    const m = new WakeMonitor();
    let handoff: (() => Float32Array[]) | null = null;
    m.onWake = (h) => (handoff = h);
    await m.start({ fixture: true });
    processor!.onaudioprocess!(block(4800));
    await flush();
    expect(handoff).not.toBeNull();
    processor!.onaudioprocess!(block(2048, 0.5)); // the request, while the recording starts
    expect(wakeFeed).toHaveBeenCalledTimes(1); // nothing more is sent to the spotter
    const audio = handoff!();
    expect(audio.reduce((n, b) => n + b.length, 0)).toBe(2048);
    expect(m.phase).toBe("off");
    expect(handoff!()).toEqual([]); // only once

    const { AtlasError } = await import("@/lib/bridge");
    wakeFeed.mockRejectedValueOnce(new AtlasError("permission_denied", "Private mode is on"));
    const refused = vi.fn();
    m.onRefused = refused;
    await m.start({ fixture: true });
    processor!.onaudioprocess!(block(4800));
    await flush();
    await flush();
    expect(refused).toHaveBeenCalledWith("Private mode is on");
    expect(m.phase).toBe("off");
  });

  it("the test tone is silent until asked for", async () => {
    const m = new WakeMonitor();
    gains = [];
    await m.start({ fixture: true });
    const tone = gains[0]!; // the stand-in microphone's level (created first)
    expect(tone.gain.value).toBe(0);
    m.tone(true);
    expect(tone.gain.value).toBeCloseTo(0.3);
    m.stop();
  });

  it("takes exactly n samples across blocks", () => {
    const blocks = [new Float32Array([1, 2, 3]), new Float32Array([4, 5])];
    expect(Array.from(take(blocks, 4))).toEqual([1, 2, 3, 4]);
    expect(blocks).toHaveLength(1);
    expect(Array.from(blocks[0]!)).toEqual([5]);
  });
});

describe("when the window listens for the wake word", () => {
  it("only when the core allows it, voice is on with recognition ready, and the microphone is free", () => {
    const ok = { enabled: true, sttReady: true, capture: "off" as const };
    expect(shouldMonitor(status(), ok)).toBe(true);
    expect(shouldMonitor(status({ active: false }), ok)).toBe(false);
    expect(shouldMonitor(null, ok)).toBe(false);
    expect(shouldMonitor(status(), { ...ok, enabled: false })).toBe(false);
    expect(shouldMonitor(status(), { ...ok, sttReady: false })).toBe(false);
    expect(shouldMonitor(status(), { ...ok, capture: "listening" })).toBe(false);
  });

  it("states honestly what it is doing", () => {
    const v = { enabled: true, sttReady: true };
    expect(wakeStateText(status({ enabled: false }), "off", null, v).text).toContain("Off");
    expect(wakeStateText(status({ blocked: "Private mode is on, so the microphone is off." }), "off", null, v).text).toContain("not listening: Private mode");
    expect(wakeStateText(status(), "off", null, { ...v, sttReady: false }).text).toContain("speech recognition is not set up");
    expect(wakeStateText(status(), "suspended", null, v).text).toContain("click anywhere");
    expect(wakeStateText(status(), "monitoring", null, v)).toEqual({ text: "Listening for “ATLAS”, on this computer only.", tone: "accent" });
    expect(wakeStateText(status(), "error", "No microphone was found.", v).text).toContain("No microphone");
  });
});

describe("the wake-word indicator and settings", () => {
  // The default presence settings, as an old settings file without them reads; the section reads only these fields.
  const presence = SettingsSchema.shape.presence.parse(undefined);
  const base = { desktop: { shortcut: "Ctrl+Alt+Space" }, presence } as unknown as Settings;
  beforeEach(() => {
    updateSettings.mockReset().mockResolvedValue(base);
    settingsGet.mockReset().mockResolvedValue({ ...base, presence: { ...base.presence, wake_word: true } });
    voiceInstall.mockReset();
    wakeStatus.mockReset().mockResolvedValue(status());
  });

  it("shows nothing while the wake word is off; when on, one click turns it off", async () => {
    useWake.setState({ status: status({ enabled: false }) });
    const wrapped = () => (
      <TooltipProvider>
        <WakeIndicator />
      </TooltipProvider>
    );
    const { container, rerender } = render(wrapped());
    expect(container.querySelector("[data-wake-indicator]")).toBeNull();
    useWake.setState({ status: status() });
    rerender(wrapped());
    const btn = container.querySelector("[data-wake-indicator]") as HTMLButtonElement;
    expect(btn.getAttribute("aria-label")).toContain("Click to turn off");
    await act(async () => {
      fireEvent.click(btn);
      await flush();
    });
    expect(updateSettings).toHaveBeenCalledOnce();
    expect(updateSettings.mock.calls[0]![0].presence.wake_word).toBe(false);
  });

  it("is off by default, cannot be turned on in Private mode, and offers the verified download", async () => {
    expect(base.presence).toMatchObject({ wake_word: false, wake_sensitivity: "balanced", wake_cooldown_ms: 2000 });
    const save = vi.fn().mockResolvedValue(undefined);
    useWake.setState({ status: status({ enabled: false, model: { ...status().model, state: "not_installed" } }) });
    const { container, rerender } = render(<WakeSettings s={base} save={save} />);
    expect(screen.getByText(/Off: nothing listens/)).toBeTruthy();
    expect(screen.getByRole("button", { name: /Download \(16\.8 MB\)/ })).toBeTruthy();
    fireEvent.click(screen.getByRole("switch", { name: "Wake word" }));
    expect(save.mock.calls[0]![0].presence.wake_word).toBe(true);
    fireEvent.click(screen.getByRole("radio", { name: "High" }));
    expect(save.mock.calls[1]![0].presence.wake_sensitivity).toBe("high");
    fireEvent.click(screen.getByRole("radio", { name: "5 s" }));
    expect(save.mock.calls[2]![0].presence.wake_cooldown_ms).toBe(5000);
    voiceInstall.mockResolvedValue({});
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: /Download/ }));
      await flush();
    });
    expect(voiceInstall.mock.calls[0]![0]).toBe("wake-kws-zipformer-gigaspeech-3.3m");

    const priv = { ...base, presence: { ...base.presence, private: true } };
    rerender(<WakeSettings s={priv} save={save} />);
    expect((screen.getByRole("switch", { name: "Wake word" }) as HTMLButtonElement).disabled).toBe(true);
    expect(container.querySelector("[data-wake-diagnostics]")).not.toBeNull();
  });
});
