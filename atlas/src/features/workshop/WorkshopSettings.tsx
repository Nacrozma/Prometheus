import type { ReactNode } from "react";
import { toast } from "sonner";
import { Button, Panel, Segmented, Switch } from "@/components/ui/primitives";
import { api, AtlasError } from "@/lib/bridge";
import { useAtlasQuery } from "@/lib/query";
import type { Settings } from "@/lib/schemas";

function Row({ title, desc, children }: { title: ReactNode; desc?: ReactNode; children: ReactNode }) {
  return (
    <div className="flex flex-wrap items-center gap-4 border-b border-line-1 py-4 last:border-0">
      <div className="min-w-0 flex-1 basis-72">
        <p className="text-sm font-medium text-text-1">{title}</p>
        {desc && <p className="mt-0.5 text-xs text-text-3">{desc}</p>}
      </div>
      <div className="shrink-0">{children}</div>
    </div>
  );
}

const Experimental = () => <span className="ml-2 rounded-xs border border-[color:var(--warn)]/40 px-1 font-mono text-[0.6rem] tracking-wider text-warn">EXPERIMENTAL</span>;

/** Settings → Workshop: the Spatial Workshop, the floating orb and experimental hand tracking. */
export function WorkshopSettingsSection({ s, save }: { s: Settings; save: (n: Settings) => Promise<void> }) {
  const w = s.workshop;
  const h = w.hand_tracking;
  const set = (patch: Partial<Settings["workshop"]>) => save({ ...s, workshop: { ...w, ...patch } });
  const setH = (patch: Partial<Settings["workshop"]["hand_tracking"]>) => set({ hand_tracking: { ...h, ...patch } });
  const model = useAtlasQuery("workshop:hand-model", api.handModelStatus, ["settings"]);
  const remove = async () => {
    try {
      await api.handModelRemove();
      model.reload();
      toast.success("Hand-tracking model removed");
    } catch (e) {
      toast.error(e instanceof AtlasError ? e.message : String(e));
    }
  };

  return (
    <div className="mt-6 flex flex-col gap-6" data-workshop-settings>
      <Panel className="px-5">
        <Row title="Spatial Workshop" desc="Show the Workshop in the navigation. Turning it off hides the page; nothing is deleted.">
          <Switch checked={w.enabled} label="Spatial Workshop" onChange={(enabled) => void set({ enabled })} />
        </Row>
        <Row title="Open the Workshop when ATLAS starts" desc="Instead of Home.">
          <Switch checked={w.open_on_start} disabled={!w.enabled} label="Open the Workshop on start" onChange={(open_on_start) => void set({ open_on_start })} />
        </Row>
        <Row title="Remember card layouts" desc="Where you placed cards, per project. Layouts are presentation only; files never move. When off, layouts last until ATLAS closes.">
          <Switch checked={w.remember_layouts} label="Remember card layouts" onChange={(remember_layouts) => void set({ remember_layouts })} />
        </Row>
        <Row title="Animation intensity" desc="Calm uses fewer, slower pulses. Reduced motion (Appearance, or your system setting) always shows still frames.">
          <Segmented label="Animation intensity" value={w.intensity} options={[{ value: "full", label: "Full" }, { value: "calm", label: "Calm" }]} onChange={(intensity) => void set({ intensity })} />
        </Row>
      </Panel>

      <Panel className="px-5">
        <Row title="Floating orb" desc="A small always-on-top orb that shows when ATLAS is listening, thinking, speaking or waiting for your approval. Click it to open ATLAS; drag it anywhere. It is a view: it has no assistant of its own.">
          <Switch checked={w.orb_enabled} label="Floating orb" onChange={(orb_enabled) => void set({ orb_enabled })} />
        </Row>
        <Row title="Orb size">
          <Segmented label="Orb size" value={w.orb_size} options={[{ value: "small", label: "Small" }, { value: "medium", label: "Medium" }, { value: "large", label: "Large" }]} onChange={(orb_size) => void set({ orb_size })} />
        </Row>
        <Row title="Orb position" desc={w.orb_position ? "Where you last left it." : "Bottom right of the main screen."}>
          <Button size="sm" disabled={!w.orb_position} onClick={() => void set({ orb_position: null })}>
            Reset position
          </Button>
        </Row>
      </Panel>

      <Panel className="px-5">
        <Row
          title={
            <>
              Hand tracking
              <Experimental />
            </>
          }
          desc="Move, scale and put aside cards with your hands, using your webcam. Off by default. Turning this on only adds a Start button to the Workshop; the camera turns on when you press it and off when you stop or leave. Processed on this computer; nothing is recorded or sent. Not reliable in every light: the mouse and keyboard always work."
        >
          <Switch checked={h.enabled} label="Hand tracking" onChange={(enabled) => void setH({ enabled })} />
        </Row>
        <Row title="Gesture sensitivity" desc="Higher reacts to smaller, slower movements.">
          <div className="flex items-center gap-2">
            <input type="range" min={1} max={10} value={h.sensitivity} aria-label="Gesture sensitivity" disabled={!h.enabled} onChange={(e) => void setH({ sensitivity: Number(e.target.value) })} />
            <span className="w-5 font-mono text-xs text-text-2">{h.sensitivity}</span>
          </div>
        </Row>
        <Row title="Pinch calibration" desc={h.pinch_threshold ? `Calibrated (threshold ${h.pinch_threshold}). Calibrate again from the Workshop's camera panel.` : "Not calibrated: the default threshold is used. Calibrate from the Workshop's camera panel."}>
          <Button size="sm" disabled={!h.pinch_threshold} onClick={() => void setH({ pinch_threshold: null })}>
            Reset
          </Button>
        </Row>
        <Row title="Gesture hints" desc="Show the gesture list beside the camera preview.">
          <Switch checked={h.show_hints} label="Gesture hints" onChange={(show_hints) => void setH({ show_hints })} />
        </Row>
        <Row
          title="Hand-tracking model"
          desc={
            model.data
              ? model.data.installed
                ? `${model.data.name}, ${(model.data.bytes / 1_000_000).toFixed(1)} MB, ${model.data.license}. Verified against SHA-256 ${model.data.sha256.slice(0, 12)}… each time it is used.`
                : `Not downloaded. The Workshop offers the download (${(model.data.bytes / 1_000_000).toFixed(1)} MB from ${model.data.source}) when you first start hand tracking.`
              : "Checking…"
          }
        >
          <Button size="sm" disabled={!model.data?.installed} onClick={() => void remove()}>
            Remove
          </Button>
        </Row>
        <Row title="Camera status" desc="The camera is only ever on while the Workshop shows CAMERA ON beside the preview. Your operating system's camera light is the final word.">
          <span className="font-mono text-xs text-text-3">Off unless hand tracking is running</span>
        </Row>
      </Panel>
    </div>
  );
}
