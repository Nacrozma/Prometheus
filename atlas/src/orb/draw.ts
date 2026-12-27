/** Drawing for the floating orb: a volumetric sphere of blue/cyan particles. Framework-free. */

export type OrbPhase = "idle" | "listening" | "thinking" | "speaking" | "approval" | "offline";
export interface OrbView {
  phase: OrbPhase;
  level: number;
  reduced: boolean;
  calm: boolean;
}

export const ORB_LABEL: Record<OrbPhase, string> = {
  idle: "ATLAS",
  listening: "LISTENING",
  thinking: "THINKING",
  speaking: "SPEAKING",
  approval: "WAITING FOR APPROVAL",
  offline: "OFFLINE",
};

const N = 260;
const POINTS: [number, number, number][] = [];
for (let i = 0; i < N; i++) {
  // Fibonacci sphere: even coverage.
  const y = 1 - (i / (N - 1)) * 2;
  const r = Math.sqrt(1 - y * y);
  const t = i * 2.399963229728653;
  POINTS.push([Math.cos(t) * r, y, Math.sin(t) * r]);
}

export const ORB_COLOUR: Record<OrbPhase, [number, number, number]> = {
  idle: [60, 207, 230],
  listening: [125, 243, 255],
  thinking: [96, 165, 250],
  speaking: [125, 243, 255],
  approval: [251, 191, 36],
  offline: [100, 116, 139],
};

export function drawOrb(c: HTMLCanvasElement, now: number, v: OrbView) {
  const g = c.getContext("2d");
  if (!g) return;
  const w = c.width;
  const cx = w / 2;
  const cy = w / 2;
  const R = w * 0.3;
  const t = v.reduced ? 0 : now / 1000;
  const speed = v.phase === "thinking" ? 0.9 : v.phase === "idle" || v.phase === "offline" ? 0.15 : 0.45;
  const rot = t * speed * (v.calm ? 0.6 : 1);
  const level = v.phase === "listening" || v.phase === "speaking" ? Math.min(1, v.level * 4) : 0;
  const [r, gr, b] = ORB_COLOUR[v.phase];
  g.clearRect(0, 0, w, w);
  // Core glow.
  const glow = g.createRadialGradient(cx, cy, R * 0.1, cx, cy, R * 1.6);
  glow.addColorStop(0, `rgba(${r},${gr},${b},${v.phase === "offline" ? 0.12 : 0.28 + level * 0.3})`);
  glow.addColorStop(1, `rgba(${r},${gr},${b},0)`);
  g.fillStyle = glow;
  g.beginPath();
  g.arc(cx, cy, R * 1.6, 0, Math.PI * 2);
  g.fill();
  const cos = Math.cos(rot);
  const sin = Math.sin(rot);
  const tilt = 0.35;
  for (let i = 0; i < N; i++) {
    const [x0, y0, z0] = POINTS[i]!;
    // Rotate about Y, tilt about X.
    const x = x0 * cos + z0 * sin;
    const z1 = -x0 * sin + z0 * cos;
    const y = y0 * Math.cos(tilt) - z1 * Math.sin(tilt);
    const z = y0 * Math.sin(tilt) + z1 * Math.cos(tilt);
    // Breathing radius; the voice level pushes particles outward (real audio only).
    const wobble = v.reduced ? 0 : Math.sin(t * 2 + i) * 0.015;
    const pulse = 1 + wobble + level * 0.22 * (0.6 + 0.4 * Math.sin(i * 1.7 + t * 9));
    const depth = (z + 1) / 2; // 0 back .. 1 front
    const px = cx + x * R * pulse;
    const py = cy + y * R * pulse;
    const size = (0.6 + depth * 1.6) * (w / 140);
    g.fillStyle = `rgba(${r},${gr},${b},${(0.18 + depth * 0.75).toFixed(3)})`;
    g.beginPath();
    g.arc(px, py, size, 0, Math.PI * 2);
    g.fill();
  }
}
