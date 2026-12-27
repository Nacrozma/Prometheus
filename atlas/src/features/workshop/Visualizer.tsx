import { useEffect, useRef } from "react";
import { useReducedMotion } from "@/components/Emblem";
import { audio } from "@/features/voice/audioEngine";
import { type ActivityState, CircuitRenderer, frameBudget } from "./circuit";

/**
 * The neural workspace visualizer. Draws only the state it is given (derived from real events);
 * reads the real audio level while listening or speaking. Throttles itself to what each state
 * needs, stops while the window is hidden, and draws a single still frame under reduced motion.
 */
export function Visualizer({ state, planSteps, intensity }: { state: ActivityState; planSteps: number; intensity: "full" | "calm" }) {
  const ref = useRef<HTMLCanvasElement>(null);
  const reduced = useReducedMotion();
  const renderer = useRef<CircuitRenderer | null>(null);
  const since = useRef(performance.now());
  const input = useRef({ state, planSteps, intensity, reduced });
  if (input.current.state !== state) since.current = performance.now();
  input.current = { state, planSteps, intensity, reduced };

  useEffect(() => {
    const c = ref.current;
    if (!c) return;
    let r: CircuitRenderer;
    try {
      r = new CircuitRenderer(c);
    } catch {
      return; // No 2D canvas (tests): the label alone carries the state.
    }
    renderer.current = r;
    const ro = new ResizeObserver(() => {
      r.resize(c.clientWidth, c.clientHeight);
      draw(performance.now());
    });
    ro.observe(c);
    let raf = 0;
    let last = 0;
    const draw = (now: number) => {
      const i = input.current;
      const level = i.state === "listening" || i.state === "speaking" ? Math.min(1, audio.level() * 4) : 0;
      r.render(now, { state: i.state, level, since: since.current, planSteps: i.planSteps, reduced: i.reduced, intensity: i.intensity });
    };
    const loop = (now: number) => {
      raf = requestAnimationFrame(loop);
      const fps = frameBudget(input.current);
      if (fps === 0 || document.hidden) return;
      if (now - last < 1000 / fps - 2) return;
      last = now;
      draw(now);
    };
    raf = requestAnimationFrame(loop);
    return () => {
      cancelAnimationFrame(raf);
      ro.disconnect();
      renderer.current = null;
    };
  }, []);

  // Under reduced motion, one still frame per change of state.
  useEffect(() => {
    const r = renderer.current;
    const c = ref.current;
    if (!r || !c || !reduced) return;
    r.render(performance.now(), { state, level: 0, since: since.current, planSteps, reduced: true, intensity });
  }, [state, planSteps, intensity, reduced]);

  return <canvas ref={ref} className="absolute inset-0 size-full" aria-hidden data-testid="workshop-visualizer" data-state={state} />;
}
