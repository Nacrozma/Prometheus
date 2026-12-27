/**
 * The floating ATLAS orb (its own small, transparent, always-on-top window).
 *
 * A view only: it shows the state the main window relays (derived there from real voice, turn and
 * approval events, with the real audio level) and can open ATLAS, hide itself and remember where
 * it was dragged. It has no assistant engine, memory, provider or tool of its own.
 */
import "@fontsource-variable/jetbrains-mono";
import { invoke } from "@tauri-apps/api/core";
import { listen } from "@tauri-apps/api/event";
import { getCurrentWindow } from "@tauri-apps/api/window";
import { drawOrb, ORB_COLOUR, ORB_LABEL, type OrbPhase, type OrbView } from "./draw";

const host = document.getElementById("orb")!;
host.innerHTML = `
  <div class="wrap" style="position:fixed;inset:0;display:flex;flex-direction:column;align-items:center;justify-content:flex-start;font-family:'JetBrains Mono Variable',monospace">
    <canvas id="c" style="cursor:grab;touch-action:none"></canvas>
    <div id="label" style="margin-top:2px;font-size:10px;font-weight:600;letter-spacing:.18em;color:#7df3ff;text-shadow:0 0 8px rgba(4,7,13,.9),0 0 2px #04070d">ATLAS</div>
    <div id="tools" style="position:fixed;top:4px;right:4px;display:flex;gap:4px;opacity:0;transition:opacity .15s">
      <button id="open" aria-label="Open ATLAS" title="Open ATLAS" style="all:unset;cursor:pointer;width:20px;height:20px;border-radius:50%;background:rgba(11,19,35,.85);color:#a8b7cf;font-size:12px;text-align:center;line-height:20px">↗</button>
      <button id="hide" aria-label="Hide the orb" title="Hide the orb (turn it back on in Settings → Workshop)" style="all:unset;cursor:pointer;width:20px;height:20px;border-radius:50%;background:rgba(11,19,35,.85);color:#a8b7cf;font-size:12px;text-align:center;line-height:20px">×</button>
    </div>
  </div>`;

const canvas = document.getElementById("c") as HTMLCanvasElement;
const label = document.getElementById("label")!;
const tools = document.getElementById("tools")!;
const view: OrbView = { phase: "idle", level: 0, reduced: window.matchMedia("(prefers-reduced-motion: reduce)").matches, calm: false };
let lastState = performance.now();

function size() {
  const edge = Math.min(window.innerWidth, window.innerHeight - 20);
  const dpr = Math.min(window.devicePixelRatio || 1, 2);
  canvas.style.width = canvas.style.height = `${edge}px`;
  canvas.width = canvas.height = Math.round(edge * dpr);
}
size();
window.addEventListener("resize", size);

void listen<{ phase: OrbPhase; level: number; reduced_motion: boolean; calm: boolean }>("atlas://orb", (e) => {
  view.phase = e.payload.phase;
  view.level = e.payload.level;
  view.reduced = e.payload.reduced_motion;
  view.calm = e.payload.calm;
  lastState = performance.now();
  showLabel();
});

function showLabel() {
  label.textContent = ORB_LABEL[view.phase];
  const [r, g, b] = ORB_COLOUR[view.phase];
  label.style.color = `rgb(${Math.min(255, r + 60)} ${Math.min(255, g + 40)} ${Math.min(255, b + 20)})`;
}

// Frame pacing: cheap when idle, nothing while hidden, one frame under reduced motion.
let last = 0;
function loop(now: number) {
  requestAnimationFrame(loop);
  // No relay for 15 s means the main window is not running its state: say so honestly.
  if (now - lastState > 15_000 && view.phase !== "offline") {
    view.phase = "offline";
    showLabel();
  }
  if (document.hidden) return;
  const fps = view.reduced ? 2 : view.phase === "idle" || view.phase === "offline" ? 12 : 40;
  if (now - last < 1000 / fps) return;
  last = now;
  drawOrb(canvas, now, view);
}
requestAnimationFrame(loop);

// Click opens ATLAS; dragging moves the orb (and remembers where it was left).
let down: { x: number; y: number } | null = null;
canvas.addEventListener("pointerdown", (e) => {
  if (e.button === 0) down = { x: e.screenX, y: e.screenY };
});
canvas.addEventListener("pointermove", (e) => {
  if (!down || Math.hypot(e.screenX - down.x, e.screenY - down.y) < 4) return;
  down = null;
  void getCurrentWindow()
    .startDragging()
    .then(() => invoke("orb_drag_end"))
    .catch(() => undefined);
});
canvas.addEventListener("pointerup", () => {
  if (down) void invoke("orb_open_main");
  down = null;
});
document.getElementById("open")!.addEventListener("click", () => void invoke("orb_open_main"));
document.getElementById("hide")!.addEventListener("click", () => void invoke("orb_hide"));
document.body.addEventListener("pointerenter", () => (tools.style.opacity = "1"));
document.body.addEventListener("pointerleave", () => (tools.style.opacity = "0"));
