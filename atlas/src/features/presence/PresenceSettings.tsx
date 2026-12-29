import { Mic, MicOff } from "lucide-react";
import { toast } from "sonner";
import { Badge, Panel, Switch } from "@/components/ui/primitives";
import { Row, ShortcutPicker } from "@/features/desktop/DesktopSettings";
import { api, AtlasError } from "@/lib/bridge";
import { useAtlasQuery } from "@/lib/query";
import type { PresenceState, Settings } from "@/lib/schemas";
import { usePresence } from "./PresenceBridge";
import { WakeSettings } from "./WakeSettings";
import { chooseMode, currentChoice, ModePicker } from "./ConversationModes";

/** Plain words for each state the core can report. */
export const PRESENCE_LABEL: Record<PresenceState, string> = {
  idle: "Ready",
  wake_detected: "Heard you",
  listening: "Listening",
  transcribing: "Recognising what you said",
  thinking: "Thinking",
  speaking: "Speaking",
  interrupted: "Interrupted",
  working: "Working",
  awaiting_approval: "Waiting for your OK",
  private: "Private",
  error: "Something failed",
};

/** The microphone indicator: on whenever ATLAS is capturing for a request. */
export function MicIndicator({ live, private: priv }: { live: boolean; private: boolean }) {
  return (
    <span data-mic={live ? "on" : priv ? "private" : "off"} role="status">
      {live ? (
        <Badge tone="err">
          <span className="inline-block size-1.5 rounded-full bg-current" aria-hidden />
          Microphone on
        </Badge>
      ) : (
        <Badge tone="neutral">
          <MicOff className="size-3" aria-hidden />
          {priv ? "Microphone off (Private)" : "Microphone off"}
        </Badge>
      )}
    </span>
  );
}

/**
 * Settings → Presence: Private mode, the system-wide talk shortcut (phase B) and the wake word
 * (phase C). The core enforces all three; this page only asks. Later phases add conversation modes
 * and voice style here.
 */
export function PresenceSettingsSection({ s, save }: { s: Settings; save: (n: Settings) => Promise<void> }) {
  const p = s.presence;
  const snap = usePresence((x) => x.snap);
  const status = useAtlasQuery("desktop-status", api.desktopStatus, ["settings"]);
  const st = status.data;
  const set = (patch: Partial<Settings["presence"]>) => save({ ...s, presence: { ...p, ...patch } });

  const setPrivate = async (on: boolean) => {
    try {
      const next = await api.presenceSetPrivate(on);
      usePresence.setState({ snap: next });
    } catch (e) {
      toast.error(e instanceof AtlasError ? e.message : "Private mode could not be changed");
    }
  };

  const sameAsSummon = p.talk_shortcut === s.desktop.shortcut;

  return (
    <div className="mt-6 flex flex-col gap-6" data-presence-settings>
      <Panel className="px-5 py-4">
        <p className="text-sm font-medium text-text-1">How you talk to ATLAS</p>
        <p className="mt-0.5 text-xs text-text-3">
          Switches at once; also beside the microphone in a conversation and in the tray menu. Whatever the mode, a request
          that sounds incomplete or garbled is not sent: it waits in the message box and ATLAS says why.
        </p>
        <div className="mt-3">
          <ModePicker value={currentChoice(p)} onChange={(c) => void chooseMode(c)} />
        </div>
        {p.mode === "hands_free" && !p.private && (
          <div className="mt-3 flex flex-wrap items-center justify-between gap-3 border-t border-line-1 pt-3">
            <p className="text-xs text-text-3">Answer “ATLAS” with a short, quiet tone so you know it is listening.</p>
            <Switch checked={p.acknowledge_wake} label="Acknowledgement tone" onChange={(acknowledge_wake) => void set({ acknowledge_wake })} />
          </div>
        )}
      </Panel>

      <Panel className="px-5">
        <Row
          title="Private mode"
          desc="The microphone is off everywhere — talk button, shortcuts and the wake word — until you turn this off. Typed requests still work. Also in the tray menu. Hiding the orb does not turn the microphone off; this does."
        >
          <Switch checked={p.private} label="Private mode" onChange={(on) => void setPrivate(on)} />
        </Row>
        <Row
          title="Right now"
          desc={
            snap?.error ? (
              <span className="text-warn">{snap.error}</span>
            ) : (
              "What the microphone and ATLAS are doing, as the core reports it."
            )
          }
        >
          <div className="flex items-center gap-2" data-presence-state={snap?.state ?? "unknown"}>
            <Badge tone="neutral">{snap ? PRESENCE_LABEL[snap.state] : "…"}</Badge>
            <MicIndicator live={Boolean(snap?.mic_live)} private={p.private} />
          </div>
        </Row>
      </Panel>

      <Panel className="px-5">
        <Row
          title="Talk from anywhere"
          desc={
            <>
              A system-wide shortcut: press to start listening, press again to stop, from any app. When ATLAS is hidden
              it comes forward first. Off until you turn it on.
              {p.talk_shortcut_enabled && p.private && (
                <span className="mt-1 block text-text-2">Private mode is on, so the shortcut only says so.</span>
              )}
              {p.talk_shortcut_enabled && st?.talk_error && (
                <span className="mt-1 block text-warn" role="alert" data-talk-error>
                  {st.talk_error}
                </span>
              )}
              {p.talk_shortcut_enabled && st?.talk_registered && (
                <span className="mt-1 block text-ok" data-talk-active>
                  Active.
                </span>
              )}
            </>
          }
        >
          <Switch
            checked={p.talk_shortcut_enabled}
            label="Talk shortcut"
            disabled={st ? !st.shortcut_supported : false}
            onChange={(talk_shortcut_enabled) => void set({ talk_shortcut_enabled })}
          />
        </Row>
        <Row
          title="Talk shortcut"
          desc={
            sameAsSummon ? (
              <span className="text-warn">
                The same keys as the summon shortcut (Settings → Desktop). Choose different keys.
              </span>
            ) : (
              "Needs Ctrl, Alt or the Windows key; combinations the system uses are refused, and it must differ from the summon shortcut. Inside ATLAS, Ctrl+Shift+Space always talks."
            )
          }
        >
          <ShortcutPicker
            name="talk shortcut"
            value={p.talk_shortcut}
            onPick={(talk_shortcut) => void set({ talk_shortcut })}
          />
        </Row>
      </Panel>

      <WakeSettings s={s} save={save} />

      <Panel className="px-5 py-4">
        <p className="flex items-center gap-2 text-sm font-medium text-text-1">
          <Mic className="size-4 text-accent" aria-hidden /> Coming next
        </p>
        <p className="mt-1 text-xs text-text-3">
          Talking over ATLAS to interrupt it, and the voice’s style, are added in the next Presence phases. Speech
          recognition runs on this computer; it shows the request when you finish speaking, not word by word.
        </p>
      </Panel>
    </div>
  );
}
