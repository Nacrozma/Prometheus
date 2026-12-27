/**
 * Experimental webcam hand tracking for the Workshop.
 *
 * - Off by default; this component exists only while the owner has started it, and unmounting it
 *   (Stop, leaving the Workshop, hiding the window) closes the camera.
 * - Frames are processed on this computer by MediaPipe Hand Landmarker (WebAssembly bundled with
 *   ATLAS; the model is a pinned, hash-verified download). Nothing is recorded or sent.
 * - Gestures only move, scale, rotate and put aside cards. They are mapped below to canvas methods
 *   one by one; there is no path from a gesture to an approval, a message, a deletion, a command
 *   or a permission.
 */
import { Hand, Pause, Play, Square, Target } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/primitives";
import { api, AtlasError } from "@/lib/bridge";
import { useAtlasQuery } from "@/lib/query";
import type { WorkshopSettings } from "@/lib/schemas";
import type { ModelHandle } from "../ModelViewer";
import type { CanvasController } from "../SpatialCanvas";
import { CameraError, startCamera, stopCamera } from "./camera";
import { DEFAULT_PINCH, type GestureEvent, GestureEngine, pinchRatio, type Pt } from "./gestures";
import wasmLoaderPath from "@mediapipe/tasks-vision/vision_wasm_internal.js?url";
import wasmBinaryPath from "@mediapipe/tasks-vision/vision_wasm_internal.wasm?url";

type Phase = "consent" | "starting" | "running" | "paused" | "error";
type Landmarker = { detectForVideo: (v: HTMLVideoElement, t: number) => { landmarks: Pt[][] }; close: () => void };

/** Consent is asked once per app session (and again after ATLAS restarts). */
let consented = false;

async function createLandmarker(): Promise<Landmarker> {
  const bytes = new Uint8Array(await api.handModelBytes());
  const { HandLandmarker } = await import("@mediapipe/tasks-vision");
  const opts = (delegate: "GPU" | "CPU") => ({ baseOptions: { modelAssetBuffer: bytes, delegate }, runningMode: "VIDEO" as const, numHands: 1 });
  try {
    return (await HandLandmarker.createFromOptions({ wasmLoaderPath, wasmBinaryPath }, opts("GPU"))) as unknown as Landmarker;
  } catch {
    return (await HandLandmarker.createFromOptions({ wasmLoaderPath, wasmBinaryPath }, opts("CPU"))) as unknown as Landmarker;
  }
}

/** Map one gesture to a canvas action. Exported for tests: this is the whole of what gestures can do. */
export function applyGesture(
  e: GestureEvent,
  ctx: {
    canvas: CanvasController;
    model: ModelHandle | null;
    previewOpen: boolean;
    rect: { left: number; top: number; width: number; height: number };
    state: { drag: string | null; grab: string | null; scale: boolean; hover: string | null };
  },
) {
  const { canvas, rect, state } = ctx;
  const at = (x: number, y: number) => canvas.hit(rect.left + x * rect.width, rect.top + y * rect.height);
  switch (e.type) {
    case "cursor":
      state.hover = ctx.previewOpen ? null : at(e.x, e.y);
      return;
    case "pinch_start": {
      if (ctx.previewOpen) return;
      const k = at(e.x, e.y);
      canvas.select(k);
      state.drag = k;
      return;
    }
    case "double_pinch":
      state.scale = !ctx.previewOpen && canvas.selected() !== null;
      state.drag = canvas.selected();
      return;
    case "pinch_move":
      if (ctx.previewOpen) ctx.model?.rotateBy(e.dx * 6, e.dy * 6);
      else if (state.drag && state.scale) canvas.scale(state.drag, 1 - e.dy * 3);
      else if (state.drag) canvas.moveBy(state.drag, e.dx * rect.width, e.dy * rect.height);
      return;
    case "pinch_end":
      state.drag = null;
      state.scale = false;
      return;
    case "grab_start":
      state.grab = ctx.previewOpen ? null : (at(e.x, e.y) ?? canvas.selected());
      if (state.grab) canvas.select(state.grab);
      return;
    case "grab_move":
      if (ctx.previewOpen) ctx.model?.zoomBy(1 - e.dy * 2);
      else if (state.grab) canvas.moveBy(state.grab, e.dx * rect.width, e.dy * rect.height);
      return;
    case "grab_end":
      state.grab = null;
      return;
    case "flick": {
      // Put aside (undoable). Never deletes the file or record.
      const k = state.hover ?? canvas.selected();
      if (k && !ctx.previewOpen) canvas.aside(k);
      return;
    }
    case "lost":
      state.drag = state.grab = null;
      state.scale = false;
      return;
    case "found":
      return;
  }
}

export function HandTracking({
  settings,
  canvas,
  model,
  previewOpen,
  onHover,
  onStop,
}: {
  settings: WorkshopSettings["hand_tracking"];
  canvas: React.RefObject<CanvasController | null>;
  model: React.RefObject<ModelHandle | null>;
  previewOpen: boolean;
  onHover: (k: string | null) => void;
  onStop: () => void;
}) {
  const [phase, setPhase] = useState<Phase>(consented ? "starting" : "consent");
  const [error, setError] = useState<string | null>(null);
  const [lost, setLost] = useState(false);
  const [cursor, setCursor] = useState<{ x: number; y: number; pinching: boolean } | null>(null);
  const [download, setDownload] = useState<number | null>(null);
  const [calib, setCalib] = useState<null | "open" | "pinch">(null);
  const status = useAtlasQuery("workshop:hand-model", api.handModelStatus, ["settings"]);
  const video = useRef<HTMLVideoElement>(null);
  const overlay = useRef<HTMLCanvasElement>(null);
  const stream = useRef<MediaStream | null>(null);
  const landmarker = useRef<Landmarker | null>(null);
  const engine = useRef(new GestureEngine({ sensitivity: settings.sensitivity, pinchThreshold: settings.pinch_threshold ?? DEFAULT_PINCH, mirror: true }));
  const gesture = useRef({ drag: null as string | null, grab: null as string | null, scale: false, hover: null as string | null });
  const paused = useRef(false);
  const ctxRef = useRef({ previewOpen });
  ctxRef.current = { previewOpen };
  const samples = useRef<number[]>([]);
  const calibRef = useRef(calib);
  calibRef.current = calib;

  useEffect(() => engine.current.configure({ sensitivity: settings.sensitivity, pinchThreshold: settings.pinch_threshold ?? DEFAULT_PINCH }), [settings.sensitivity, settings.pinch_threshold]);
  paused.current = phase === "paused";

  // Start: camera, then the model; tear everything down on unmount.
  useEffect(() => {
    if (phase !== "starting") return;
    let gone = false;
    (async () => {
      try {
        const st = await api.handModelStatus();
        if (!st.installed) throw new Error("Download the hand-tracking model first.");
        const s = await startCamera();
        if (gone) return stopCamera(s);
        stream.current = s;
        if (video.current) {
          video.current.srcObject = s;
          await video.current.play();
        }
        landmarker.current = await createLandmarker();
        if (!gone) setPhase("running");
      } catch (e) {
        stopCamera(stream.current);
        stream.current = null;
        if (gone) return;
        setError(e instanceof CameraError || e instanceof AtlasError || e instanceof Error ? e.message : String(e));
        setPhase("error");
      }
    })();
    return () => {
      gone = true;
    };
  }, [phase]);

  useEffect(
    () => () => {
      stopCamera(stream.current);
      stream.current = null;
      landmarker.current?.close();
      landmarker.current = null;
      onHover(null);
    },
    [onHover],
  );

  // Hidden window: stop the camera entirely.
  useEffect(() => {
    const onVis = () => document.hidden && onStop();
    document.addEventListener("visibilitychange", onVis);
    return () => document.removeEventListener("visibilitychange", onVis);
  }, [onStop]);

  // The tracking loop (~30 fps, only while running and not paused).
  useEffect(() => {
    if (phase !== "running") return;
    let raf = 0;
    let lastVideoTime = -1;
    let lastRun = 0;
    const loop = (now: number) => {
      raf = requestAnimationFrame(loop);
      const v = video.current;
      const lm = landmarker.current;
      if (!v || !lm || paused.current || v.readyState < 2 || now - lastRun < 30 || v.currentTime === lastVideoTime) return;
      lastRun = now;
      lastVideoTime = v.currentTime;
      const hand = lm.detectForVideo(v, now).landmarks[0] ?? null;
      drawLandmarks(overlay.current, hand);
      if (calibRef.current && hand) samples.current.push(pinchRatio(hand));
      const el = document.querySelector<HTMLElement>("[data-testid=workshop-canvas]");
      const rect = el?.getBoundingClientRect() ?? { left: 0, top: 0, width: window.innerWidth, height: window.innerHeight };
      for (const e of engine.current.update(hand, now)) {
        if (e.type === "lost") setLost(true);
        if (e.type === "found") setLost(false);
        if (e.type === "cursor") setCursor({ x: e.x, y: e.y, pinching: e.pinching });
        if (canvas.current) applyGesture(e, { canvas: canvas.current, model: model.current, previewOpen: ctxRef.current.previewOpen, rect, state: gesture.current });
      }
      onHover(gesture.current.hover);
    };
    raf = requestAnimationFrame(loop);
    return () => cancelAnimationFrame(raf);
  }, [phase, canvas, model, onHover]);

  const installModel = async () => {
    setDownload(0);
    try {
      await api.handModelInstall((p) => p.phase === "downloading" && setDownload(p.total ? Math.round((p.received / p.total) * 100) : 0));
      status.reload();
    } catch (e) {
      toast.error(e instanceof AtlasError ? e.message : String(e));
    } finally {
      setDownload(null);
    }
  };

  const calibrate = async () => {
    const take = async (step: "open" | "pinch") => {
      samples.current = [];
      setCalib(step);
      await new Promise((r) => setTimeout(r, 2200));
      const s = [...samples.current].sort((a, b) => a - b);
      return s.length >= 5 ? s[Math.floor(s.length / 2)]! : null;
    };
    const open = await take("open");
    const pinch = await take("pinch");
    setCalib(null);
    if (open == null || pinch == null || pinch >= open) return void toast.error("Calibration needs your hand in view: hold it open, then pinch. Try again.");
    const threshold = Math.min(0.8, Math.max(0.05, pinch + (open - pinch) * 0.4));
    try {
      const s = await api.settings();
      await api.updateSettings({ ...s, workshop: { ...s.workshop, hand_tracking: { ...s.workshop.hand_tracking, pinch_threshold: Math.round(threshold * 1000) / 1000 } } });
      toast.success("Pinch calibrated");
    } catch (e) {
      toast.error(e instanceof AtlasError ? e.message : String(e));
    }
  };

  const camOn = phase === "running" || phase === "paused" || (phase === "starting" && consented);

  return (
    <>
      {cursor && phase === "running" && !lost && (
        <div
          aria-hidden
          className="pointer-events-none absolute z-20 size-5 -translate-x-1/2 -translate-y-1/2 rounded-full border-2 border-accent-strong"
          style={{ left: `${cursor.x * 100}%`, top: `${cursor.y * 100}%`, background: cursor.pinching ? "rgb(125 243 255 / 0.45)" : "transparent", boxShadow: "0 0 12px rgb(60 207 230 / 0.6)" }}
          data-testid="hand-cursor"
        />
      )}
      <div className="absolute right-4 top-4 z-20 w-64 overflow-hidden rounded-lg border border-line-2 bg-bg-2 shadow-3" role="region" aria-label="Hand tracking (experimental)" data-testid="hand-tracking">
        {phase === "consent" ? (
          <div className="space-y-2.5 p-3 text-xs text-text-2">
            <p className="flex items-center gap-2 text-sm font-semibold text-text-1">
              <Hand className="size-4 text-accent" aria-hidden /> Hand tracking <span className="font-mono text-[0.6rem] text-warn">EXPERIMENTAL</span>
            </p>
            <p>The camera turns on only while this is running. Frames are processed on this computer by Google MediaPipe Hand Landmarker; nothing is recorded or sent.</p>
            <p>Gestures move, scale and put aside cards. They can never approve, send, delete, run or allow anything.</p>
            {status.data && !status.data.installed && (
              <p className="rounded-md border border-line-2 bg-bg-1 p-2">
                Needs the model ({(status.data.bytes / 1_000_000).toFixed(1)} MB, {status.data.license}) from {status.data.source}, checked against its published SHA-256.
              </p>
            )}
            <div className="flex flex-wrap gap-2">
              {status.data && !status.data.installed ? (
                <Button size="sm" variant="primary" loading={download !== null} onClick={() => void installModel()}>
                  {download !== null ? `Downloading ${download}%` : "Download model"}
                </Button>
              ) : (
                <Button
                  size="sm"
                  variant="primary"
                  disabled={!status.data?.installed}
                  onClick={() => {
                    consented = true;
                    setPhase("starting");
                  }}
                >
                  Start camera
                </Button>
              )}
              <Button size="sm" onClick={onStop}>
                Cancel
              </Button>
            </div>
          </div>
        ) : (
          <>
            <div className="relative aspect-[4/3] bg-bg-0">
              <video ref={video} className="size-full -scale-x-100 object-cover opacity-80" muted playsInline aria-hidden />
              <canvas ref={overlay} width={256} height={192} className="absolute inset-0 size-full -scale-x-100" aria-hidden />
              {phase === "starting" && <p className="absolute inset-0 grid place-items-center text-xs text-text-2">Starting the camera…</p>}
              {lost && phase === "running" && <p className="absolute inset-x-0 bottom-2 text-center text-xs text-warn">Hand lost: raise your hand into view</p>}
              {calib && <p className="absolute inset-x-0 top-2 text-center text-xs font-semibold text-accent-strong">{calib === "open" ? "Hold your hand open…" : "Now pinch thumb and index…"}</p>}
            </div>
            <div className="flex items-center justify-between gap-1.5 px-2.5 py-2">
              {camOn ? (
                <span className="flex items-center gap-1.5 font-mono text-[0.62rem] font-semibold tracking-[0.08em] text-[#fca5a5]" data-testid="camera-on">
                  <i className="size-1.5 rounded-full bg-err shadow-[0_0_6px_var(--err)]" /> CAMERA ON
                </span>
              ) : (
                <span className="font-mono text-[0.62rem] text-text-3">CAMERA OFF</span>
              )}
              <div className="flex gap-1">
                {phase === "running" && (
                  <Button size="sm" variant="ghost" aria-label="Calibrate pinch" title="Calibrate pinch" onClick={() => void calibrate()} disabled={!!calib}>
                    <Target className="size-3.5" aria-hidden />
                  </Button>
                )}
                {(phase === "running" || phase === "paused") && (
                  <Button size="sm" variant="ghost" aria-label={phase === "paused" ? "Resume" : "Pause"} onClick={() => setPhase(phase === "paused" ? "running" : "paused")}>
                    {phase === "paused" ? <Play className="size-3.5" aria-hidden /> : <Pause className="size-3.5" aria-hidden />}
                  </Button>
                )}
                <Button size="sm" variant="danger" icon={<Square className="size-3" aria-hidden />} onClick={onStop}>
                  Stop
                </Button>
              </div>
            </div>
            {phase === "error" && <p className="border-t border-line-1 px-2.5 py-2 text-xs text-err">{error}</p>}
            {settings.show_hints && phase !== "error" && (
              <ul className="space-y-0.5 border-t border-line-1 px-2.5 py-2 text-[0.68rem] text-text-3">
                <li>Pinch: select · pinch and move: drag</li>
                <li>Double pinch, then move up/down: scale</li>
                <li>Claw, then fist: grab and pull</li>
                <li>Flick sideways: put aside (Undo in the notice)</li>
                <li>In a 3D preview, pinch and move: rotate</li>
              </ul>
            )}
          </>
        )}
      </div>
    </>
  );
}

const BONES = [
  [0, 1, 2, 3, 4],
  [0, 5, 6, 7, 8],
  [5, 9, 10, 11, 12],
  [9, 13, 14, 15, 16],
  [13, 17, 18, 19, 20],
  [0, 17],
];

function drawLandmarks(c: HTMLCanvasElement | null, hand: Pt[] | null) {
  const g = c?.getContext("2d");
  if (!c || !g) return;
  g.clearRect(0, 0, c.width, c.height);
  if (!hand) return;
  g.strokeStyle = "rgba(125, 243, 255, 0.85)";
  g.lineWidth = 2;
  for (const chain of BONES) {
    g.beginPath();
    chain.forEach((i, n) => {
      const p = hand[i]!;
      if (n === 0) g.moveTo(p.x * c.width, p.y * c.height);
      else g.lineTo(p.x * c.width, p.y * c.height);
    });
    g.stroke();
  }
}
