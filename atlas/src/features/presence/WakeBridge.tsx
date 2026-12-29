import { Ear, EarOff } from "lucide-react";
import { useEffect, useSyncExternalStore } from "react";
import { toast } from "sonner";
import { create } from "zustand";
import { Tooltip } from "@/components/ui/primitives";
import { api, AtlasError } from "@/lib/bridge";
import { useAtlasQuery } from "@/lib/query";
import type { WakeStatus } from "@/lib/schemas";
import { cn } from "@/lib/format";
import { useUi } from "@/state/ui";
import { useVoice } from "@/state/voice";
import { audio } from "@/features/voice/audioEngine";
import { wakeMonitor, type MonitorPhase } from "./wakeMonitor";

/** The core's wake-word status, as last read (settings, readiness, counts). */
export const useWake = create<{ status: WakeStatus | null }>(() => ({ status: null }));

export function useMonitorPhase(): { phase: MonitorPhase; error: string | null } {
  const phase = useSyncExternalStore(
    (fn) => wakeMonitor.subscribe(fn),
    () => wakeMonitor.phase,
  );
  return { phase, error: wakeMonitor.error };
}

/**
 * Whether the window should be listening for "ATLAS" right now. The core says whether the wake
 * word may run (on, model and engine installed, not Private); voice must be on with speech
 * recognition ready (a wake leads to a recording); and the microphone must not be recording already.
 */
export function shouldMonitor(
  w: Pick<WakeStatus, "active"> | null,
  v: { enabled: boolean; sttReady: boolean; capture: "off" | "listening" | "transcribing" },
): boolean {
  return Boolean(w?.active) && v.enabled && v.sttReady && v.capture === "off";
}

export async function setWakeWord(on: boolean) {
  const s = await api.settings();
  await api.updateSettings({ ...s, presence: { ...s.presence, wake_word: on } });
}

/**
 * Mounted once in the shell. Starts and stops the wake-word monitor as the core's status and the
 * voice allow, and turns a wake into a recording (with what was said right after "ATLAS").
 */
export function WakeBridge() {
  const q = useAtlasQuery("wake-status", api.wakeStatus, ["presence", "settings"]);
  useEffect(() => {
    if (q.data) useWake.setState({ status: q.data });
  }, [q.data]);

  const status = useWake((s) => s.status);
  const enabled = useVoice((s) => Boolean(s.settings?.enabled));
  const sttReady = useVoice((s) => Boolean(s.status?.stt_ready));
  const capture = useVoice((s) => s.capture);
  const deviceId = useVoice((s) => s.settings?.input_device ?? null);
  const want = shouldMonitor(status, { enabled, sttReady, capture });

  useEffect(() => {
    if (want) void wakeMonitor.start({ deviceId, fixture: status?.fixtures });
    else wakeMonitor.stop();
  }, [want, deviceId, status?.fixtures]);
  useEffect(() => () => wakeMonitor.stop(), []);

  const reload = q.reload;
  useEffect(() => {
    wakeMonitor.onWake = (handoff) => {
      // The owner called ATLAS: show the conversation, where the recording and the request appear.
      const ui = useUi.getState();
      if (ui.route !== "companion" && ui.route !== "orbit") ui.navigate("companion");
      if (useVoice.getState().acknowledgeWake) audio.chime();
      void useVoice.getState().startListening("wake", { preroll: handoff });
      reload();
    };
    wakeMonitor.onRefused = () => reload();
    return () => {
      wakeMonitor.onWake = null;
      wakeMonitor.onRefused = null;
    };
  }, [reload]);

  // Test builds only: the e2e suite sounds the stand-in microphone's keyword tone through this.
  useEffect(() => {
    if (!status?.fixtures) return;
    const w = window as unknown as { __atlasWakeTone?: (on: boolean) => void };
    w.__atlasWakeTone = (on) => wakeMonitor.tone(on);
    return () => {
      delete w.__atlasWakeTone;
    };
  }, [status?.fixtures]);

  return null;
}

/**
 * The persistent indicator: shown whenever the wake word is on, in the rail (or floating when the
 * rail is hidden). It says whether the microphone is open for the wake word, and one click turns
 * the wake word off.
 */
export function WakeIndicator({ floating = false }: { floating?: boolean }) {
  const status = useWake((s) => s.status);
  const { phase, error } = useMonitorPhase();
  if (!status?.enabled) return null;
  const listening = phase === "monitoring";
  const label = listening
    ? "Listening for “ATLAS” (on this computer only). Click to turn off."
    : phase === "suspended"
      ? "Wake word on, waiting: click anywhere in the window to let it use the microphone. Click here to turn off."
      : error
        ? `Wake word on, but not listening: ${error} Click to turn off.`
        : status.blocked
          ? `Wake word on, but not listening: ${status.blocked} Click to turn off.`
          : "Wake word on, not listening right now. Click to turn off.";
  const off = async () => {
    try {
      wakeMonitor.stop();
      await setWakeWord(false);
      toast("Wake word off. The microphone is closed.", { id: "wake-off" });
    } catch (e) {
      toast.error(e instanceof AtlasError ? e.message : "The wake word could not be turned off.");
    }
  };
  return (
    <Tooltip label={label}>
      <button
        onClick={() => void off()}
        aria-label={label}
        data-wake-indicator={listening ? "listening" : "waiting"}
        className={cn(
          "relative grid size-9 place-items-center rounded-md transition-colors",
          listening ? "bg-accent-soft text-accent-strong hover:bg-bg-3" : "text-text-3 hover:bg-bg-3 hover:text-text-1",
          floating && "fixed right-3 top-3 z-40 border border-line-1 bg-bg-1/90 shadow-md backdrop-blur",
        )}
      >
        {listening ? <Ear className="size-[1.05rem]" strokeWidth={1.75} aria-hidden /> : <EarOff className="size-[1.05rem]" strokeWidth={1.75} aria-hidden />}
        {listening && <span aria-hidden className="absolute right-1.5 top-1.5 size-1.5 rounded-full bg-accent motion-safe:animate-pulse" />}
      </button>
    </Tooltip>
  );
}
