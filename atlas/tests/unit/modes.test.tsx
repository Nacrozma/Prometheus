import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { Settings } from "@/lib/schemas";

const settingsGet = vi.fn();
const updateSettings = vi.fn();
vi.mock("@/lib/bridge", () => ({
  AtlasError: class AtlasError extends Error {},
  isTauri: () => false,
  api: { settings: () => settingsGet(), updateSettings: (s: unknown) => updateSettings(s) },
}));
vi.mock("sonner", () => ({ toast: Object.assign(vi.fn(), { error: vi.fn(), message: vi.fn() }) }));

const { chooseMode, currentChoice, ModeMenu, ModePicker } = await import("@/features/presence/ConversationModes");
const { SettingsSchema } = await import("@/lib/schemas");

function settings(presence: Partial<Settings["presence"]> = {}): Settings {
  const p = SettingsSchema.shape.presence.parse(undefined);
  return { presence: { ...p, ...presence } } as unknown as Settings;
}

describe("conversation modes", () => {
  beforeEach(() => {
    settingsGet.mockReset();
    updateSettings.mockReset().mockImplementation(async (s: Settings) => s);
  });

  it("reviewing before sending is the default, and Private is shown as the fourth choice", () => {
    const p = SettingsSchema.shape.presence.parse(undefined);
    expect(p.mode).toBe("review");
    expect(p.acknowledge_wake).toBe(true);
    expect(currentChoice({ private: false, mode: "push_to_talk" })).toBe("push_to_talk");
    expect(currentChoice({ private: true, mode: "push_to_talk" })).toBe("private");
  });

  it("choosing applies at once in one save: Hands-free turns the wake word on, Private keeps the mode for later", async () => {
    settingsGet.mockResolvedValue(settings({ mode: "review", wake_word: false }));
    await chooseMode("hands_free");
    expect(updateSettings.mock.calls[0]![0].presence).toMatchObject({ mode: "hands_free", wake_word: true, private: false });

    settingsGet.mockResolvedValue(settings({ mode: "hands_free", wake_word: true }));
    await chooseMode("private");
    expect(updateSettings.mock.calls[1]![0].presence).toMatchObject({ mode: "hands_free", private: true });

    // Leaving Private for push-to-talk: the wake word setting is kept (push-to-talk just pauses it).
    settingsGet.mockResolvedValue(settings({ mode: "hands_free", wake_word: true, private: true }));
    await chooseMode("push_to_talk");
    expect(updateSettings.mock.calls[2]![0].presence).toMatchObject({ mode: "push_to_talk", wake_word: true, private: false });
  });

  it("the picker shows what each mode does and reports the choice", () => {
    const onChange = vi.fn();
    render(<ModePicker value="review" onChange={onChange} />);
    expect(screen.getByRole("radio", { name: /Review before sending/ }).getAttribute("aria-checked")).toBe("true");
    expect(screen.getByText(/sent when you pause/)).toBeTruthy();
    fireEvent.click(screen.getByRole("radio", { name: /Hands-free/ }));
    expect(onChange).toHaveBeenCalledWith("hands_free");
  });

  it("the menu beside the microphone switches modes and closes with Escape", () => {
    const onChange = vi.fn();
    render(<ModeMenu value="push_to_talk" onChange={onChange} />);
    const button = screen.getByRole("button", { name: /Voice mode: Push-to-talk/ });
    fireEvent.click(button);
    expect(screen.getByRole("menu")).toBeTruthy();
    fireEvent.keyDown(document, { key: "Escape" });
    expect(screen.queryByRole("menu")).toBeNull();
    fireEvent.click(button);
    fireEvent.click(screen.getByRole("menuitemradio", { name: /Private/ }));
    expect(onChange).toHaveBeenCalledWith("private");
    expect(screen.queryByRole("menu")).toBeNull();
    // Choosing the current mode changes nothing.
    fireEvent.click(button);
    fireEvent.click(screen.getByRole("menuitemradio", { name: /Push-to-talk/ }));
    expect(onChange).toHaveBeenCalledTimes(1);
  });
});
