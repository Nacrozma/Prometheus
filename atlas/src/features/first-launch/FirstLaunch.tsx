import { useCallback, useEffect, useRef, useState, type CSSProperties } from "react";
import { useReducedMotion } from "@/components/Emblem";
import { audio } from "@/features/voice/audioEngine";
import { VoiceRing } from "@/features/voice/VoiceRing";
import { api } from "@/lib/bridge";
import { useVoice } from "@/state/voice";
import { CORE_R, CORE_Y, layoutScale, NeuralGenesisRenderer } from "./neuralGenesis";
import { DEDICATION, everydayConceptTime, fullConceptTime, phaseAt, scene, shownPhases, startTimes, STILL_MS, WELCOME, type Phase } from "./sequence";

/** first: the one-time introduction (recorded); replay: from Settings → About; everyday: the short start-up. */
export type IntroMode = "first" | "replay" | "everyday";

function viewScale(): number {
  return layoutScale(window.innerWidth, window.innerHeight);
}

/** The canvas's 2D context, or null where canvas isn't available (tests, a broken GPU driver). */
function context2d(cv: HTMLCanvasElement): CanvasRenderingContext2D | null {
  try {
    return cv.getContext("2d");
  } catch {
    return null;
  }
}

/**
 * Neural Genesis: Atlas's introduction and everyday start-up. One neuron fires, synapses race to the
 * edges of the window, every tip is pulled back into the neural core, the core comes online and
 * ATLAS decodes into place; then the creator's dedication and Atlas's first words. It sits above
 * the app, which stays inert underneath and is ready the moment it ends. Skip (button or Esc) is
 * always available. With reduced motion it is a still frame where only the words change.
 *
 * Atlas's voice ring surrounds the core while the words show. It reflects real audio only: when a
 * voice is already set up (a replay, usually), Atlas speaks its welcome and the ring moves with that
 * sound; otherwise it rests in its idle glow.
 *
 * `mode="first"` records completion in the core when it ends or is skipped; closing the app part-way
 * leaves it unrecorded, so it plays again next time. `replay` and `everyday` record nothing; everyday
 * is the 2.7 s version without words (Settings → Desktop → Start-up animation).
 */
export function FirstLaunch({ mode, onDone }: { mode: IntroMode; onDone: () => void }) {
  const reducedNow = useReducedMotion();
  // The timeline is fixed when the introduction starts.
  const [reduced] = useState(reducedNow);
  const playback = mode === "everyday" ? "everyday" : reduced ? "reduced" : "full";
  const [phase, setPhase] = useState<Phase>(() => phaseAt(0, reduced, playback));
  const times = startTimes(reduced, playback);
  const [leaveMs, setLeaveMs] = useState(times.done - times.leaving);
  const [scale, setScale] = useState(viewScale);
  const timers = useRef<ReturnType<typeof setTimeout>[]>([]);
  const finished = useRef(false);
  const rootRef = useRef<HTMLDivElement>(null);
  const canvasRef = useRef<HTMLCanvasElement>(null);
  // Where the story is, for the canvas: the phase showing and when it began.
  const clock = useRef({ phase, entered: performance.now(), start: performance.now(), skipped: false });

  const spoke = useRef(false);
  const speaking = useVoice((v) => v.playback === "speaking");
  const words = mode !== "everyday";

  const go = useCallback((p: Phase) => {
    clock.current.phase = p;
    clock.current.entered = performance.now();
    setPhase(p);
  }, []);

  const finish = useCallback(() => {
    if (finished.current) return;
    finished.current = true;
    timers.current.forEach(clearTimeout);
    if (spoke.current) useVoice.getState().stopSpeaking();
    // Never blocks: if recording fails, the app opens anyway and the introduction plays next launch.
    if (mode === "first") void api.completeFirstLaunch().catch((e) => console.warn("[atlas] the introduction could not be recorded", e));
    onDone();
  }, [mode, onDone]);

  useEffect(() => {
    // The everyday start-up is decorative: with reduced motion it simply doesn't play.
    if (mode === "everyday" && reduced) {
      finish();
      return;
    }
    const t = startTimes(reduced, playback);
    const first = phaseAt(0, reduced, playback);
    timers.current = shownPhases(t)
      .filter((p) => t[p] > t[first])
      .map((p) => setTimeout(() => go(p), t[p]));
    return () => timers.current.forEach(clearTimeout);
  }, [reduced, playback, mode, go, finish]);

  useEffect(() => {
    if (phase === "done") finish();
  }, [phase, finish]);

  // Atlas says its welcome aloud when a voice is ready; the ring then shows that real sound.
  useEffect(() => {
    if (!words || phase !== "welcome" || spoke.current) return;
    const v = useVoice.getState();
    if (!v.settings?.enabled || !v.status?.tts_ready) return;
    spoke.current = true;
    audio.context();
    v.speakText(WELCOME);
    // Let the sentence finish before the scene leaves (bounded, so it can never hang).
    const t = startTimes(reduced, playback);
    const hold = t.leaving - t.welcome;
    timers.current.forEach(clearTimeout);
    const started = performance.now();
    const wait = () => {
      const elapsed = performance.now() - started;
      if ((audio.state === "idle" && elapsed >= hold) || elapsed >= hold + 8000) {
        go("leaving");
        timers.current = [setTimeout(() => go("done"), t.done - t.leaving)];
      } else {
        timers.current = [setTimeout(wait, 150)];
      }
    };
    timers.current = [setTimeout(wait, 150)];
  }, [phase, reduced, playback, words, go]);

  const skip = useCallback(() => {
    if (finished.current) return;
    timers.current.forEach(clearTimeout);
    const ms = reduced ? 0 : 450;
    clock.current.skipped = true;
    setLeaveMs(ms);
    go("leaving");
    timers.current = [setTimeout(finish, ms)];
  }, [finish, reduced, go]);

  useEffect(() => {
    // Focus the scene (not the Skip button) so no focus ring appears; Tab reaches Skip, Esc skips.
    rootRef.current?.focus({ preventScroll: true });
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.preventDefault();
        skip();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [skip]);

  // The picture. Concept time comes from the everyday mapping, or from the phase showing and the
  // time spent in it, so a held or skipped phase keeps the canvas in step with the words.
  useEffect(() => {
    const cv = canvasRef.current;
    const g = cv && context2d(cv);
    if (!g) return;
    const r = new NeuralGenesisRenderer(g);
    let frame = 0;
    const size = () => {
      r.resize(window.innerWidth, window.innerHeight, Math.min(2, window.devicePixelRatio || 1));
      setScale(viewScale());
      if (reduced) r.draw(STILL_MS / 1000, 0.6);
    };
    size();
    window.addEventListener("resize", size);
    if (!reduced) {
      const tick = () => {
        const now = performance.now();
        const c = clock.current;
        const ms = mode === "everyday" && !c.skipped ? everydayConceptTime(now - c.start) : fullConceptTime(c.phase, now - c.entered);
        r.draw(ms / 1000, (now - c.start) / 1000);
        frame = requestAnimationFrame(tick);
      };
      frame = requestAnimationFrame(tick);
    }
    return () => {
      cancelAnimationFrame(frame);
      window.removeEventListener("resize", size);
    };
  }, [reduced, mode]);

  const s = scene(phase);
  // A line fades out quickly; the next waits for it, so the two never overlap on screen.
  // Faded words leave the accessibility tree and the page text.
  const line = (on: boolean, ms: number): CSSProperties => {
    const dur = on ? ms : 500;
    const delay = on ? 350 : 0;
    return {
      opacity: on ? 1 : 0,
      visibility: on ? "visible" : "hidden",
      transform: on || reduced ? "none" : "translateY(6px)",
      transition: reduced
        ? "none"
        : `opacity ${dur}ms ease ${delay}ms, transform ${dur}ms cubic-bezier(0.2, 0.8, 0.2, 1) ${delay}ms, visibility 0s linear ${on ? 0 : dur}ms`,
    };
  };
  const ringOn = s.dedication || s.welcome;

  return (
    <div
      data-first-launch={mode}
      data-phase={phase}
      data-reduced={String(reduced)}
      ref={rootRef}
      tabIndex={-1}
      role="region"
      aria-label={words ? "Introduction" : "Atlas is starting"}
      className="fixed inset-0 z-[60] overflow-hidden select-none outline-none"
      style={{
        background: "#03050f",
        opacity: s.leaving ? 0 : 1,
        transition: reduced ? "none" : `opacity ${leaveMs}ms cubic-bezier(0.65, 0, 0.35, 1)`,
      }}
    >
      <canvas ref={canvasRef} aria-hidden data-neural-genesis className="absolute inset-0 h-full w-full" />

      {words && (
        <>
          <div
            aria-hidden
            data-intro-ring={speaking ? "speaking" : "idle"}
            className="pointer-events-none absolute"
            style={{
              left: "50%",
              top: `${CORE_Y * 100}%`,
              transform: "translate(-50%, -50%)",
              opacity: ringOn ? 1 : 0,
              transition: reduced ? "none" : "opacity 1400ms cubic-bezier(0.65, 0, 0.35, 1)",
            }}
          >
            <VoiceRing phase={speaking ? "speaking" : "idle"} size={Math.round(CORE_R * 2 * scale * 1.9)} />
          </div>
          <div
            role="status"
            aria-live="polite"
            className="absolute inset-x-0 px-6 text-center"
            style={{ top: `calc(${CORE_Y * 100}% + ${Math.round((CORE_R + 165) * scale)}px)` }}
          >
            <div className="relative mx-auto h-[6.5em] w-full max-w-3xl">
              <p
                data-dedication
                aria-hidden={!s.dedication}
                className="absolute inset-x-0 top-0 font-display font-light"
                style={{ ...line(s.dedication, 1400), fontSize: "clamp(1.5rem, 3vw, 2.5rem)", letterSpacing: "0.02em", color: "#eaf8ff", textShadow: "0 0 28px rgb(33 212 253 / 0.35)" }}
              >
                {DEDICATION}
              </p>
              <p
                data-welcome
                aria-hidden={!s.welcome}
                className="absolute inset-x-0 top-0 font-display"
                style={{ ...line(s.welcome, 1100), fontSize: "clamp(1.05rem, 1.9vw, 1.45rem)", color: "rgb(214 236 250 / 0.9)" }}
              >
                {WELCOME}
              </p>
            </div>
          </div>
        </>
      )}

      <button
        type="button"
        onClick={skip}
        aria-label={words ? "Skip the introduction" : "Skip the start-up animation"}
        className="absolute bottom-6 right-6 rounded-md px-3 py-1.5 text-xs uppercase tracking-[0.2em] text-[rgb(214_236_250/0.55)] outline-none transition-colors hover:text-[rgb(234_248_255/0.95)] focus-visible:ring-2 focus-visible:ring-[rgb(33_212_253/0.7)]"
      >
        Skip
      </button>
    </div>
  );
}
