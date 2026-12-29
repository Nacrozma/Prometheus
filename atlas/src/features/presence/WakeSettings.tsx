import { Download, Ear, RotateCcw } from "lucide-react";
import { useEffect, useState } from "react";
import { toast } from "sonner";
import { Badge, Button, Panel, Segmented, Switch } from "@/components/ui/primitives";
import { Row } from "@/features/desktop/DesktopSettings";
import { api, AtlasError } from "@/lib/bridge";
import type { DownloadProgress, Settings, WakeSensitivity, WakeStatus } from "@/lib/schemas";
import { useVoice } from "@/state/voice";
import { useMonitorPhase, useWake } from "./WakeBridge";

const SENSITIVITY: { value: WakeSensitivity; label: string }[] = [
  { value: "low", label: "Low" },
  { value: "balanced", label: "Balanced" },
  { value: "high", label: "High" },
];
const COOLDOWNS = [1000, 2000, 3000, 5000];

function progressText(p: DownloadProgress | null): string {
  if (!p) return "Starting…";
  if (p.phase === "downloading") return p.total ? `Downloading: ${Math.round((p.received / p.total) * 100)}%` : "Downloading…";
  if (p.phase === "verifying") return "Checking the download…";
  if (p.phase === "unpacking") return "Unpacking…";
  return "Ready";
}

/** What the wake word is doing, in one honest line. */
export function wakeStateText(w: WakeStatus | null, phase: string, monitorError: string | null, voice: { enabled: boolean; sttReady: boolean }): { text: string; tone: "accent" | "neutral" | "warn" } {
  if (!w || !w.enabled) return { text: "Off: nothing listens for “ATLAS”.", tone: "neutral" };
  if (w.blocked) return { text: `On, but not listening: ${w.blocked}`, tone: "warn" };
  if (!voice.enabled) return { text: "On, but not listening: voice is off (Settings → Voice).", tone: "warn" };
  if (!voice.sttReady) return { text: "On, but not listening: speech recognition is not set up (Settings → Voice).", tone: "warn" };
  if (monitorError) return { text: `On, but not listening: ${monitorError}`, tone: "warn" };
  if (w.error) return { text: `On, but not listening: ${w.error}`, tone: "warn" };
  if (phase === "suspended") return { text: "On, waiting: click anywhere in the window to let it use the microphone.", tone: "warn" };
  if (phase === "monitoring") return { text: "Listening for “ATLAS”, on this computer only.", tone: "accent" };
  return { text: "On, paused while the microphone is in use for a request.", tone: "neutral" };
}

/**
 * Settings → Presence → Wake word. Off by default; the model is a separate, verified download.
 * Everything the switch promises is enforced by the core (refused while Private, nothing stored).
 */
export function WakeSettings({ s, save }: { s: Settings; save: (n: Settings) => Promise<void> }) {
  const p = s.presence;
  const w = useWake((x) => x.status);
  const { phase, error: monitorError } = useMonitorPhase();
  const voiceOn = useVoice((x) => Boolean(x.settings?.enabled));
  const sttReady = useVoice((x) => Boolean(x.status?.stt_ready));
  const [busy, setBusy] = useState<string | null>(null);
  const set = (patch: Partial<Settings["presence"]>) => save({ ...s, presence: { ...p, ...patch } });

  // The counts move while it listens: refresh them every few seconds while this page is open.
  useEffect(() => {
    if (!p.wake_word) return;
    const t = window.setInterval(() => void api.wakeStatus().then((status) => useWake.setState({ status })).catch(() => undefined), 3000);
    return () => window.clearInterval(t);
  }, [p.wake_word]);

  const install = async () => {
    if (!w) return;
    setBusy(progressText(null));
    try {
      await api.voiceInstall(w.model.id, (pr) => setBusy(progressText(pr)));
      useWake.setState({ status: await api.wakeStatus() });
      toast.success("Wake-word model ready.");
    } catch (e) {
      toast.error(e instanceof AtlasError ? e.message : "The wake-word model could not be downloaded.");
    } finally {
      setBusy(null);
    }
  };

  const reset = async () => {
    try {
      useWake.setState({ status: await api.wakeResetStats() });
    } catch (e) {
      toast.error(e instanceof AtlasError ? e.message : "The counts could not be reset.");
    }
  };

  const modelReady = w?.model.state === "installed";
  const state = wakeStateText(w, phase, monitorError, { enabled: voiceOn, sttReady });
  const st = w?.stats;
  const mb = w ? (w.model.bytes / 1_048_576).toFixed(1) : "17";
  const canTurnOn = !p.private;

  return (
    <Panel className="px-5" data-wake-settings>
      <Row
        title="Wake word “ATLAS”"
        desc={
          <>
            Say “ATLAS” and then your request: ATLAS starts listening without a click. Detection runs on this computer;
            no audio leaves it and nothing is recorded or kept while it waits. While it is on, the microphone stays open
            and the ear in the side rail shows it (click the ear to turn it off). Off until you turn it on.
            <span className="mt-1 block" role="status" data-wake-state={state.tone}>
              <Badge tone={state.tone === "accent" ? "accent" : state.tone === "warn" ? "warn" : "neutral"}>
                {state.tone === "accent" && <Ear className="size-3" aria-hidden />}
                {state.text}
              </Badge>
            </span>
          </>
        }
      >
        <Switch
          checked={p.wake_word}
          label="Wake word"
          disabled={!p.wake_word && !canTurnOn}
          onChange={(wake_word) => void set({ wake_word })}
        />
      </Row>

      <Row
        title="Wake-word model"
        desc={
          modelReady
            ? `Installed: ${w?.model.note}, ${w?.model.license}. It runs on the speech output engine${w?.engine_ready ? " (installed)" : ", which is not set up yet (Settings → Voice)"}.`
            : `A small keyword spotter (${mb} MB, ${w?.model.license ?? "Apache-2.0"}), downloaded from its publisher and checked against a pinned fingerprint before use.`
        }
      >
        {modelReady ? (
          <Badge tone="ok">Ready</Badge>
        ) : busy ? (
          <span className="text-xs text-text-2" role="status">{busy}</span>
        ) : (
          <Button size="sm" icon={<Download className="size-3.5" aria-hidden />} onClick={() => void install()} disabled={!w}>
            Download ({mb} MB)
          </Button>
        )}
      </Row>

      <Row
        title="Sensitivity"
        desc="Higher wakes more readily but is fooled more often by similar words (“at last”). Lower misses more often. Balanced suits most rooms."
      >
        <Segmented label="Wake-word sensitivity" value={p.wake_sensitivity} options={SENSITIVITY} onChange={(wake_sensitivity) => void set({ wake_sensitivity })} />
      </Row>

      <Row title="Pause after a wake" desc="After “ATLAS” is heard, another “ATLAS” within this time is ignored (and counted below).">
        <Segmented
          label="Pause after a wake"
          value={String(p.wake_cooldown_ms)}
          options={(COOLDOWNS.includes(p.wake_cooldown_ms) ? COOLDOWNS : [...COOLDOWNS, p.wake_cooldown_ms].sort((a, b) => a - b)).map((ms) => ({ value: String(ms), label: `${ms / 1000} s` }))}
          onChange={(v) => void set({ wake_cooldown_ms: Number(v) })}
        />
      </Row>

      <div className="border-t border-line-1 py-4" data-wake-diagnostics>
        <div className="flex items-center justify-between gap-3">
          <p className="text-sm font-medium text-text-1">Diagnostics</p>
          <Button size="sm" variant="ghost" icon={<RotateCcw className="size-3.5" aria-hidden />} onClick={() => void reset()} disabled={!st}>
            Reset counts
          </Button>
        </div>
        <p className="mt-0.5 text-xs text-text-3">
          Counted on this computer since the counts were reset or ATLAS started. A wake followed by silence is probably a
          false wake: if that happens often, lower the sensitivity.
        </p>
        {st && (
          <dl className="mt-3 grid grid-cols-2 gap-x-6 gap-y-1.5 text-xs sm:grid-cols-3">
            <Stat label="Wakes" value={st.detections} />
            <Stat label="Followed by a request" value={st.with_request} />
            <Stat label="Followed by silence" value={st.no_request} />
            <Stat label="Ignored (pause after a wake)" value={st.ignored_cooldown} />
            <Stat label="Ignored (ATLAS was speaking)" value={st.ignored_speaking} />
            <Stat label="Ignored (already listening)" value={st.ignored_busy} />
            <Stat label="Audio checked" value={formatDuration(st.audio_seconds)} />
            <Stat label="Processing per 100 ms (median / 95th)" value={st.ms_per_100ms_median == null ? "—" : `${st.ms_per_100ms_median.toFixed(2)} / ${st.ms_per_100ms_p95?.toFixed(2)} ms`} />
            <Stat label="CPU (one core)" value={st.load_percent == null ? "—" : `${st.load_percent.toFixed(1)} %`} />
            <Stat label="Last wake" value={st.last_detection_at ? new Date(st.last_detection_at).toLocaleTimeString() : "—"} />
            <Stat label="Detector" value={w?.loaded ? (w.engine ?? "loaded") : "not loaded"} />
          </dl>
        )}
      </div>
    </Panel>
  );
}

function Stat({ label, value }: { label: string; value: string | number }) {
  return (
    <div className="flex items-baseline justify-between gap-2 border-b border-line-1/60 pb-1">
      <dt className="text-text-3">{label}</dt>
      <dd className="tabular-nums text-text-1">{value}</dd>
    </div>
  );
}

function formatDuration(seconds: number): string {
  if (seconds < 60) return `${Math.round(seconds)} s`;
  if (seconds < 3600) return `${Math.floor(seconds / 60)} min ${Math.round(seconds % 60)} s`;
  return `${Math.floor(seconds / 3600)} h ${Math.round((seconds % 3600) / 60)} min`;
}
