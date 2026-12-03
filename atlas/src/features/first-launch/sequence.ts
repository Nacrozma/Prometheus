/**
 * Neural Genesis: the timeline of Atlas's introduction and everyday start-up. Pure so it can be
 * tested without a browser. The component schedules one timer per phase change and asks this module
 * where the story is ("concept time") for the canvas; nothing here touches the DOM.
 *
 *     0.0 s  first pulse          5.2 s  core online (rings, shockwave, hex wave)   11.3 s  welcome
 *     0.9 s  synapses grow        5.8 s  emblem and ATLAS decode                    15.1 s  hand-off
 *     3.4 s  convergence          7.0 s  "Created with love."                       16.4 s  end
 *
 * Three ways to play it:
 * - full (first launch and Settings → Replay): the whole story with the dedication and welcome;
 * - everyday: the same story compressed to 2.7 s by mapping real time onto its key moments
 *   (`EVERYDAY_SEGMENTS`), without words; it is a setting and never plays with reduced motion;
 * - reduced motion: a still frame of the finished core and name while the words keep their reading time.
 *
 * Design: docs/redesign/prototypes/atlas-boot.html (concept 1) and docs/ATLAS_FIRST_LAUNCH_EXPERIENCE.md.
 */

/** The creator's dedication. Shown exactly as written; never altered, translated or logged. */
export const DEDICATION = "Created with love.";
/** Atlas's first words, exactly as written; it never uses the owner's name. */
export const WELCOME = "Welcome. I'm Atlas. It's good to finally meet you.";

export type Phase = "pulse" | "synapses" | "converge" | "online" | "dedication" | "welcome" | "leaving" | "done";

export const PHASES: readonly Phase[] = ["pulse", "synapses", "converge", "online", "dedication", "welcome", "leaving", "done"];

/** Start time of each phase in the full story, in ms. This is also the canvas's concept time. */
const FULL: Record<Phase, number> = {
  pulse: 0,
  synapses: 900,
  converge: 3400,
  online: 5200, // the emblem draws and ATLAS decodes from 5.8 s
  dedication: 7000, // reading time to the next phase: 4.3 s
  welcome: 11300, // 3.8 s
  leaving: 15100, // the core settles and the scene fades
  done: 16400,
};

/** Reduced motion: the still scene appears at once; the words keep the same reading time; no fades. */
const REDUCED: Record<Phase, number> = {
  pulse: 0,
  synapses: 0,
  converge: 0,
  online: 0,
  dedication: 400,
  welcome: 4700,
  leaving: 8500,
  done: 8500,
};

/** The concept time drawn under reduced motion: core online, emblem and name complete. */
export const STILL_MS = 7600;

/** Everyday start-up: [concept start, concept end, real duration] in ms, played back to back. */
export const EVERYDAY_SEGMENTS: readonly (readonly [number, number, number])[] = [
  [150, 700, 250], // the first pulse
  [1400, 3100, 600], // synapses race to the window edges
  [3600, 5700, 750], // the tips fly into the core, which comes online
  [5900, 6900, 450], // ATLAS decodes
  [FULL.leaving, FULL.done, 650], // hand-off
];

export const EVERYDAY_TOTAL_MS = EVERYDAY_SEGMENTS.reduce((sum, [, , d]) => sum + d, 0);

/** Concept time (ms) shown `realMs` after an everyday start-up began. */
export function everydayConceptTime(realMs: number): number {
  let acc = 0;
  for (const [a, b, d] of EVERYDAY_SEGMENTS) {
    if (realMs <= acc + d) return a + ((b - a) * Math.max(0, realMs - acc)) / d;
    acc += d;
  }
  return FULL.done;
}

/** The first real time (ms) at which an everyday start-up reaches `conceptMs`. */
function everydayRealTime(conceptMs: number): number {
  let acc = 0;
  for (const [a, b, d] of EVERYDAY_SEGMENTS) {
    if (conceptMs <= a) return acc;
    if (conceptMs <= b) return acc + ((conceptMs - a) / (b - a)) * d;
    acc += d;
  }
  return acc;
}

/** Everyday phase starts, derived from the segments. The words' phases take no time at all. */
const EVERYDAY: Record<Phase, number> = Object.fromEntries(
  PHASES.map((p) => [p, p === "done" ? EVERYDAY_TOTAL_MS : Math.round(everydayRealTime(FULL[p]))]),
) as Record<Phase, number>;

export type Playback = "full" | "reduced" | "everyday";

export function startTimes(reduced: boolean, playback: Playback = reduced ? "reduced" : "full"): Record<Phase, number> {
  if (playback === "everyday") return EVERYDAY;
  return reduced || playback === "reduced" ? REDUCED : FULL;
}

/** Where each phase begins on the canvas's story timeline (ms). */
export function conceptStart(phase: Phase): number {
  return FULL[phase];
}

/**
 * Concept time for the full story: the phase's start plus the time spent in it, never past the next
 * phase's start. Keeps the picture in step when a phase is held (Atlas finishing its sentence) or
 * cut short (Skip jumps straight to the hand-off).
 */
export function fullConceptTime(phase: Phase, msInPhase: number): number {
  const i = PHASES.indexOf(phase);
  const next = PHASES[i + 1];
  if (!next) return FULL.done;
  return Math.min(FULL[phase] + Math.max(0, msInPhase), FULL[next]);
}

/** Phases that actually show for a while (zero-length ones are skipped, so their words never flash). */
export function shownPhases(times: Record<Phase, number>): Phase[] {
  return PHASES.filter((p, i) => {
    const next = PHASES[i + 1];
    return i === 0 || !next || times[next] > times[p];
  });
}

/** The phase showing `ms` after the start. */
export function phaseAt(ms: number, reduced: boolean, playback?: Playback): Phase {
  const t = startTimes(reduced, playback);
  let current: Phase = "pulse";
  for (const p of PHASES) if (ms >= t[p]) current = p;
  return current;
}

export function totalMs(reduced: boolean, playback?: Playback): number {
  return startTimes(reduced, playback).done;
}

/** Whether a phase has been reached (phases only move forward). */
export function reached(current: Phase, target: Phase): boolean {
  return PHASES.indexOf(current) >= PHASES.indexOf(target);
}

/** What the page (not the canvas) shows in a phase. */
export function scene(phase: Phase) {
  return {
    online: reached(phase, "online"),
    dedication: phase === "dedication",
    welcome: phase === "welcome",
    leaving: reached(phase, "leaving"),
  };
}

/** Whether the full introduction plays at startup: only until it has finished or been skipped once. */
export function shouldPlayAtStartup(completedAt: string | null | undefined): boolean {
  return !completedAt;
}

/**
 * Whether the everyday start-up plays: the introduction has been seen, the setting is on, motion is
 * not reduced and the window is actually visible (not started hidden in the tray).
 */
export function shouldPlayEveryday(opts: { completedAt: string | null | undefined; enabled: boolean; reducedMotion: boolean; visible: boolean }): boolean {
  return Boolean(opts.completedAt) && opts.enabled && !opts.reducedMotion && opts.visible;
}
