import { describe, expect, it, vi } from "vitest";

vi.mock("@/lib/bridge", () => ({ isTauri: () => false, AtlasError: class extends Error {}, api: {} }));
vi.mock("@tauri-apps/api/event", () => ({ listen: vi.fn().mockResolvedValue(() => {}) }));

const { NAV, SECTIONS, sectionOf } = await import("@/app/Rail");

describe("Command Centre navigation (1.0)", () => {
  it("has the ten sections, in order, each with at least one page or the Settings button", () => {
    expect(SECTIONS.map(([, n]) => n)).toEqual(["Home", "Intelligence", "ORBIT", "Projects", "Tasks", "Forge", "Research", "Memory", "Activity", "Settings"]);
    for (const [key] of SECTIONS) expect(NAV.some((n) => n.section === key) || key === "settings").toBe(true);
  });

  it("keeps every 0.7.0 page, label and shortcut reachable", () => {
    // The labels the end-to-end suite and people rely on.
    const labels = NAV.map((n) => n.label);
    for (const l of ["Home", "Companion", "ORBIT", "Tasks", "Atlas Map", "Atlas Forge", "Siblings", "Mission Control", "Projects", "Memory", "Files", "Knowledge Vault", "Specialists", "Trust Center", "Integrations", "Voice"]) expect(labels).toContain(l);
    expect(new Set(NAV.map((n) => n.route)).size).toBe(NAV.length);
    const keys = NAV.map((n) => n.shortcut).filter(Boolean);
    expect(new Set(keys).size).toBe(keys.length);
    expect(Object.fromEntries(NAV.filter((n) => n.shortcut).map((n) => [n.shortcut, n.route]))).toEqual({ "1": "home", "2": "companion", "3": "map", "4": "forge", "5": "mission", "6": "projects", "7": "memory", "8": "files", "9": "integrations" });
  });

  it("maps pages to their section", () => {
    expect(sectionOf("vault")).toBe("research");
    expect(sectionOf("trust")).toBe("activity");
    expect(sectionOf("settings")).toBe("settings");
  });
});
