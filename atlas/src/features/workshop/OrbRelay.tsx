import { useEffect, useRef } from "react";
import { useReducedMotion } from "@/components/Emblem";
import { audio } from "@/features/voice/audioEngine";
import { api } from "@/lib/bridge";
import { orbPhase, useActivity } from "./activity";

/**
 * Sends the floating orb what ATLAS is doing (mounted only while the orb is on). The state is
 * derived here from the same real events as everywhere else; the orb only displays it. Sends on
 * change, the audio level ~15 times a second while listening or speaking, and a heartbeat every
 * 5 s so the orb can tell when the main window has stopped.
 */
export function OrbRelay({ calm, offlineMode }: { calm: boolean; offlineMode: boolean }) {
  const activity = useActivity();
  const reduced = useReducedMotion();
  const phase = orbPhase(activity, offlineMode);
  const latest = useRef({ phase, reduced, calm });
  latest.current = { phase, reduced, calm };

  useEffect(() => {
    const send = () => {
      const l = latest.current;
      const level = l.phase === "listening" || l.phase === "speaking" ? audio.level() : 0;
      void api.orbSetState({ phase: l.phase, level, reduced_motion: l.reduced, calm: l.calm }).catch(() => undefined);
    };
    send();
    const audible = phase === "listening" || phase === "speaking";
    const t = window.setInterval(send, audible ? 66 : 5000);
    return () => window.clearInterval(t);
  }, [phase, reduced, calm]);
  return null;
}
