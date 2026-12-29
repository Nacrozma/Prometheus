import { Activity, Satellite, Brain, ListTodo, Cable, Hammer, FolderKanban, FolderOpen, Home, Library, MessageSquareText, Mic, Octagon, Orbit, Plug, Settings2, ShieldCheck, Users, Boxes } from "lucide-react";
import { toast } from "sonner";
import { Emblem } from "@/components/Emblem";
import { NotificationBell } from "@/features/desktop/NotificationBell";
import { WakeIndicator } from "@/features/presence/WakeBridge";
import { Tooltip } from "@/components/ui/primitives";
import { api } from "@/lib/bridge";
import { cn } from "@/lib/format";
import { useAtlasQuery } from "@/lib/query";
import { useTurns } from "@/state/turns";
import { useUi, type Route } from "@/state/ui";

/** The Command Centre's ten sections (ATLAS 1.0). Every page keeps its own button, label and shortcut;
 * the sections only group and order them, so nothing moved out of reach. */
export const SECTIONS = [
  ["home", "Home"],
  ["intelligence", "Intelligence"],
  ["orbit", "ORBIT"],
  ["projects", "Projects"],
  ["tasks", "Tasks"],
  ["forge", "Forge"],
  ["research", "Research"],
  ["memory", "Memory"],
  ["activity", "Activity"],
  ["settings", "Settings"],
] as const;
export type Section = (typeof SECTIONS)[number][0];

export const NAV: { route: Route; label: string; icon: typeof Home; shortcut: string; section: Section }[] = [
  { route: "home", label: "Home", icon: Home, shortcut: "1", section: "home" },
  { route: "companion", label: "Companion", icon: MessageSquareText, shortcut: "2", section: "intelligence" },
  { route: "specialists", label: "Specialists", icon: Users, shortcut: "", section: "intelligence" },
  { route: "siblings", label: "Siblings", icon: Cable, shortcut: "", section: "intelligence" },
  { route: "orbit", label: "ORBIT", icon: Satellite, shortcut: "", section: "orbit" },
  { route: "projects", label: "Projects", icon: FolderKanban, shortcut: "6", section: "projects" },
  { route: "workshop", label: "Spatial Workshop", icon: Boxes, shortcut: "", section: "projects" },
  { route: "tasks", label: "Tasks", icon: ListTodo, shortcut: "", section: "tasks" },
  { route: "forge", label: "Atlas Forge", icon: Hammer, shortcut: "4", section: "forge" },
  { route: "vault", label: "Knowledge Vault", icon: Library, shortcut: "", section: "research" },
  { route: "files", label: "Files", icon: FolderOpen, shortcut: "8", section: "research" },
  { route: "memory", label: "Memory", icon: Brain, shortcut: "7", section: "memory" },
  { route: "map", label: "Atlas Map", icon: Orbit, shortcut: "3", section: "memory" },
  { route: "mission", label: "Mission Control", icon: Activity, shortcut: "5", section: "activity" },
  { route: "trust", label: "Trust Center", icon: ShieldCheck, shortcut: "", section: "activity" },
  { route: "integrations", label: "Integrations", icon: Plug, shortcut: "9", section: "settings" },
  { route: "voice", label: "Voice", icon: Mic, shortcut: "", section: "settings" },
];

export const sectionOf = (r: Route): Section | null => (r === "settings" ? "settings" : (NAV.find((n) => n.route === r)?.section ?? null));

export async function emergencyStop() {
  try {
    const n = await api.emergencyStop();
    toast.warning(n > 0 ? `Stopped ${n} running ${n === 1 ? "task" : "tasks"}. Pending approvals were cancelled.` : "Nothing was running. Pending approvals were cleared.");
  } catch {
    toast.error("Emergency stop failed");
  }
}

export function Rail() {
  const route = useUi((s) => s.route);
  const navigate = useUi((s) => s.navigate);
  const running = useTurns((s) => Object.values(s.byConversation).some((t) => t.running));
  const approvals = useAtlasQuery("approvals", api.pendingApprovals, ["approvals"]);
  const pending = approvals.data?.length ?? 0;
  const settings = useAtlasQuery("settings", api.settings, ["settings"]);
  const workshopOn = settings.data?.workshop.enabled ?? true;

  const item = (r: Route, label: string, Icon: typeof Home, shortcut?: string, badge?: number, section?: string) => {
    const active = route === r;
    return (
      <Tooltip key={r} label={<span>{section && section !== label && <span className="text-text-3">{section} · </span>}{label}{shortcut && <span className="ml-2 text-text-3">Ctrl {shortcut}</span>}</span>}>
        <button
          onClick={() => navigate(r)}
          aria-label={badge ? `${label} (${badge} waiting for approval)` : label}
          aria-current={active ? "page" : undefined}
          className={cn(
            "group relative grid size-9 place-items-center rounded-md transition-colors duration-[var(--dur-fast)]",
            active ? "bg-accent-soft text-accent-strong" : "text-text-3 hover:bg-bg-3 hover:text-text-1",
          )}
        >
          <span aria-hidden className={cn("absolute -left-[17px] h-5 w-[3px] rounded-r-full bg-accent transition-opacity", active ? "opacity-100" : "opacity-0")} />
          <Icon className="size-[1.05rem]" strokeWidth={1.75} aria-hidden />
          {badge ? (
            <span aria-hidden className="absolute -right-0.5 -top-0.5 grid min-w-4 place-items-center rounded-full bg-warn px-1 text-[0.625rem] font-bold leading-4 text-text-inverse">
              {badge}
            </span>
          ) : null}
        </button>
      </Tooltip>
    );
  };

  return (
    <nav aria-label="Main" className="flex h-full w-[var(--rail-width)] shrink-0 flex-col items-center gap-1 border-r border-line-1 bg-bg-0/70 py-3">
      <button aria-label="ATLAS home" onClick={() => navigate("home")} className="mb-1.5 rounded-md p-0.5">
        <Emblem size={30} animated={running} glow={running} />
      </button>
      <div className="flex min-h-0 w-full flex-1 flex-col items-center overflow-y-auto overflow-x-hidden [scrollbar-width:none]">
        {SECTIONS.map(([key, name], i) => {
          const pages = NAV.filter((n) => n.section === key && (n.route !== "workshop" || workshopOn));
          if (!pages.length) return null;
          return (
            <div key={key} role="group" aria-label={name} className={cn("flex flex-col items-center gap-0.5", i > 0 && "mt-1 border-t border-line-1/70 pt-1")}>
              {pages.map((n) => item(n.route, n.label, n.icon, n.shortcut, n.route === "mission" ? pending : undefined, name))}
            </div>
          );
        })}
      </div>
      <div className="mt-1.5 flex flex-col items-center gap-0.5">
        <WakeIndicator />
        <NotificationBell />
        <Tooltip label={running ? "Emergency stop: cancel all running tasks" : "Emergency stop (nothing running)"}>
          <button
            onClick={emergencyStop}
            aria-label="Emergency stop"
            className={cn(
              "grid size-9 place-items-center rounded-md transition-colors",
              running ? "bg-err-soft text-err hover:bg-[color:var(--err)]/25" : "text-text-3 hover:bg-bg-3 hover:text-text-1",
            )}
          >
            <Octagon className="size-[1.05rem]" strokeWidth={1.75} aria-hidden />
          </button>
        </Tooltip>
        {item("settings", "Settings", Settings2, ",", undefined, "Settings")}
      </div>
    </nav>
  );
}
