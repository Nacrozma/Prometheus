import { describe, expect, it, vi } from "vitest";
import { deriveActivity, orbPhase, toolState, type ActivityInput } from "@/features/workshop/activity";
import { arrange, CARD_H, CARD_W, CORE_CLEAR, fileCard, fileKind, freeSlot, previewMode, type CardData } from "@/features/workshop/cards";
import { frameBudget } from "@/features/workshop/circuit";
import { applyGesture } from "@/features/workshop/hands/HandTracking";
import type { CanvasController } from "@/features/workshop/SpatialCanvas";
import type { TurnState } from "@/state/turns";

const idle: ActivityInput = { turns: [], voice: "idle", approvals: [], tasks: [], missions: [] };
const turn = (tools: TurnState["tools"], running = true): TurnState => ({ running, text: "", reasoning: "", tools, notices: [], revision: 0 });

describe("workshop activity comes only from real events", () => {
  it("is idle when nothing is happening", () => {
    expect(deriveActivity(idle).state).toBe("idle");
  });
  it("maps live tools to their real kind of work", () => {
    expect(toolState("web.search")).toBe("searching");
    expect(toolState("files.read")).toBe("reading");
    expect(toolState("forge.run_tests")).toBe("verifying");
    expect(toolState("forge.write_file")).toBe("executing");
    const a = deriveActivity({ ...idle, turns: [turn([{ key: "1", toolId: "web.search", status: "running" }])] });
    expect(a.state).toBe("searching");
    expect(a.source).toContain("web.search");
  });
  it("finished tools do not keep the state busy", () => {
    expect(deriveActivity({ ...idle, turns: [turn([{ key: "1", toolId: "web.search", status: "succeeded" }], false)] }).state).toBe("idle");
  });
  it("a pending approval outranks everything but errors, and names the action", () => {
    const a = deriveActivity({
      ...idle,
      voice: "listening",
      approvals: [{ tool_id: "forge.write_file", preview: { action: "Write file", target: "src/a.ts" } as never }],
    });
    expect(a.state).toBe("approval");
    expect(a.detail).toContain("Write file src/a.ts");
  });
  it("voice states come from the voice engine", () => {
    expect(deriveActivity({ ...idle, voice: "listening" }).state).toBe("listening");
    expect(deriveActivity({ ...idle, voice: "speaking" }).state).toBe("speaking");
    expect(deriveActivity({ ...idle, voice: "error" }).state).toBe("error");
  });
  it("a failed turn shows briefly as an error, then clears", () => {
    expect(deriveActivity({ ...idle, lastOutcome: { outcome: "failed", ago: 1000 } }).state).toBe("error");
    expect(deriveActivity({ ...idle, lastOutcome: { outcome: "failed", ago: 9000 } }).state).toBe("idle");
    expect(deriveActivity({ ...idle, lastOutcome: { outcome: "cancelled", ago: 1000 } }).state).toBe("interrupted");
  });
  it("task status drives planning, executing and verifying", () => {
    expect(deriveActivity({ ...idle, tasks: [{ status: "planning", request: "x", step_count: 3 }] }).state).toBe("planning");
    expect(deriveActivity({ ...idle, tasks: [{ status: "running", request: "x", step_count: 3 }] }).state).toBe("executing");
    expect(deriveActivity({ ...idle, tasks: [{ status: "verifying", request: "x", step_count: 3 }] }).state).toBe("verifying");
  });
  it("the orb vocabulary follows the same activity", () => {
    expect(orbPhase(deriveActivity({ ...idle, tasks: [{ status: "running", request: "x", step_count: 1 }] }), false)).toBe("thinking");
    expect(orbPhase(deriveActivity(idle), true)).toBe("offline");
    // Voice not set up is not "offline": ATLAS still works by text.
    expect(orbPhase(deriveActivity({ ...idle, voice: "offline" }), false)).toBe("idle");
    expect(orbPhase(deriveActivity({ ...idle, voice: "speaking" }), false)).toBe("speaking");
  });
  it("animation is cheap when idle and still under reduced motion", () => {
    expect(frameBudget({ state: "idle", reduced: true })).toBe(0);
    expect(frameBudget({ state: "executing", reduced: true })).toBe(0);
    expect(frameBudget({ state: "idle", reduced: false })).toBeLessThanOrEqual(12);
    expect(frameBudget({ state: "executing", reduced: false })).toBe(60);
  });
});

describe("workshop cards", () => {
  it("classifies files and only previews supported formats", () => {
    expect(fileKind("part.stl")).toBe("model");
    expect(fileKind("photo.JPG")).toBe("image");
    expect(fileKind("spec.pdf")).toBe("pdf");
    expect(previewMode("pdf", "spec.pdf")).toBe("document");
    expect(previewMode("model", "a.stl")).toBe("model");
    // SVG can carry scripts: never rendered as an image.
    expect(previewMode(fileKind("logo.svg"), "logo.svg")).not.toBe("image");
    expect(fileCard({ name: "src", path: "src", kind: "dir", bytes: null }).key).toBe("dir:src");
  });
  it("keeps saved places, gives new cards a place clear of the core, and remembers put-aside cards", () => {
    const cards: CardData[] = [
      fileCard({ name: "a.txt", path: "a.txt", kind: "file", bytes: 1 }),
      fileCard({ name: "b.txt", path: "b.txt", kind: "file", bytes: 1 }),
    ];
    const saved = [
      { key: "file:a.txt", x: 900, y: 900, scale: 2, group: "g", hidden: false, pinned: false },
      { key: "file:gone.txt", x: 0, y: 0, scale: 1, group: null, hidden: true, pinned: false },
    ];
    const out = arrange(cards, saved);
    expect(out.find((p) => p.key === "file:a.txt")).toMatchObject({ x: 900, y: 900, scale: 2, group: "g" });
    const b = out.find((p) => p.key === "file:b.txt")!;
    const overlapsCore = b.x < CORE_CLEAR.w / 2 && b.x + CARD_W > -CORE_CLEAR.w / 2 && b.y < CORE_CLEAR.h / 2 && b.y + CARD_H > -CORE_CLEAR.h / 2;
    expect(overlapsCore).toBe(false);
    expect(out.some((p) => p.key === "file:gone.txt" && p.hidden)).toBe(true);
    // Arrange (reset) moves cards but keeps groups and put-aside flags.
    const reset = arrange(cards, saved, { reset: true });
    expect(reset.find((p) => p.key === "file:a.txt")).toMatchObject({ group: "g", scale: 1 });
  });
});

describe("new cards find free space", () => {
  it("never land on a saved card, even one dragged into the first slot", () => {
    const first = arrange([fileCard({ name: "a.txt", path: "a.txt", kind: "file", bytes: 1 })], [])[0]!;
    const saved = [{ ...first, key: "file:moved.txt" }];
    const cards = [fileCard({ name: "moved.txt", path: "moved.txt", kind: "file", bytes: 1 }), ...Array.from({ length: 30 }, (_, i) => fileCard({ name: `f${i}.txt`, path: `f${i}.txt`, kind: "file", bytes: 1 }))];
    const out = arrange(cards, saved);
    expect(out.find((p) => p.key === "file:moved.txt")).toMatchObject({ x: first.x, y: first.y });
    expect(out).toHaveLength(31);
    for (const p of out) {
      const hit = (q: typeof p) => p !== q && p.x < q.x + CARD_W && p.x + CARD_W > q.x && p.y < q.y + CARD_H && p.y + CARD_H > q.y;
      expect(out.some(hit), p.key).toBe(false);
    }
    expect(freeSlot("files", out)).toBeDefined();
  });
});

describe("gestures only ever drive the canvas", () => {
  const fakeCanvas = () => {
    let sel: string | null = null;
    const c = {
      hit: vi.fn(() => "file:a.txt"),
      select: vi.fn((k: string | null) => (sel = k)),
      moveBy: vi.fn(),
      scale: vi.fn(),
      aside: vi.fn(),
      open: vi.fn(),
      selected: vi.fn(() => sel),
    };
    return c as typeof c & CanvasController;
  };
  const rect = { left: 0, top: 0, width: 1000, height: 500 };
  const state = () => ({ drag: null as string | null, grab: null as string | null, scale: false, hover: null as string | null });

  it("pinch selects and drags the card under the hand", () => {
    const canvas = fakeCanvas();
    const s = state();
    const ctx = { canvas, model: null, previewOpen: false, rect, state: s };
    applyGesture({ type: "pinch_start", x: 0.5, y: 0.5 }, ctx);
    expect(canvas.select).toHaveBeenCalledWith("file:a.txt");
    applyGesture({ type: "pinch_move", dx: 0.01, dy: 0.02 }, ctx);
    expect(canvas.moveBy).toHaveBeenCalledWith("file:a.txt", 10, 10);
    applyGesture({ type: "pinch_end" }, ctx);
    expect(s.drag).toBeNull();
  });
  it("a flick puts the card aside (undoable) and never opens or deletes", () => {
    const canvas = fakeCanvas();
    const s = { ...state(), hover: "file:a.txt" };
    applyGesture({ type: "flick", direction: "left" }, { canvas, model: null, previewOpen: false, rect, state: s });
    expect(canvas.aside).toHaveBeenCalledWith("file:a.txt");
    expect(canvas.open).not.toHaveBeenCalled();
  });
  it("in a 3D preview, pinch-move rotates the model and leaves cards alone", () => {
    const canvas = fakeCanvas();
    const model = { rotateBy: vi.fn(), zoomBy: vi.fn(), reset: vi.fn() };
    const s = state();
    const ctx = { canvas, model, previewOpen: true, rect, state: s };
    applyGesture({ type: "pinch_start", x: 0.5, y: 0.5 }, ctx);
    applyGesture({ type: "pinch_move", dx: 0.1, dy: 0 }, ctx);
    expect(model.rotateBy).toHaveBeenCalled();
    expect(canvas.moveBy).not.toHaveBeenCalled();
    expect(canvas.select).not.toHaveBeenCalled();
  });
});
