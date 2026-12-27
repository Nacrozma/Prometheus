/**
 * Turns hand landmarks (21 points per hand, MediaPipe's layout, normalised 0..1 in the camera
 * image) into spatial gestures. Pure and deterministic, so it is tested with synthetic hands.
 *
 * Gestures only manipulate the canvas (select, move, scale, rotate a 3D preview, put a card
 * aside). The engine has no way to approve, send, delete, run or grant anything: its output is a
 * closed list of event types, and the Workshop maps each to a canvas method.
 */

export interface Pt {
  x: number;
  y: number;
  z?: number;
}

export type GestureEvent =
  | { type: "cursor"; x: number; y: number; pinching: boolean; pose: Pose }
  | { type: "pinch_start"; x: number; y: number }
  | { type: "pinch_move"; dx: number; dy: number }
  | { type: "pinch_end" }
  | { type: "double_pinch"; x: number; y: number }
  | { type: "grab_start"; x: number; y: number }
  | { type: "grab_move"; dx: number; dy: number }
  | { type: "grab_end" }
  | { type: "flick"; direction: "left" | "right" }
  | { type: "lost" }
  | { type: "found" };

export type Pose = "open" | "pinch" | "fist" | "claw" | "other";

export const GESTURE_TYPES: GestureEvent["type"][] = ["cursor", "pinch_start", "pinch_move", "pinch_end", "double_pinch", "grab_start", "grab_move", "grab_end", "flick", "lost", "found"];

export interface GestureConfig {
  /** 1 (deliberate) ..= 10 (reacts to small movements). */
  sensitivity: number;
  /** Thumb-to-index distance / hand size below which the hand is pinching (calibrated). */
  pinchThreshold: number;
  /** The camera image is mirrored on screen (selfie view). */
  mirror: boolean;
}

export const DEFAULT_PINCH = 0.33;
const dist = (a: Pt, b: Pt) => Math.hypot(a.x - b.x, a.y - b.y);

/** Hand size: wrist to the middle finger's knuckle. */
export function handSize(l: Pt[]): number {
  return dist(l[0]!, l[9]!) || 1e-6;
}

export function pinchRatio(l: Pt[]): number {
  return dist(l[4]!, l[8]!) / handSize(l);
}

/** How far each finger (index..pinky) reaches out: tip-to-wrist over knuckle-to-wrist. */
function reach(l: Pt[]): number[] {
  return [
    [8, 5],
    [12, 9],
    [16, 13],
    [20, 17],
  ].map(([tip, mcp]) => dist(l[tip!]!, l[0]!) / (dist(l[mcp!]!, l[0]!) || 1e-6));
}

export function classify(l: Pt[], pinchThreshold = DEFAULT_PINCH): Pose {
  if (l.length < 21) return "other";
  const r = reach(l);
  const curled = r.filter((v) => v < 1.15).length;
  const bent = r.filter((v) => v >= 1.15 && v < 1.6).length;
  const open = r.filter((v) => v >= 1.6).length;
  if (curled === 4) return "fist";
  if (pinchRatio(l) < pinchThreshold && r[0]! >= 1.0) return "pinch";
  if (bent >= 3 && open === 0) return "claw";
  if (open >= 3) return "open";
  return "other";
}

/** Follow the hand frame by frame and emit gestures. */
export class GestureEngine {
  private cfg: GestureConfig;
  private smooth: Pt | null = null;
  private pinching = false;
  private grabbing = false;
  private lastPinchStart = -1e9;
  private lastPinchEnd = -1e9;
  private pinchStartedAt = 0;
  private lastClawAt = -1e9;
  private seen = false;
  private lastSeenAt = 0;
  private history: { x: number; t: number }[] = [];
  private lastFlickAt = -1e9;

  constructor(cfg: GestureConfig) {
    this.cfg = cfg;
  }

  configure(cfg: Partial<GestureConfig>) {
    this.cfg = { ...this.cfg, ...cfg };
  }

  /** `l`: the primary hand's landmarks, or null when no hand is visible. `t`: milliseconds. */
  update(l: Pt[] | null, t: number): GestureEvent[] {
    const out: GestureEvent[] = [];
    const s = Math.min(10, Math.max(1, this.cfg.sensitivity));
    if (!l || l.length < 21) {
      if (this.seen && t - this.lastSeenAt > 500) {
        this.seen = false;
        if (this.pinching) out.push({ type: "pinch_end" });
        if (this.grabbing) out.push({ type: "grab_end" });
        this.pinching = this.grabbing = false;
        this.smooth = null;
        this.history = [];
        out.push({ type: "lost" });
      }
      return out;
    }
    if (!this.seen) out.push({ type: "found" });
    this.seen = true;
    this.lastSeenAt = t;

    const pose = classify(l, this.pinching ? this.cfg.pinchThreshold * 1.35 : this.cfg.pinchThreshold);
    // Cursor: between thumb and index tips while pinching, else the index tip.
    const raw = pose === "pinch" ? { x: (l[4]!.x + l[8]!.x) / 2, y: (l[4]!.y + l[8]!.y) / 2 } : pose === "fist" || pose === "claw" ? l[9]! : l[8]!;
    const px = this.cfg.mirror ? 1 - raw.x : raw.x;
    const alpha = 0.2 + s * 0.05; // more sensitive: follows faster
    const prev = this.smooth;
    this.smooth = prev ? { x: prev.x + (px - prev.x) * alpha, y: prev.y + (raw.y - prev.y) * alpha } : { x: px, y: raw.y };
    const cur = this.smooth;
    const dx = prev ? cur.x - prev.x : 0;
    const dy = prev ? cur.y - prev.y : 0;
    const dead = 0.004 * (11 - s) * 0.25; // ignore jitter
    const moved = Math.hypot(dx, dy) > dead;

    // Pinch: select, then hold and move.
    if (pose === "pinch" && !this.pinching && !this.grabbing) {
      this.pinching = true;
      this.pinchStartedAt = t;
      const quickRepeat = t - this.lastPinchStart < 450 && t - this.lastPinchEnd < 300;
      out.push(quickRepeat ? { type: "double_pinch", x: cur.x, y: cur.y } : { type: "pinch_start", x: cur.x, y: cur.y });
      this.lastPinchStart = t;
    } else if (this.pinching && pose !== "pinch") {
      this.pinching = false;
      this.lastPinchEnd = t;
      out.push({ type: "pinch_end" });
    } else if (this.pinching && moved && t - this.pinchStartedAt > 60) {
      out.push({ type: "pinch_move", dx, dy });
    }

    // Claw, then fist within 800 ms: grab and pull.
    if (pose === "claw") this.lastClawAt = t;
    if (pose === "fist" && !this.grabbing && !this.pinching && t - this.lastClawAt < 800) {
      this.grabbing = true;
      out.push({ type: "grab_start", x: cur.x, y: cur.y });
    } else if (this.grabbing && pose !== "fist") {
      this.grabbing = false;
      out.push({ type: "grab_end" });
    } else if (this.grabbing && moved) {
      out.push({ type: "grab_move", dx, dy });
    }

    // Flick: a fast sideways sweep of an open hand.
    this.history.push({ x: cur.x, t });
    this.history = this.history.filter((h) => t - h.t <= 160);
    if (pose === "open" && !this.pinching && !this.grabbing && t - this.lastFlickAt > 700 && this.history.length >= 3) {
      const first = this.history[0]!;
      const span = (t - first.t) / 1000;
      const v = span > 0 ? (cur.x - first.x) / span : 0;
      const need = 3.2 - s * 0.2; // screen widths per second
      if (Math.abs(v) > need) {
        this.lastFlickAt = t;
        this.history = [];
        out.push({ type: "flick", direction: v > 0 ? "right" : "left" });
      }
    }

    out.push({ type: "cursor", x: cur.x, y: cur.y, pinching: this.pinching, pose });
    return out;
  }
}

// ------------------------------------------------------------ synthetic hands (tests, calibration UI)

/** A synthetic right hand at (cx, cy) with the given pose, for tests and the hint diagram. */
export function syntheticHand(pose: "open" | "pinch" | "fist" | "claw", cx = 0.5, cy = 0.6, size = 0.12): Pt[] {
  const p: Pt[] = new Array(21);
  const wrist = { x: cx, y: cy };
  p[0] = wrist;
  // Knuckles fanned above the wrist.
  const knuckles = [
    [-0.55, -0.9],
    [-0.2, -1.0],
    [0.15, -0.98],
    [0.45, -0.88],
  ];
  const ext = pose === "open" ? 1.9 : pose === "claw" ? 1.35 : pose === "fist" ? 0.85 : 1.9;
  knuckles.forEach(([kx, ky], f) => {
    const base = 5 + f * 4;
    const k = { x: cx + kx! * size, y: cy + ky! * size };
    p[base] = k;
    const tipScale = f === 0 && pose === "pinch" ? 1.55 : ext;
    const tip = { x: cx + kx! * size * tipScale, y: cy + ky! * size * tipScale };
    p[base + 1] = { x: (k.x * 2 + tip.x) / 3, y: (k.y * 2 + tip.y) / 3 };
    p[base + 2] = { x: (k.x + tip.x * 2) / 3, y: (k.y + tip.y * 2) / 3 };
    p[base + 3] = tip;
  });
  // Thumb: out to the side, or touching the index tip when pinching.
  const thumbTip = pose === "pinch" ? { x: p[8]!.x + 0.01 * size, y: p[8]!.y + 0.02 * size } : { x: cx - 1.1 * size, y: cy - 0.35 * size };
  p[1] = { x: cx - 0.4 * size, y: cy - 0.15 * size };
  p[2] = { x: (p[1].x + thumbTip.x) / 2, y: (p[1].y + thumbTip.y) / 2 };
  p[3] = { x: (p[2].x + thumbTip.x) / 2, y: (p[2].y + thumbTip.y) / 2 };
  p[4] = thumbTip;
  return p;
}
