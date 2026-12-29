import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { Settings } from "@/lib/schemas";

const setPrivate = vi.fn();
const presenceEvent = vi.fn().mockResolvedValue({});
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
    presenceSetPrivate: (on: boolean) => setPrivate(on),
    presenceEvent: (...a: unknown[]) => presenceEvent(...a),
    presenceStatus: vi.fn().mockResolvedValue(null),
    desktopStatus: vi.fn().mockResolvedValue({
      platform: "windows",
      tray_supported: true,
      tray_visible: true,
      shortcut_supported: true,
      shortcut_registered: null,
      shortcut_error: null,
      talk_registered: "Ctrl+Shift+Space",
      talk_error: null,
      notifications_supported: true,
      single_instance: true,
      notes: [],
      test_notifications_shown: null,
    }),
  },
}));

vi.mock("@/lib/events", () => ({ onChange: () => () => {} }));
vi.mock("@tauri-apps/api/event", () => ({ listen: () => Promise.resolve(() => {}) }));

const { voiceEvents, usePresence } = await import("@/features/presence/PresenceBridge");
const { PresenceSettingsSection, PRESENCE_LABEL } = await import("@/features/presence/PresenceSettings");
const { PresenceSnapshotSchema, PresenceStateSchema } = await import("@/lib/schemas");

const snap = (over: Record<string, unknown> = {}) =>
  PresenceSnapshotSchema.parse({
    state: "idle",
    capture: "off",
    playback: "idle",
    private: false,
    mic_live: false,
    can_listen: true,
    error: null,
    activity: { turns: 0, working: 0, approvals: 0 },
    seq: 1,
    since_ms: 0,
    ...over,
  });

describe("Presence: what the voice did, as events for the core", () => {
  const base = { playback: "idle", error: null as string | null, interruptedAt: 0 };
  it("reports speech starting, finishing and being interrupted", () => {
    expect(voiceEvents(base, { ...base, playback: "speaking" })).toEqual([{ kind: "speak_start" }]);
    expect(voiceEvents({ ...base, playback: "speaking" }, base)).toEqual([{ kind: "speak_end" }]);
    expect(voiceEvents({ ...base, playback: "speaking" }, { ...base, interruptedAt: 5 })).toEqual([
      { kind: "interrupt" },
    ]);
    // Pausing is not the end of speech.
    expect(voiceEvents({ ...base, playback: "speaking" }, { ...base, playback: "paused" })).toEqual([]);
  });
  it("reports failures and their dismissal, and nothing when nothing changed", () => {
    expect(voiceEvents(base, { ...base, error: "The microphone was disconnected." })).toEqual([
      { kind: "failure", reason: "The microphone was disconnected." },
    ]);
    expect(voiceEvents({ ...base, error: "x" }, base)).toEqual([{ kind: "clear_error" }]);
    expect(voiceEvents(base, base)).toEqual([]);
    // Private mode refusing the microphone is not a voice failure: the core keeps showing Private.
    expect(voiceEvents(base, { ...base, error: "Private mode is on, so the microphone is off." }, true)).toEqual([]);
  });
  it("has a plain label for every state the core can report", () => {
    for (const s of PresenceStateSchema.options) expect(PRESENCE_LABEL[s]).toBeTruthy();
    expect(() => snap({ state: "approve_everything" })).toThrow();
  });
});

describe("Settings → Presence", () => {
  beforeEach(() => {
    setPrivate.mockReset();
    usePresence.setState({ snap: snap() });
  });
  // The section reads only these fields.
  const settings = (presence: Record<string, unknown> = {}) =>
    ({
      desktop: { shortcut: "Ctrl+Alt+Space" },
      presence: { private: false, talk_shortcut_enabled: false, talk_shortcut: "Ctrl+Shift+Space", ...presence },
    }) as unknown as Settings;

  it("asks the core to turn Private mode on and shows the microphone state it reports", async () => {
    setPrivate.mockResolvedValue(snap({ state: "private", private: true, can_listen: false }));
    render(<PresenceSettingsSection s={settings()} save={vi.fn()} />);
    expect(document.querySelector("[data-mic]")?.getAttribute("data-mic")).toBe("off");
    fireEvent.click(screen.getByRole("switch", { name: "Private mode" }));
    expect(setPrivate).toHaveBeenCalledWith(true);
    await vi.waitFor(() => expect(usePresence.getState().snap?.private).toBe(true));
  });

  it("shows the microphone as on only when the core says it is capturing", () => {
    usePresence.setState({ snap: snap({ state: "listening", capture: "listening", mic_live: true }) });
    render(<PresenceSettingsSection s={settings()} save={vi.fn()} />);
    expect(document.querySelector("[data-mic]")?.getAttribute("data-mic")).toBe("on");
    expect(document.querySelector("[data-presence-state]")?.getAttribute("data-presence-state")).toBe("listening");
  });

  it("saves the talk shortcut switch through the settings and warns when it matches the summon keys", async () => {
    const save = vi.fn().mockResolvedValue(undefined);
    const s = settings({ talk_shortcut: "Ctrl+Alt+Space" });
    render(<PresenceSettingsSection s={s} save={save} />);
    expect(screen.getByText(/same keys as the summon shortcut/)).toBeTruthy();
    fireEvent.click(screen.getByRole("switch", { name: "Talk shortcut" }));
    expect(save.mock.calls[0]![0].presence.talk_shortcut_enabled).toBe(true);
  });
});
