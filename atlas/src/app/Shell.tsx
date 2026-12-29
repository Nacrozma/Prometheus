import { SiblingsPage } from "@/features/siblings/Siblings";
import { FocusBar, FocusDialog } from "@/features/focus/Focus";
import { VaultPage } from "@/features/vault/Vault";
import { TrustPage } from "@/features/trust/Trust";
import { SpecialistsPage } from "@/features/specialists/Specialists";
import { ForgePage } from "@/features/forge/Forge";
import { lazy, Suspense, useEffect, useRef } from "react";
import { OrbRelay } from "@/features/workshop/OrbRelay";
import { api } from "@/lib/bridge";
import { useAtlasQuery } from "@/lib/query";
import { ErrorBoundary } from "@/components/ErrorBoundary";
import { Spinner } from "@/components/ui/primitives";
import { CompanionPage } from "@/features/companion/Companion";
import { FilesPage } from "@/features/files/Files";
import { HomePage } from "@/features/home/Home";
import { IntegrationsPage } from "@/features/integrations/Integrations";
import { MemoryPage } from "@/features/memory/Memory";
import { MissionControlPage } from "@/features/mission-control/MissionControl";
import { OrbitPage } from "@/features/orbit/Orbit";
import { ProjectsPage } from "@/features/projects/Projects";
import { SettingsPage } from "@/features/settings/Settings";
import { TasksPage } from "@/features/tasks/Tasks";
import { VoicePage } from "@/features/voice/Voice";
import { PresenceProvider } from "@/features/desktop/PresenceProvider";
import { PresenceBridge } from "@/features/presence/PresenceBridge";
import { WakeBridge, WakeIndicator } from "@/features/presence/WakeBridge";
import { VoiceProvider } from "@/features/voice/VoiceProvider";
import { useUi } from "@/state/ui";
import { ApprovalDock } from "./ApprovalDock";
import { CommandPalette, newConversation } from "./CommandPalette";
import { NAV, Rail } from "./Rail";

// The map pulls in the graph library; load it on first visit.
// The Workshop (canvas visualizer, 3D and hand tracking) loads on first visit.
const WorkshopPage = lazy(() => import("@/features/workshop/Workshop").then((m) => ({ default: m.WorkshopPage })));
const AtlasMapPage = lazy(() => import("@/features/atlas-map/AtlasMap").then((m) => ({ default: m.AtlasMapPage })));

/** The floating orb's state relay (only while the orb is on) and "open the Workshop on start". */
function WorkshopPresence() {
  const settings = useAtlasQuery("settings", api.settings, ["settings"]);
  const w = settings.data?.workshop;
  const opened = useRef(false);
  useEffect(() => {
    if (!w || opened.current) return;
    opened.current = true;
    if (w.enabled && w.open_on_start && useUi.getState().route === "home") useUi.getState().navigate("workshop");
  }, [w]);
  return w?.orb_enabled ? <OrbRelay calm={w.intensity === "calm"} offlineMode={settings.data?.network.offline_mode ?? false} /> : null;
}

function useShortcuts() {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const mod = e.ctrlKey || e.metaKey;
      const ui = useUi.getState();
      if (mod && e.key.toLowerCase() === "k") {
        e.preventDefault();
        ui.setPalette(!ui.paletteOpen);
      } else if (mod && e.key.toLowerCase() === "n" && !e.shiftKey) {
        e.preventDefault();
        void newConversation();
      } else if (mod && e.shiftKey && e.key.toLowerCase() === "o") {
        e.preventDefault();
        ui.navigate("orbit");
      } else if (mod && e.key === ",") {
        e.preventDefault();
        ui.navigate("settings");
      } else if (mod && /^[1-9]$/.test(e.key)) {
        const n = NAV.find((x) => x.shortcut === e.key);
        if (n) {
          e.preventDefault();
          ui.navigate(n.route);
        }
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);
}

export function Shell() {
  const route = useUi((s) => s.route);
  const immersive = useUi((s) => s.immersive);
  useShortcuts();
  return (
    <div className="flex h-full bg-bg-1">
      <a href="#main" className="sr-only-focusable fixed left-2 top-2 z-50 rounded-md bg-accent px-3 py-2 text-text-inverse">
        Skip to content
      </a>
      {!immersive && <Rail />}
      <main id="main" className="atmosphere relative flex min-w-0 flex-1 flex-col overflow-hidden" tabIndex={-1}>
        {/* In the page flow, above the page: it takes its own space and never covers content. */}
        {!immersive && <FocusBar />}
        <ErrorBoundary key={route} label={NAV.find((n) => n.route === route)?.label ?? "Settings"}>
        <div className="min-h-0 flex-1 anim-fade">
          {route === "home" && <HomePage />}
          {route === "companion" && <CompanionPage />}
          {route === "orbit" && <OrbitPage />}
          {route === "tasks" && <TasksPage />}
          {route === "map" && (
            <Suspense fallback={<div className="grid h-full place-items-center"><Spinner label="Loading the Atlas Map" /></div>}>
              <AtlasMapPage />
            </Suspense>
          )}
          {route === "forge" && <ForgePage />}
          {route === "siblings" && <SiblingsPage />}
          {route === "mission" && <MissionControlPage />}
          {route === "projects" && <ProjectsPage />}
          {route === "memory" && <MemoryPage />}
          {route === "files" && <FilesPage />}
          {route === "workshop" && (
            <Suspense fallback={<div className="grid h-full place-items-center"><Spinner /></div>}>
              <WorkshopPage />
            </Suspense>
          )}
          {route === "vault" && <VaultPage />}
          {route === "trust" && <TrustPage />}
          {route === "specialists" && <SpecialistsPage />}
          {route === "integrations" && <IntegrationsPage />}
          {route === "voice" && <VoicePage />}
          {route === "settings" && <SettingsPage />}
        </div>
        </ErrorBoundary>
      </main>
      <ApprovalDock />
      <CommandPalette />
      <VoiceProvider />
      <PresenceProvider />
      <PresenceBridge />
      <WakeBridge />
      {immersive && <WakeIndicator floating />}
      <WorkshopPresence />
      <FocusDialog />
    </div>
  );
}
