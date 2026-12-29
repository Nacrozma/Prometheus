import { listen } from "@tauri-apps/api/event";
import { useEffect } from "react";
import { toast } from "sonner";
import { create } from "zustand";
import { audio } from "@/features/voice/audioEngine";
import { api } from "@/lib/bridge";
import { useAtlasQuery } from "@/lib/query";
import type { PresenceEvent, PresenceSnapshot } from "@/lib/schemas";
import { useVoice } from "@/state/voice";

/** The core's Presence state, as last read. The window and the orb display it; they never decide it. */
export const usePresence = create<{ snap: PresenceSnapshot | null }>(() => ({ snap: null }));

/** How long the "interrupted" moment lasts before the core is told it settled (matches the ring). */
export const INTERRUPT_SETTLE_MS = 700;

const tell = (e: PresenceEvent) =>
  void api
    .presenceEvent(e)
    .then((snap) => usePresence.setState({ snap }))
    .catch(() => undefined);

/**
 * What the voice did, as Presence events, from one change of the voice store to the next. Pure, so
 * the mapping is testable without audio.
 */
export function voiceEvents(
  prev: { playback: string; error: string | null; interruptedAt: number },
  next: { playback: string; error: string | null; interruptedAt: number },
  /** In Private mode the microphone is never opened, so a message then (such as the refusal itself) is a
   *  notice for the window, not a voice failure: the core keeps showing Private. */
  privateMode = false,
): PresenceEvent[] {
  const out: PresenceEvent[] = [];
  if (prev.playback !== "speaking" && next.playback === "speaking") out.push({ kind: "speak_start" });
  if (prev.playback === "speaking" && next.playback !== "speaking" && next.playback !== "paused") {
    out.push(next.interruptedAt !== prev.interruptedAt ? { kind: "interrupt" } : { kind: "speak_end" });
  }
  if (next.error && next.error !== prev.error && !privateMode) out.push({ kind: "failure", reason: next.error });
  if (!next.error && prev.error) out.push({ kind: "clear_error" });
  return out;
}

/**
 * Mounted once in the shell. Reads the core's Presence state on every relevant change, reports what
 * the speakers and the voice did (the microphone is reported by the voice store itself, which must
 * ask the core before capturing), closes the microphone the moment Private mode turns on, and
 * reacts to the system-wide talk shortcut.
 */
export function PresenceBridge() {
  const status = useAtlasQuery("presence", api.presenceStatus, [
    "presence",
    "approvals",
    "tasks",
    "conversations",
    "specialists",
    "settings",
  ]);
  useEffect(() => {
    if (status.data) usePresence.setState({ snap: status.data });
  }, [status.data]);

  // Private mode was turned on (here, in the tray, or in another way): stop capturing at once.
  const snap = usePresence((s) => s.snap);
  useEffect(() => {
    if (snap?.private && useVoice.getState().capture !== "off") useVoice.getState().cancelListening();
  }, [snap?.private, snap?.seq]);

  // Speech output and voice errors, as they happen.
  useEffect(() => {
    let settle: number | undefined;
    return useVoice.subscribe((next, prev) => {
      for (const e of voiceEvents(prev, next, Boolean(usePresence.getState().snap?.private))) {
        tell(e);
        if (e.kind === "interrupt") {
          window.clearTimeout(settle);
          settle = window.setTimeout(() => tell({ kind: "settle" }), INTERRUPT_SETTLE_MS);
        }
      }
    });
  }, []);

  // The system-wide talk shortcut (the shell sends it only when the window is on screen and the core
  // allowed it), and its refusal in Private mode.
  useEffect(() => {
    const offs: (() => void)[] = [];
    let gone = false;
    const sub = <T,>(name: string, fn: (p: T) => void) =>
      void listen<T>(name, (e) => fn(e.payload))
        .then((un) => (gone ? un() : offs.push(un)))
        .catch(() => undefined);
    sub<{ source?: string }>("atlas://talk", () => {
      const v = useVoice.getState();
      if (!v.settings?.enabled) return void toast("Voice is off. Turn it on in Settings → Voice.");
      audio.context();
      void v.toggleListening("global_shortcut");
    });
    sub(
      "atlas://talk-refused",
      () => void toast("Private mode is on, so the microphone stays off.", { id: "private-refused" }),
    );
    return () => {
      gone = true;
      offs.forEach((f) => f());
    };
  }, []);

  return null;
}
