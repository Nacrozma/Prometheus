/**
 * QA harness: the real HandTracking component (real MediaPipe WebAssembly, the real pinned model and
 * the real gesture engine) on a stand-in canvas, with the Tauri IPC answered locally. Run in
 * Chromium with a fake camera fed a still photo of a hand (tests/visual/workshop-hands-shots.mjs).
 * Proves the camera → model → landmarks → gesture → canvas path; it is not a live-camera test.
 * The model is read from test-results/hands/hand_landmarker.task (downloaded and SHA-256 checked
 * by the shot script). Nothing here ships in the app.
 */
import "@/styles/globals.css";
import { createRoot } from "react-dom/client";
import { useRef, useState } from "react";
import { HandTracking } from "@/features/workshop/hands/HandTracking";
import type { CanvasController } from "@/features/workshop/SpatialCanvas";

declare global {
  interface Window {
    __TAURI_INTERNALS__: unknown;
    __handLog: string[];
  }
}
window.__handLog = [];
let cb = 0;
window.__TAURI_INTERNALS__ = {
  transformCallback: () => ++cb,
  invoke: async (cmd: string) => {
    if (cmd === "workshop_hand_model_status")
      return { installed: true, damaged: false, name: "MediaPipe Hand Landmarker (float16)", bytes: 7819105, license: "Apache-2.0", source: "Google MediaPipe", url: "", sha256: "fbc2a300" };
    if (cmd === "workshop_hand_model_bytes") return (await fetch("/test-results/hands/hand_landmarker.task")).arrayBuffer();
    return null;
  },
};

function Scene() {
  const [sel, setSel] = useState<string | null>(null);
  const [hover, setHover] = useState<string | null>(null);
  const [on, setOn] = useState(true);
  const canvas = useRef<CanvasController>({
    hit: (x, y) => {
      const el = document.elementsFromPoint(x, y).find((e) => e instanceof HTMLElement && e.dataset.card) as HTMLElement | undefined;
      return el?.dataset.card ?? null;
    },
    select: (k) => (window.__handLog.push(`select ${k}`), setSel(k)),
    moveBy: (k, dx, dy) => window.__handLog.push(`move ${k} ${dx.toFixed(1)} ${dy.toFixed(1)}`),
    scale: (k, f) => window.__handLog.push(`scale ${k} ${f}`),
    aside: (k) => window.__handLog.push(`aside ${k}`),
    open: (k) => window.__handLog.push(`open ${k}`),
    selected: () => sel,
  });
  const model = useRef(null);
  return (
    <div className="relative h-full bg-bg-0 text-text-1">
      <div data-testid="workshop-canvas" className="absolute inset-0">
        {["a", "b", "c"].map((k, i) => (
          <div key={k} data-card={`file:${k}.stl`} className={`absolute w-48 rounded-lg border p-3 text-sm ${hover === `file:${k}.stl` ? "border-accent" : "border-line-2"} bg-bg-2`} style={{ left: 120 + i * 230, top: 300 }}>
            {k}.stl
          </div>
        ))}
      </div>
      {on && <HandTracking settings={{ enabled: true, sensitivity: 5, pinch_threshold: null, show_hints: true }} canvas={canvas} model={model} previewOpen={false} onHover={setHover} onStop={() => (window.__handLog.push("stop"), setOn(false))} />}
    </div>
  );
}
createRoot(document.getElementById("root")!).render(<Scene />);
