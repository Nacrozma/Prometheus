/**
 * The Neural Genesis picture: one neuron fires, synapses branch across the window, every branch tip
 * is pulled back into the centre and becomes a point of Atlas's neural core, the core comes online
 * (rings, shockwave, hex wave) and ATLAS decodes into place. Canvas 2D, no dependencies.
 *
 * The renderer is stateless about time: `draw(ct, rt)` takes the story position (`ct`, seconds of
 * concept time from `sequence.ts`) and a free-running clock for ambient motion (`rt`: rotation,
 * twinkle). The words ("Created with love.", the welcome) are page text, not drawn here, so screen
 * readers and tests see them; this canvas is decorative.
 *
 * Everything is laid out in a virtual space whose short side matches the 1320×829 design, so the
 * picture keeps its proportions in any window shape and the synapses still reach every edge.
 */

const DESIGN_W = 1320;
const DESIGN_H = 829;
/** Radius of the neural core in design pixels. */
export const CORE_R = 112;
/** Vertical position of the core, as a fraction of the window height. */
export const CORE_Y = 0.42;

const CYAN = "33,212,253";
const BLUE = "0,117,255";
const INDIGO = "127,140,255";
const DISPLAY_FONT = '"Sora Variable", "Inter Variable", system-ui, sans-serif';
const BODY_FONT = '"Inter Variable", system-ui, "Segoe UI", sans-serif';
const GLYPHS = "ABCDEFGHJKLMNPQRSTUVWXYZ0123456789#%&@<>/";

const clamp = (x: number, a = 0, b = 1) => Math.max(a, Math.min(b, x));
/** 0 before a, 1 after b, linear in between. */
const seg = (t: number, a: number, b: number) => clamp((t - a) / (b - a));
const lerp = (a: number, b: number, x: number) => a + (b - a) * x;
const easeInOut = (x: number) => (x < 0.5 ? 4 * x * x * x : 1 - (-2 * x + 2) ** 3 / 2);
const easeOut = (x: number) => 1 - (1 - x) ** 3;
/** Small deterministic generator, so the picture is the same at every start. */
function rng(seed: number) {
  let s = seed;
  return () => (s = (s * 16807) % 2147483647) / 2147483647;
}

type Vec3 = [number, number, number];
/** [x0, y0, x1, y1, distance at start, distance at end, depth] */
type Synapse = [number, number, number, number, number, number, number];

/** The 150-point fibonacci sphere of the neural core, and the links between neighbours. */
const FIB: Vec3[] = (() => {
  const n = 150;
  const out: Vec3[] = [];
  for (let i = 0; i < n; i++) {
    const y = 1 - (i / (n - 1)) * 2;
    const r = Math.sqrt(1 - y * y);
    const th = i * 2.39996;
    out.push([Math.cos(th) * r, y, Math.sin(th) * r]);
  }
  return out;
})();
const PAIRS: [number, number][] = [];
FIB.forEach((a, i) =>
  FIB.forEach((b, j) => {
    if (j > i && Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2]) < 0.4) PAIRS.push([i, j]);
  }),
);

function rotate([x, y, z]: Vec3, a: number, tilt = 0.35): Vec3 {
  const x2 = x * Math.cos(a) - z * Math.sin(a);
  const z2 = x * Math.sin(a) + z * Math.cos(a);
  return [x2, y * Math.cos(tilt) - z2 * Math.sin(tilt), y * Math.sin(tilt) + z2 * Math.cos(tilt)];
}

export class NeuralGenesisRenderer {
  private g: CanvasRenderingContext2D;
  private w = 1;
  private h = 1;
  private scale = 1;
  private dpr = 1;
  private vw = DESIGN_W;
  private vh = DESIGN_H;
  private cx = DESIGN_W / 2;
  private cy = DESIGN_H * CORE_Y;
  private stars: [number, number, number, number][] = [];
  private tree: Synapse[] = [];
  private tips: [number, number][] = [];
  private treeDepth = 1;

  constructor(g: CanvasRenderingContext2D) {
    this.g = g;
  }

  /** Size the canvas (CSS pixels) and rebuild the layout for the new window shape. */
  resize(w: number, h: number, dpr: number) {
    this.w = Math.max(1, w);
    this.h = Math.max(1, h);
    this.dpr = dpr;
    this.scale = layoutScale(this.w, this.h);
    this.vw = this.w / this.scale;
    this.vh = this.h / this.scale;
    this.cx = this.vw / 2;
    this.cy = this.vh * CORE_Y;
    const canvas = this.g.canvas;
    canvas.width = Math.max(1, Math.round(this.w * dpr));
    canvas.height = Math.max(1, Math.round(this.h * dpr));
    this.build();
  }

  private build() {
    const r = rng(3);
    const count = Math.round(380 * ((this.vw * this.vh) / (DESIGN_W * DESIGN_H)));
    this.stars = Array.from({ length: count }, () => [r() * this.vw, r() * this.vh, 0.3 + r() * 0.7, r() * 6.28]);

    // Synapses: 14 arms from the centre, branching until they leave the window or run out of budget.
    const rt = rng(7);
    const segs: Synapse[] = [];
    let budget = 0;
    const { vw, vh, cx, cy } = this;
    const grow = (x: number, y: number, ang: number, d0: number, depth: number) => {
      if (depth > 17 || budget <= 0) return;
      budget--;
      const len = 22 + rt() * 24;
      const a2 = ang + (rt() - 0.5) * 0.6;
      const x2 = x + Math.cos(a2) * len;
      const y2 = y + Math.sin(a2) * len * 0.8;
      if (x2 < -30 || x2 > vw + 30 || y2 < -30 || y2 > vh + 30) return;
      segs.push([x, y, x2, y2, d0, d0 + len, depth]);
      grow(x2, y2, a2, d0 + len, depth + 1);
      if (rt() < 0.34 - depth * 0.016) grow(x2, y2, a2 + (rt() < 0.5 ? -1 : 1) * (0.45 + rt() * 0.5), d0 + len, depth + 1);
    };
    for (let i = 0; i < 14; i++) {
      budget = 190;
      grow(cx, cy, (i / 14) * Math.PI * 2 + rt() * 0.15, 0, 0);
    }
    this.tree = segs;
    this.treeDepth = Math.max(1, ...segs.map((s) => s[5]));
    // The 150 farthest branch tips become the points of the core.
    const sorted = [...segs].sort((a, b) => b[5] - a[5]);
    const step = sorted.length / FIB.length;
    this.tips = FIB.map((_, i) => {
      const s = sorted[Math.floor(i * step)];
      return s ? [s[2], s[3]] : [cx, cy];
    });
  }

  /**
   * Draw one frame. `ct`: concept time in seconds (0 to 16.4). `rt`: seconds on a free-running clock
   * for ambient motion; keep it constant for a still frame.
   */
  draw(ct: number, rt: number) {
    const { g } = this;
    const k = this.scale * this.dpr;
    g.setTransform(1, 0, 0, 1, 0, 0);
    g.globalAlpha = 1;
    g.globalCompositeOperation = "source-over";
    g.shadowBlur = 0;
    g.setLineDash([]);
    g.setTransform(k, 0, 0, k, 0, 0);

    const handoff = seg(ct, 15.1, 16.4);
    const wordsVisible = 1 - seg(ct, 15.1, 15.55);
    this.background();
    this.drawStars(rt, 0.6 * seg(ct, 0, 1) * (1 - handoff));
    this.pulse(ct);
    this.synapses(ct);

    if (ct > 3.0) {
      const rot = rt * 0.4;
      const R = CORE_R * (1 - 0.45 * easeInOut(handoff));
      const screen = this.coreScreen(rot, R);
      const pts = screen.map((s, i): Vec3 => {
        const kk = easeInOut(seg(ct, 3.4 + (i % 25) * 0.02, 4.9 + (i % 25) * 0.02));
        const [tx, ty] = this.tips[i] ?? [this.cx, this.cy];
        return [lerp(tx, s[0], kk), lerp(ty, s[1], kk), s[2]];
      });
      const ring = seg(ct, 5.2, 5.5);
      const alpha = seg(ct, 3.0, 3.4) * (1 - easeInOut(handoff));
      this.core(pts, R, alpha, seg(ct, 4.6, 5.3), ring, 1 + 0.5 * (1 - easeOut(ring)), rt);
    }
    this.shock(ct, 5.25);
    this.hexRipple(ct, 5.25, 1.6);
    this.decode(ct, rt, 5.8, this.cy + CORE_R + 92, wordsVisible);
  }

  private background() {
    const { g, vw, vh, cx, cy } = this;
    g.fillStyle = "#03050f";
    g.fillRect(0, 0, vw, vh);
    const n = g.createRadialGradient(cx, cy, 0, cx, cy, Math.max(vw, vh) * 0.6);
    n.addColorStop(0, "rgba(0,60,160,.18)");
    n.addColorStop(1, "rgba(0,0,0,0)");
    g.fillStyle = n;
    g.fillRect(0, 0, vw, vh);
  }

  private drawStars(t: number, a: number) {
    if (a <= 0) return;
    const { g } = this;
    for (const [x, y, z, p] of this.stars) {
      g.fillStyle = `rgba(200,225,255,${a * (0.2 + 0.6 * z * (0.6 + 0.4 * Math.sin(t * 1.5 + p)))})`;
      g.fillRect(x, y, z * 1.4, z * 1.4);
    }
  }

  /** A single point that beats twice, then keeps a faint heartbeat while the synapses grow. */
  private pulse(t: number) {
    if (t >= 3.6) return;
    const { g, cx, cy } = this;
    const beat = Math.exp(-((((t % 0.7) - 0.1) / 0.06) ** 2)) * (t < 1.5 ? 1 : 0.4);
    const fade = 1 - seg(t, 3.0, 3.6);
    const gl = g.createRadialGradient(cx, cy, 0, cx, cy, 60 + 60 * beat);
    gl.addColorStop(0, `rgba(235,248,255,${0.9 * fade})`);
    gl.addColorStop(0.15, `rgba(${CYAN},${(0.5 + 0.4 * beat) * fade})`);
    gl.addColorStop(1, "rgba(0,0,0,0)");
    g.fillStyle = gl;
    g.fillRect(cx - 130, cy - 130, 260, 260);
  }

  private synapses(t: number) {
    const fade = 1 - seg(t, 3.4, 4.3);
    if (t <= 0.9 || fade <= 0) return;
    const { g, tree } = this;
    const D = this.treeDepth * easeOut(seg(t, 0.9, 3.2));
    g.save();
    g.globalCompositeOperation = "lighter";
    // Four batched paths by depth: bright cyan near the centre, deep blue at the edges.
    for (let b = 0; b < 4; b++) {
      g.strokeStyle = `rgba(${b < 2 ? CYAN : BLUE},${(0.55 - b * 0.11) * fade})`;
      g.lineWidth = 1.6 - b * 0.3;
      g.beginPath();
      for (const s of tree) {
        if (Math.min(3, s[6] >> 2) !== b || s[4] > D) continue;
        const p = Math.min(1, (D - s[4]) / (s[5] - s[4]));
        g.moveTo(s[0], s[1]);
        g.lineTo(lerp(s[0], s[2], p), lerp(s[1], s[3], p));
      }
      g.stroke();
    }
    // Two signals race outward along the branches.
    for (const start of [1.25, 2.1]) {
      const Dw = (t - start) * 560;
      if (Dw < 0 || Dw > this.treeDepth) continue;
      g.strokeStyle = `rgba(235,250,255,${0.75 * fade})`;
      g.lineWidth = 1.6;
      g.beginPath();
      for (const s of tree) {
        if (s[4] > Dw || s[5] < Dw - 30 || s[4] > D) continue;
        const L = s[5] - s[4];
        const p0 = clamp((Dw - 30 - s[4]) / L);
        const p1 = clamp((Dw - s[4]) / L);
        g.moveTo(lerp(s[0], s[2], p0), lerp(s[1], s[3], p0));
        g.lineTo(lerp(s[0], s[2], p1), lerp(s[1], s[3], p1));
      }
      g.stroke();
    }
    // The growing tips glow.
    g.fillStyle = `rgba(200,240,255,${0.8 * fade})`;
    for (const s of tree) if (s[5] < D && s[5] > D - 60) g.fillRect(s[2] - 1.2, s[3] - 1.2, 2.4, 2.4);
    g.restore();
  }

  private coreScreen(rot: number, R: number): Vec3[] {
    return FIB.map((p) => {
      const [X, Y, Z] = rotate(p, rot);
      return [this.cx + X * R, this.cy + Y * R, Z];
    });
  }

  private core(pts: Vec3[], R: number, al: number, linkA: number, ringA: number, ringScale: number, t: number) {
    if (al <= 0) return;
    const { g, cx: x, cy: y } = this;
    g.save();
    const gl = g.createRadialGradient(x, y, 0, x, y, R * 1.6);
    gl.addColorStop(0, `rgba(${CYAN},${0.3 * al})`);
    gl.addColorStop(0.55, `rgba(${BLUE},${0.12 * al})`);
    gl.addColorStop(1, "rgba(0,0,0,0)");
    g.fillStyle = gl;
    g.fillRect(x - R * 1.6, y - R * 1.6, R * 3.2, R * 3.2);
    if (linkA > 0) {
      g.lineWidth = Math.max(0.6, R / 110);
      for (const [i, j] of PAIRS) {
        const A = pts[i];
        const B = pts[j];
        if (!A || !B) continue;
        g.strokeStyle = `rgba(${CYAN},${(0.18 + (A[2] + 1) * 0.14) * linkA * al})`;
        g.beginPath();
        g.moveTo(A[0], A[1]);
        g.lineTo(B[0], B[1]);
        g.stroke();
      }
    }
    for (const [px, py, pz] of pts) {
      g.fillStyle = `rgba(${pz > 0 ? "255,255,255" : CYAN},${(0.35 + (pz + 1) * 0.3) * al})`;
      g.beginPath();
      g.arc(px, py, Math.max(0.8, (R / 70) * (1.2 + pz * 0.6)), 0, Math.PI * 2);
      g.fill();
    }
    if (ringA > 0) {
      g.strokeStyle = `rgba(${CYAN},${0.4 * ringA * al})`;
      g.lineWidth = Math.max(1, R / 90);
      for (let k = 0; k < 2; k++) {
        g.beginPath();
        g.ellipse(x, y, R * (1.2 + k * 0.14) * ringScale, R * (0.32 + k * 0.06) * ringScale, t * 0.3 * (k ? -1 : 1) + k, 0, Math.PI * 2);
        g.stroke();
      }
    }
    g.restore();
  }

  /** A chromatic shockwave when the core comes online. */
  private shock(t: number, t0: number) {
    const s = seg(t, t0, t0 + 1.3);
    if (s <= 0 || s >= 1) return;
    const { g, cx, cy } = this;
    const reach = Math.max(this.vw, this.vh) * 0.7;
    g.save();
    g.globalCompositeOperation = "lighter";
    for (const [d, col] of [
      [3, INDIGO],
      [0, "235,248,255"],
      [-3, CYAN],
    ] as const) {
      g.strokeStyle = `rgba(${col},${(1 - s) * 0.55})`;
      g.lineWidth = 1 + 6 * (1 - s) ** 2;
      g.beginPath();
      g.arc(cx, cy, Math.max(1, easeOut(s) * reach + d), 0, Math.PI * 2);
      g.stroke();
    }
    g.restore();
  }

  /** A hex grid that lights up as a wave passes through it. */
  private hexRipple(t: number, t0: number, dur: number) {
    const s = seg(t, t0, t0 + dur);
    if (s <= 0 || s >= 1) return;
    const { g, cx, cy, vw, vh } = this;
    const Rw = easeOut(s) * Math.max(vw, vh) * 0.8;
    const hs = 22;
    const dx = hs * 1.732;
    const dy = hs * 1.5;
    g.save();
    g.lineWidth = 1;
    for (let row = 0, y = 0; y < vh + hs; row++, y += dy) {
      for (let x = ((row % 2) * dx) / 2; x < vw + dx; x += dx) {
        const b = 1 - Math.abs(Math.hypot(x - cx, y - cy) - Rw) / 70;
        if (b <= 0) continue;
        g.strokeStyle = `rgba(${CYAN},${b * 0.35 * (1 - s)})`;
        g.beginPath();
        for (let k = 0; k < 6; k++) {
          const a = k * 1.047 + 0.5236;
          if (k) g.lineTo(x + Math.cos(a) * hs * 0.92, y + Math.sin(a) * hs * 0.92);
          else g.moveTo(x + Math.cos(a) * hs * 0.92, y + Math.sin(a) * hs * 0.92);
        }
        g.closePath();
        g.stroke();
      }
    }
    g.restore();
  }

  /** Atlas's emblem (the same chevron as the app icon) drawing itself in. */
  private emblem(x: number, y: number, s: number, p: number, a: number) {
    if (a <= 0 || p <= 0) return;
    const { g } = this;
    const chevron: [number, number][] = [
      [20, 3],
      [36, 35],
      [20, 27],
      [4, 35],
      [20, 3],
    ];
    const pts = chevron.map(([u, v]): [number, number] => [x + (u - 20) * s, y + (v - 20) * s]);
    let L = 0;
    pts.forEach(([u, v], i) => {
      const prev = pts[i - 1];
      if (prev) L += Math.hypot(u - prev[0], v - prev[1]);
    });
    g.save();
    const gr = g.createLinearGradient(x - 16 * s, y + 16 * s, x + 16 * s, y - 16 * s);
    gr.addColorStop(0, `rgba(${BLUE},${a})`);
    gr.addColorStop(1, `rgba(${CYAN},${a})`);
    g.strokeStyle = gr;
    g.lineWidth = 3 * s * 0.5 + 1.5;
    g.lineJoin = "round";
    g.shadowColor = `rgba(${CYAN},${0.7 * a})`;
    g.shadowBlur = 14 * this.scale * this.dpr;
    g.setLineDash([L * p, L]);
    g.beginPath();
    pts.forEach(([u, v], i) => (i ? g.lineTo(u, v) : g.moveTo(u, v)));
    g.stroke();
    g.restore();
  }

  /** The emblem draws in and ATLAS decodes letter by letter, then the tagline. */
  private decode(t: number, rt: number, t0: number, y: number, a: number) {
    if (a <= 0 || t < t0) return;
    const { g } = this;
    const x0 = this.cx;
    g.save();
    g.font = `700 56px ${DISPLAY_FONT}`;
    g.textBaseline = "middle";
    g.textAlign = "center";
    const letters = "ATLAS".split("");
    const spacing = 22;
    const widths = letters.map((c) => g.measureText(c).width);
    const total = widths.reduce((s, v) => s + v, 0) + spacing * (letters.length - 1) + 64;
    let x = x0 - total / 2;
    this.emblem(x + 20, y - 2, 1.15, seg(t, t0, t0 + 0.7), a);
    x += 64;
    const glow = this.scale * this.dpr; // shadow blur is in device pixels, not affected by the transform
    letters.forEach((c, i) => {
      const lock = t0 + 0.3 + i * 0.12;
      const w = widths[i] ?? 0;
      if (t <= t0 + i * 0.05) {
        x += w + spacing;
        return;
      }
      const locked = t >= lock;
      const ch = locked ? c : (GLYPHS[Math.floor(rt * 28 + i * 7) % GLYPHS.length] ?? c);
      g.fillStyle = locked ? `rgba(255,255,255,${a})` : `rgba(${CYAN},${0.8 * a})`;
      g.shadowColor = `rgba(${CYAN},${(locked ? 0.45 : 0.9) * a})`;
      g.shadowBlur = (locked ? 18 : 10) * glow;
      g.fillText(ch, x + w / 2, y);
      x += w + spacing;
    });
    g.restore();
    g.save();
    g.font = `400 15px ${BODY_FONT}`;
    g.textAlign = "center";
    g.fillStyle = `rgba(160,174,192,${seg(t, t0 + 1.0, t0 + 1.5) * a})`;
    g.fillText("Your intelligent co-pilot", x0, y + 46);
    g.restore();
  }
}

/** CSS pixels per design pixel for a window: the design's 1320×829 fitted inside it. */
export function layoutScale(w: number, h: number): number {
  return Math.min(w / DESIGN_W, h / DESIGN_H);
}
