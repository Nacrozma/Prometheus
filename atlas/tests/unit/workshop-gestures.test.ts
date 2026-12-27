import { describe, expect, it } from "vitest";
import { classify, GESTURE_TYPES, GestureEngine, syntheticHand } from "@/features/workshop/hands/gestures";

const engine = (sensitivity = 5) => new GestureEngine({ sensitivity, pinchThreshold: 0.33, mirror: false });

describe("hand pose classification", () => {
  it("recognises open, pinch, fist and claw", () => {
    expect(classify(syntheticHand("open"))).toBe("open");
    expect(classify(syntheticHand("pinch"))).toBe("pinch");
    expect(classify(syntheticHand("fist"))).toBe("fist");
    expect(classify(syntheticHand("claw"))).toBe("claw");
  });
  it("is not fooled by an incomplete hand", () => {
    expect(classify(syntheticHand("open").slice(0, 10))).toBe("other");
  });
});

describe("gesture engine", () => {
  it("pinch selects, pinch-and-move drags, release ends", () => {
    const g = engine();
    g.update(syntheticHand("open", 0.5, 0.6), 0);
    const start = g.update(syntheticHand("pinch", 0.5, 0.6), 33).map((e) => e.type);
    expect(start).toContain("pinch_start");
    let moves = 0;
    for (let i = 1; i <= 10; i++) moves += g.update(syntheticHand("pinch", 0.5 + i * 0.02, 0.6), 33 + i * 33).filter((e) => e.type === "pinch_move").length;
    expect(moves).toBeGreaterThan(3);
    expect(g.update(syntheticHand("open", 0.7, 0.6), 500).map((e) => e.type)).toContain("pinch_end");
  });

  it("two quick pinches are a double pinch", () => {
    const g = engine();
    g.update(syntheticHand("pinch"), 0);
    g.update(syntheticHand("open"), 120);
    const second = g.update(syntheticHand("pinch"), 240).map((e) => e.type);
    expect(second).toContain("double_pinch");
    expect(second).not.toContain("pinch_start");
  });

  it("claw then fist grabs; opening releases", () => {
    const g = engine();
    g.update(syntheticHand("claw"), 0);
    expect(g.update(syntheticHand("fist"), 200).map((e) => e.type)).toContain("grab_start");
    expect(g.update(syntheticHand("fist", 0.6, 0.6), 240).map((e) => e.type)).toContain("grab_move");
    expect(g.update(syntheticHand("open"), 300).map((e) => e.type)).toContain("grab_end");
  });

  it("a fist without a claw first does not grab", () => {
    const g = engine();
    g.update(syntheticHand("open"), 0);
    expect(g.update(syntheticHand("fist"), 2000).map((e) => e.type)).not.toContain("grab_start");
  });

  it("a fast sideways sweep of an open hand is a flick; slow movement is not", () => {
    const fast = engine();
    const flicks: string[] = [];
    for (let i = 0; i < 6; i++) flicks.push(...fast.update(syntheticHand("open", 0.2 + i * 0.12, 0.6), i * 25).map((e) => e.type));
    expect(flicks).toContain("flick");
    const slow = engine();
    const none: string[] = [];
    for (let i = 0; i < 30; i++) none.push(...slow.update(syntheticHand("open", 0.2 + i * 0.01, 0.6), i * 33).map((e) => e.type));
    expect(none).not.toContain("flick");
  });

  it("losing the hand ends any drag and reports it", () => {
    const g = engine();
    g.update(syntheticHand("pinch"), 0);
    expect(g.update(null, 200)).toEqual([]);
    const lost = g.update(null, 700).map((e) => e.type);
    expect(lost).toEqual(["pinch_end", "lost"]);
    expect(g.update(syntheticHand("open"), 800).map((e) => e.type)).toContain("found");
  });

  it("can only ever emit spatial events (no approve, send, delete, run or grant)", () => {
    const g = engine(10);
    const seen = new Set<string>();
    const poses = ["open", "pinch", "fist", "claw"] as const;
    for (let i = 0; i < 400; i++) {
      const pose = poses[(i * 7) % 4]!;
      for (const e of g.update(i % 13 === 0 ? null : syntheticHand(pose, (i * 37) % 100 / 100, 0.5), i * 20)) seen.add(e.type);
    }
    for (const t of seen) expect(GESTURE_TYPES).toContain(t);
    for (const forbidden of ["approve", "send", "delete", "execute", "grant"]) expect(GESTURE_TYPES.join(" ")).not.toContain(forbidden);
  });
});
