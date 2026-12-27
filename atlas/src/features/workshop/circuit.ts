/**
 * The neural workspace visualizer: a circuit board drawn on a 2D canvas around the ATLAS core.
 *
 * Framework-free so the design mockup and the production workshop draw with exactly the same code.
 * It never decides what ATLAS is doing: the caller passes the activity state (derived from real
 * application events in `activity.ts`) and, while listening or speaking, the real audio level.
 *
 * Two kinds of motion, deliberately distinguishable:
 * - ambient: a few dim, slate-coloured vias that glint slowly (decoration only, never cyan pulses);
 * - activity: cyan/teal/amber pulses, sweeps and rings, drawn only for the state passed in.
 */

export type ActivityState =
  | "idle"
  | "listening"
  | "thinking"
  | "searching"
  | "reading"
  | "analysing"
  | "planning"
  | "executing"
  | "approval"
  | "verifying"
  | "speaking"
  | "interrupted"
  | "error";

export const STATE_LABEL: Record<ActivityState, string> = {
  idle: "IDLE",
  listening: "LISTENING",
  thinking: "THINKING",
  searching: "SEARCHING",
  reading: "READING FILES",
  analysing: "ANALYSING",
  planning: "PLANNING",
  executing: "EXECUTING",
  approval: "WAITING FOR APPROVAL",
  verifying: "VERIFYING",
  speaking: "SPEAKING",
  interrupted: "INTERRUPTED",
  error: "ERROR",
};

export interface CircuitInput {
  state: ActivityState;
  /** Real audio loudness 0..1 (listening or speaking); 0 otherwise. */
  level: number;
  /** performance.now() when the state began, for entry transitions. */
  since: number;
  /** Number of steps in the real plan or task, for the planning network (0 = unknown). */
  planSteps: number;
  reduced: boolean;
  /** "full" or "calm" (fewer, slower pulses). */
  intensity: "full" | "calm";
}

interface Pt {
  x: number;
  y: number;
}
interface Trace {
  pts: Pt[];
  len: number;
  /** Cumulative length at each point. */
  acc: number[];
  /** Direction angle from the core, radians. */
  angle: number;
  /** 0 = inner ring trace, 1 = long trace to the edge. */
  reach: number;
}

const TAU = Math.PI * 2;

/** Deterministic PRNG so the board is the same on every launch (and in the mockup). */
function rng(seed: number) {
  let s = seed >>> 0;
  return () => {
    s = (s + 0x6d2b79f5) >>> 0;
    let t = s;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

function measure(pts: Pt[]): { len: number; acc: number[] } {
  const acc = [0];
  let len = 0;
  for (let i = 1; i < pts.length; i++) {
    len += Math.hypot(pts[i]!.x - pts[i - 1]!.x, pts[i]!.y - pts[i - 1]!.y);
    acc.push(len);
  }
  return { len, acc };
}

/** Point at distance d along a trace. */
function along(t: Trace, d: number): Pt {
  if (d <= 0) return t.pts[0]!;
  if (d >= t.len) return t.pts[t.pts.length - 1]!;
  let i = 1;
  while (i < t.acc.length && t.acc[i]! < d) i++;
  const a = t.pts[i - 1]!;
  const b = t.pts[Math.min(i, t.pts.length - 1)]!;
  const seg = (t.acc[i] ?? t.len) - t.acc[i - 1]! || 1;
  const f = (d - t.acc[i - 1]!) / seg;
  return { x: a.x + (b.x - a.x) * f, y: a.y + (b.y - a.y) * f };
}

/** Build PCB-style traces: out of the core ring, then 45° bends toward the edges. */
export function buildBoard(w: number, h: number, seed = 7): { traces: Trace[]; vias: Pt[]; core: Pt; coreR: number } {
  const r = rng(seed);
  const core = { x: w / 2, y: h / 2 };
  const coreR = Math.max(46, Math.min(w, h) * 0.085);
  const traces: Trace[] = [];
  const vias: Pt[] = [];
  const count = Math.round(Math.min(64, Math.max(28, (w * h) / 16000)));
  const grid = 14;
  const snap = (v: number) => Math.round(v / grid) * grid;
  for (let i = 0; i < count; i++) {
    const angle = (i / count) * TAU + (r() - 0.5) * 0.08;
    const reach = r() < 0.72 ? 1 : 0;
    const start = { x: core.x + Math.cos(angle) * (coreR + 10), y: core.y + Math.sin(angle) * (coreR + 10) };
    const pts: Pt[] = [start];
    let x = start.x;
    let y = start.y;
    // Straight out along the nearest 45° direction, then bend, then run to the edge.
    const dir8 = Math.round(angle / (Math.PI / 4)) * (Math.PI / 4);
    const leg1 = coreR * (0.5 + r() * 1.6);
    x = snap(x + Math.cos(dir8) * leg1);
    y = snap(y + Math.sin(dir8) * leg1);
    pts.push({ x, y });
    const bend = dir8 + (r() < 0.5 ? -1 : 1) * (Math.PI / 4);
    const leg2 = coreR * (0.4 + r() * 1.4) * (reach ? 1.4 : 0.7);
    x = snap(x + Math.cos(bend) * leg2);
    y = snap(y + Math.sin(bend) * leg2);
    pts.push({ x, y });
    vias.push({ x, y });
    if (reach) {
      // Run outward in the original quadrant direction until the frame edge.
      const out = Math.abs(Math.cos(dir8)) > Math.abs(Math.sin(dir8)) ? { dx: Math.sign(Math.cos(dir8)), dy: 0 } : { dx: 0, dy: Math.sign(Math.sin(dir8)) };
      const margin = 18;
      const ex = out.dx > 0 ? w - margin : out.dx < 0 ? margin : x;
      const ey = out.dy > 0 ? h - margin : out.dy < 0 ? margin : y;
      const mid = { x: snap(x + (ex - x) * (0.35 + r() * 0.3)), y: snap(y + (ey - y) * (0.35 + r() * 0.3)) };
      pts.push(mid);
      if (r() < 0.55) vias.push(mid);
      pts.push({ x: ex, y: ey });
    }
    const m = measure(pts);
    traces.push({ pts, len: m.len, acc: m.acc, angle, reach });
  }
  return { traces, vias, core, coreR };
}

const C = {
  trace: "rgba(96, 165, 250, 0.10)",
  traceLong: "rgba(125, 211, 252, 0.09)",
  via: "rgba(125, 211, 252, 0.22)",
  grid: "rgba(125, 211, 252, 0.035)",
  ambient: "rgba(148, 163, 184, 0.30)",
  cyan: [60, 207, 230] as const,
  ice: [125, 243, 255] as const,
  teal: [45, 212, 191] as const,
  indigo: [129, 140, 248] as const,
  amber: [251, 191, 36] as const,
  green: [52, 211, 153] as const,
  red: [248, 113, 113] as const,
  slate: [148, 163, 184] as const,
};
type RGB = readonly [number, number, number];
const rgba = (c: RGB, a: number) => `rgba(${c[0]}, ${c[1]}, ${c[2]}, ${Math.max(0, Math.min(1, a)).toFixed(3)})`;

/** The colour that names each state on the ring and the label. */
export function stateColour(s: ActivityState): RGB {
  switch (s) {
    case "approval":
      return C.amber;
    case "verifying":
      return C.green;
    case "error":
      return C.red;
    case "interrupted":
      return C.slate;
    case "reading":
    case "analysing":
      return C.teal;
    case "planning":
      return C.indigo;
    case "speaking":
    case "listening":
      return C.ice;
    default:
      return C.cyan;
  }
}

/** Frames per second each state needs: idle and waiting states are cheap. */
export function frameBudget(input: Pick<CircuitInput, "state" | "reduced">): number {
  if (input.reduced) return 0; // one frame per change
  if (input.state === "idle" || input.state === "interrupted") return 12;
  if (input.state === "approval") return 24;
  return 60;
}

export class CircuitRenderer {
  private ctx: CanvasRenderingContext2D;
  private w = 0;
  private h = 0;
  private dpr = 1;
  private board: ReturnType<typeof buildBoard> | null = null;
  private stat: HTMLCanvasElement | OffscreenCanvas | null = null;

  constructor(private canvas: HTMLCanvasElement) {
    const ctx = canvas.getContext("2d");
    if (!ctx) throw new Error("2D canvas unavailable");
    this.ctx = ctx;
  }

  /** Call when the element's size changes. Rebuilds the static board layer. */
  resize(cssW: number, cssH: number, dpr = window.devicePixelRatio || 1) {
    this.dpr = Math.min(dpr, 1.5);
    this.w = Math.max(1, Math.round(cssW));
    this.h = Math.max(1, Math.round(cssH));
    this.canvas.width = Math.round(this.w * this.dpr);
    this.canvas.height = Math.round(this.h * this.dpr);
    this.board = buildBoard(this.w, this.h);
    this.stat = this.drawStatic();
  }

  /** Number of traces (for tests). */
  get traceCount() {
    return this.board?.traces.length ?? 0;
  }

  private drawStatic() {
    const b = this.board!;
    const off = typeof OffscreenCanvas !== "undefined" ? new OffscreenCanvas(this.canvas.width, this.canvas.height) : document.createElement("canvas");
    off.width = this.canvas.width;
    off.height = this.canvas.height;
    const g = off.getContext("2d") as CanvasRenderingContext2D | null;
    if (!g) return null;
    g.scale(this.dpr, this.dpr);
    // Fine dot grid.
    g.fillStyle = C.grid;
    for (let x = 7; x < this.w; x += 28) for (let y = 7; y < this.h; y += 28) g.fillRect(x, y, 1, 1);
    // Traces.
    g.lineCap = "round";
    g.lineJoin = "round";
    for (const t of b.traces) {
      g.strokeStyle = t.reach ? C.traceLong : C.trace;
      g.lineWidth = t.reach ? 1 : 1.2;
      g.beginPath();
      g.moveTo(t.pts[0]!.x, t.pts[0]!.y);
      for (const p of t.pts.slice(1)) g.lineTo(p.x, p.y);
      g.stroke();
      const end = t.pts[t.pts.length - 1]!;
      g.fillStyle = C.via;
      g.fillRect(end.x - 1.5, end.y - 1.5, 3, 3);
    }
    for (const v of b.vias) {
      g.strokeStyle = C.via;
      g.lineWidth = 1;
      g.beginPath();
      g.arc(v.x, v.y, 2.6, 0, TAU);
      g.stroke();
    }
    // Inner ring board outline.
    g.strokeStyle = "rgba(125, 211, 252, 0.10)";
    g.beginPath();
    g.arc(b.core.x, b.core.y, b.coreR + 10, 0, TAU);
    g.stroke();
    g.setLineDash([2, 6]);
    g.beginPath();
    g.arc(b.core.x, b.core.y, b.coreR * 2.1, 0, TAU);
    g.stroke();
    g.setLineDash([]);
    return off;
  }

  render(now: number, input: CircuitInput) {
    const b = this.board;
    if (!b) return;
    const g = this.ctx;
    g.setTransform(1, 0, 0, 1, 0, 0);
    g.clearRect(0, 0, this.canvas.width, this.canvas.height);
    if (this.stat) g.drawImage(this.stat as CanvasImageSource, 0, 0);
    g.setTransform(this.dpr, 0, 0, this.dpr, 0, 0);
    const t = input.reduced ? 0 : (now - input.since) / 1000;
    const T = input.reduced ? 0 : now / 1000;
    const calm = input.intensity === "calm" ? 0.55 : 1;
    const col = stateColour(input.state);
    const level = Math.max(0, Math.min(1, input.level));

    this.drawAmbient(T, input.reduced);

    switch (input.state) {
      case "idle":
        break;
      case "listening":
        // Pulses enter along nearby traces toward the core; brightness follows the microphone.
        this.pulses(T, col, { inward: true, onlyInner: true, count: 18 * calm, speed: 90, alpha: 0.35 + level * 1.6 });
        break;
      case "thinking":
        this.sequence(T, col, calm);
        break;
      case "searching":
        this.sweep(T, col, calm);
        this.pulses(T, col, { inward: false, count: 10 * calm, speed: 160, alpha: 0.6 });
        break;
      case "reading":
        this.pulses(T, col, { inward: true, count: 22 * calm, speed: 140, alpha: 0.75, longOnly: true });
        break;
      case "analysing":
        this.orbitals(T, col, calm);
        break;
      case "planning":
        this.network(T, col, input.planSteps);
        break;
      case "executing":
        this.pulses(T, col, { inward: false, count: 26 * calm, speed: 200, alpha: 0.9, longOnly: true });
        break;
      case "approval":
        this.dim();
        break;
      case "verifying":
        this.verify(T, col);
        break;
      case "speaking":
        this.speak(T, col, level);
        break;
      case "interrupted":
        this.dim(0.4);
        break;
      case "error":
        this.flicker(t, col);
        break;
    }
    this.drawCore(T, t, input, col, level);
  }

  private drawAmbient(T: number, reduced: boolean) {
    // Decorative only: slate glints, never cyan, never moving along traces.
    const b = this.board!;
    const g = this.ctx;
    for (let i = 0; i < b.vias.length; i += 5) {
      const v = b.vias[i]!;
      const a = reduced ? 0.12 : 0.06 + 0.12 * (0.5 + 0.5 * Math.sin(T * 0.6 + i * 1.7));
      g.fillStyle = `rgba(148, 163, 184, ${a.toFixed(3)})`;
      g.beginPath();
      g.arc(v.x, v.y, 2.2, 0, TAU);
      g.fill();
    }
  }

  private pulses(T: number, col: RGB, o: { inward: boolean; count: number; speed: number; alpha: number; onlyInner?: boolean; longOnly?: boolean }) {
    const g = this.ctx;
    const list = this.board!.traces.filter((tr) => (o.longOnly ? tr.reach === 1 : true));
    const n = Math.max(1, Math.round(o.count));
    for (let i = 0; i < n; i++) {
      const tr = list[(i * 7) % list.length]!;
      const span = o.onlyInner ? Math.min(tr.len, 160) : tr.len;
      const phase = ((T * o.speed + i * 97) % (span + 60)) - 30;
      const d = o.inward ? span - phase : phase;
      const p = along(tr, d);
      const tail = along(tr, o.inward ? d + 26 : d - 26);
      const grad = g.createLinearGradient(tail.x, tail.y, p.x, p.y);
      grad.addColorStop(0, rgba(col, 0));
      grad.addColorStop(1, rgba(col, o.alpha));
      g.strokeStyle = grad;
      g.lineWidth = 2;
      g.beginPath();
      g.moveTo(tail.x, tail.y);
      g.lineTo(p.x, p.y);
      g.stroke();
      g.fillStyle = rgba(C.ice, o.alpha);
      g.beginPath();
      g.arc(p.x, p.y, 1.8, 0, TAU);
      g.fill();
    }
  }

  private sequence(T: number, col: RGB, calm: number) {
    // Connected nodes illuminate in a controlled order around the core.
    const g = this.ctx;
    const vias = this.board!.vias;
    const step = Math.floor(T * 6 * calm);
    for (let k = 0; k < 6; k++) {
      const i = (step + k * 3) % vias.length;
      const v = vias[i]!;
      const a = 0.85 - k * 0.13;
      g.fillStyle = rgba(col, a);
      g.beginPath();
      g.arc(v.x, v.y, 3.4, 0, TAU);
      g.fill();
      g.strokeStyle = rgba(col, a * 0.5);
      g.beginPath();
      g.arc(v.x, v.y, 7, 0, TAU);
      g.stroke();
    }
  }

  private sweep(T: number, col: RGB, calm: number) {
    const { core } = this.board!;
    const g = this.ctx;
    const ang = (T * 1.1 * calm) % TAU;
    const R = Math.hypot(this.w, this.h) / 2;
    const grad = g.createConicGradient?.(ang - 0.6, core.x, core.y);
    if (grad) {
      grad.addColorStop(0, rgba(col, 0));
      grad.addColorStop(0.09, rgba(col, 0.1));
      grad.addColorStop(0.1, rgba(col, 0));
      grad.addColorStop(1, rgba(col, 0));
      g.fillStyle = grad;
      g.beginPath();
      g.arc(core.x, core.y, R, 0, TAU);
      g.fill();
    }
    g.strokeStyle = rgba(col, 0.55);
    g.lineWidth = 1;
    g.beginPath();
    g.moveTo(core.x, core.y);
    g.lineTo(core.x + Math.cos(ang) * R, core.y + Math.sin(ang) * R);
    g.stroke();
  }

  private orbitals(T: number, col: RGB, calm: number) {
    const { core, coreR } = this.board!;
    const g = this.ctx;
    for (let k = 0; k < 3; k++) {
      const rr = coreR * (1.45 + k * 0.32);
      const a = T * (0.9 - k * 0.2) * calm + k * 2.1;
      g.strokeStyle = rgba(col, 0.5 - k * 0.12);
      g.lineWidth = 1.6;
      g.beginPath();
      g.arc(core.x, core.y, rr, a, a + 1.1);
      g.stroke();
      g.fillStyle = rgba(C.ice, 0.8);
      g.beginPath();
      g.arc(core.x + Math.cos(a + 1.1) * rr, core.y + Math.sin(a + 1.1) * rr, 2.2, 0, TAU);
      g.fill();
    }
  }

  private network(T: number, col: RGB, steps: number) {
    // A network of nodes for the real plan: one node per step (capped), linked in order.
    const { core, coreR } = this.board!;
    const g = this.ctx;
    const n = Math.max(3, Math.min(9, steps || 4));
    const pts: Pt[] = [];
    for (let i = 0; i < n; i++) {
      const a = -Math.PI / 2 + (i / n) * TAU;
      const rr = coreR * (2.2 + (i % 2) * 0.45);
      pts.push({ x: core.x + Math.cos(a) * rr, y: core.y + Math.sin(a) * rr });
    }
    const lit = Math.floor(T * 1.4) % (n + 2);
    g.lineWidth = 1.3;
    for (let i = 0; i < n; i++) {
      const p = pts[i]!;
      const q = pts[(i + 1) % n]!;
      g.strokeStyle = rgba(col, i < lit ? 0.6 : 0.18);
      if (i < n - 1) {
        g.beginPath();
        g.moveTo(p.x, p.y);
        g.lineTo(q.x, q.y);
        g.stroke();
      }
      g.strokeStyle = rgba(col, 0.15);
      g.beginPath();
      g.moveTo(core.x, core.y);
      g.lineTo(p.x, p.y);
      g.stroke();
    }
    pts.forEach((p, i) => {
      g.fillStyle = rgba(col, i < lit ? 0.95 : 0.35);
      g.beginPath();
      g.arc(p.x, p.y, i < lit ? 4.5 : 3.5, 0, TAU);
      g.fill();
    });
  }

  private verify(T: number, col: RGB) {
    const g = this.ctx;
    const list = this.board!.traces;
    const k = Math.floor(T * 10) % list.length;
    for (let i = 0; i < 8; i++) {
      const tr = list[(k + i) % list.length]!;
      g.strokeStyle = rgba(col, 0.55 - i * 0.06);
      g.lineWidth = 1.4;
      g.beginPath();
      g.moveTo(tr.pts[0]!.x, tr.pts[0]!.y);
      for (const p of tr.pts.slice(1, 3)) g.lineTo(p.x, p.y);
      g.stroke();
    }
  }

  private speak(T: number, col: RGB, level: number) {
    const { core, coreR } = this.board!;
    const g = this.ctx;
    for (let k = 0; k < 3; k++) {
      const ph = (T * 0.8 + k / 3) % 1;
      const rr = coreR * (1.1 + ph * (1.2 + level * 2.4));
      g.strokeStyle = rgba(col, (1 - ph) * (0.18 + level * 1.4));
      g.lineWidth = 1.5;
      g.beginPath();
      g.arc(core.x, core.y, rr, 0, TAU);
      g.stroke();
    }
    this.pulses(T, col, { inward: false, onlyInner: true, count: 16, speed: 70, alpha: 0.2 + level * 1.5 });
  }

  private dim(alpha = 0.55) {
    const g = this.ctx;
    g.fillStyle = `rgba(4, 7, 13, ${alpha})`;
    g.fillRect(0, 0, this.w, this.h);
  }

  private flicker(t: number, col: RGB) {
    const g = this.ctx;
    const a = t < 0.6 ? 0.12 * (1 - t / 0.6) : 0;
    if (a > 0) {
      g.fillStyle = rgba(col, a);
      g.fillRect(0, 0, this.w, this.h);
    }
    this.dim(0.35);
  }

  private drawCore(T: number, t: number, input: CircuitInput, col: RGB, level: number) {
    const { core, coreR } = this.board!;
    const g = this.ctx;
    const s = input.state;
    // Soft glow.
    const glowA = s === "idle" ? 0.1 : s === "interrupted" ? 0.05 : 0.22 + level * 0.3;
    const glow = g.createRadialGradient(core.x, core.y, coreR * 0.2, core.x, core.y, coreR * 2.4);
    glow.addColorStop(0, rgba(col, glowA));
    glow.addColorStop(1, rgba(col, 0));
    g.fillStyle = glow;
    g.beginPath();
    g.arc(core.x, core.y, coreR * 2.4, 0, TAU);
    g.fill();
    // Core disc.
    g.fillStyle = "rgba(7, 12, 23, 0.92)";
    g.beginPath();
    g.arc(core.x, core.y, coreR, 0, TAU);
    g.fill();
    // State ring: full for active states, gapped for interrupted, slow breath for idle.
    const breath = input.reduced ? 1 : 0.75 + 0.25 * Math.sin(T * (s === "approval" ? 3 : 1.2));
    const entry = input.reduced ? 1 : Math.min(1, t / 0.45);
    g.lineWidth = s === "idle" ? 1.4 : 2.4;
    g.strokeStyle = rgba(col, (s === "idle" ? 0.4 : 0.9) * breath);
    g.beginPath();
    if (s === "interrupted") {
      g.arc(core.x, core.y, coreR, -Math.PI / 2 + 0.5, -Math.PI / 2 + TAU - 0.5);
    } else {
      g.arc(core.x, core.y, coreR, -Math.PI / 2, -Math.PI / 2 + TAU * entry);
    }
    g.stroke();
    // Tick marks.
    g.strokeStyle = rgba(col, 0.35);
    g.lineWidth = 1;
    for (let i = 0; i < 48; i++) {
      const a = (i / 48) * TAU;
      const r1 = coreR + 4;
      const r2 = coreR + (i % 4 === 0 ? 9 : 6);
      g.beginPath();
      g.moveTo(core.x + Math.cos(a) * r1, core.y + Math.sin(a) * r1);
      g.lineTo(core.x + Math.cos(a) * r2, core.y + Math.sin(a) * r2);
      g.stroke();
    }
    // The ATLAS mark: globe with an inclined orbit and its satellite.
    const R = coreR * 0.52;
    g.strokeStyle = rgba(C.ice, 0.85);
    g.lineWidth = 1.4;
    g.beginPath();
    g.arc(core.x, core.y, R, 0, TAU);
    g.stroke();
    g.strokeStyle = rgba(C.cyan, 0.45);
    g.beginPath();
    g.ellipse(core.x, core.y, R * 0.42, R, 0, 0, TAU);
    g.moveTo(core.x - R, core.y);
    g.lineTo(core.x + R, core.y);
    g.stroke();
    g.strokeStyle = rgba(C.cyan, 0.8);
    g.beginPath();
    g.ellipse(core.x, core.y, R * 1.55, R * 0.46, -0.32, 0, TAU);
    g.stroke();
    const sa = input.reduced || s === "idle" || s === "interrupted" ? 0.6 : T * 0.9;
    g.fillStyle = rgba(C.ice, 1);
    const sx = core.x + Math.cos(sa) * R * 1.55 * Math.cos(-0.32) - Math.sin(sa) * R * 0.46 * Math.sin(-0.32);
    const sy = core.y + Math.cos(sa) * R * 1.55 * Math.sin(-0.32) + Math.sin(sa) * R * 0.46 * Math.cos(-0.32);
    g.beginPath();
    g.arc(sx, sy, 2.6, 0, TAU);
    g.fill();
  }
}
