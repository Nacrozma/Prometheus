import { ChevronRight, CircleDot, Folder, FolderOpen, Hand, LayoutGrid, Maximize, Minus, Plus, Tags, Undo2 } from "lucide-react";
import { lazy, Suspense, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { toast } from "sonner";
import { Button, EmptyState, Skeleton } from "@/components/ui/primitives";
import { Dialog } from "@/components/ui/dialog";
import { api, AtlasError } from "@/lib/bridge";
import { cn } from "@/lib/format";
import { useAtlasQuery } from "@/lib/query";
import type { CardPlacement, WorkshopLayout } from "@/lib/schemas";
import { useUi } from "@/state/ui";
import { ActivityPanel } from "./ActivityPanel";
import { useActivity } from "./activity";
import { arrange, bounds, type CardData, freeSlot, pinnedCard, projectCards, workspaceCards } from "./cards";
import { STATE_LABEL, stateColour } from "./circuit";
import type { ModelHandle } from "./ModelViewer";
import { CardPreview } from "./Preview";
import { type CanvasController, SpatialCanvas } from "./SpatialCanvas";
import { useWorkshop } from "./store";
import { Visualizer } from "./Visualizer";

const HandTracking = lazy(() => import("./hands/HandTracking").then((m) => ({ default: m.HandTracking })));

/** The view that shows every visible card (and the core) in the canvas. */
function fitViewport(cards: CardPlacement[]) {
  const b = bounds(cards);
  const el = document.querySelector<HTMLElement>("[data-testid=workshop-canvas]");
  const w = el?.clientWidth ?? 800;
  const h = el?.clientHeight ?? 600;
  const z = Math.min(1.2, Math.max(0.3, Math.min(w / (b.w + 80), h / (b.h + 80))));
  return { x: b.x + b.w / 2, y: b.y + b.h / 2, zoom: Math.round(z * 100) / 100 };
}

const xy = ({ x, y }: { x: number; y: number }) => ({ x, y });

const emptyLayout = (scope: string): WorkshopLayout => ({ scope, cards: [], viewport: { x: 0, y: 0, zoom: 1 }, updated_at: null });

/**
 * The Spatial AI Workshop: real projects and workspace files as cards around the ATLAS core, with
 * the live activity of the real task, approval and voice systems. Presentation only: it reads
 * through the existing commands and stores where cards sit; nothing here can change a file,
 * decide an approval or run a tool.
 */
export function WorkshopPage() {
  const settings = useAtlasQuery("settings", api.settings, ["settings"]);
  const projects = useAtlasQuery("projects", () => api.projects(false), ["projects"]);
  const { scope, setScope, layouts, setLayout } = useWorkshop();
  const projectId = scope.startsWith("project:") ? scope.slice(8) : null;
  const overview = useAtlasQuery(`workshop:ov:${projectId}`, () => (projectId ? api.projectOverview(projectId) : Promise.resolve(null)), ["projects", "todos"]);
  const ws = settings.data?.workspace_dir;
  const listing = useAtlasQuery(`workshop:ws:${ws}`, () => (ws ? api.browseWorkspace(".") : Promise.resolve(null)), ["settings", "tasks"]);
  const specialists = useAtlasQuery("specialists", api.specialistsOverview, ["specialists"]);
  const tasks = useAtlasQuery("workshop:tasks", () => api.tasks(null, 40), ["tasks"]);
  const activity = useActivity({ withTasks: true });
  const cfg = settings.data?.workshop;
  const canvas = useRef<CanvasController>(null);
  const model = useRef<ModelHandle | null>(null);
  const [preview, setPreview] = useState<CardData | null>(null);
  const [adding, setAdding] = useState(false);
  const [tracking, setTracking] = useState(false);
  const [hover, setHover] = useState<string | null>(null);
  const openSettings = useUi((s) => s.openSettings);

  // An archived or deleted project falls back to the workspace.
  useEffect(() => {
    if (projectId && projects.data && !projects.data.some((p) => p.id === projectId)) setScope("workspace");
  }, [projectId, projects.data, setScope]);

  const missions = useMemo(() => (specialists.data?.missions ?? []).filter((m) => projectId && m.project_id === projectId), [specialists.data, projectId]);
  const layout = layouts[scope];

  const cards: CardData[] = useMemo(() => {
    const base = projectId ? (overview.data ? projectCards(overview.data, missions) : []) : workspaceCards(listing.data);
    const have = new Set(base.map((c) => c.key));
    const pinned = (layout?.cards ?? []).filter((p) => p.pinned && !have.has(p.key)).map((p) => pinnedCard(p.key));
    return [...base, ...pinned];
  }, [projectId, overview.data, missions, listing.data, layout]);

  // Load the saved layout once per scope.
  useEffect(() => {
    if (layouts[scope]) return;
    let gone = false;
    api
      .workshopLayout(scope)
      .then((l) => !gone && setLayout(l))
      .catch(() => !gone && setLayout(emptyLayout(scope)));
    return () => {
      gone = true;
    };
  }, [scope, layouts, setLayout]);

  // Give new cards a place; saved places are kept.
  const placed = useMemo(() => (layout ? { ...layout, cards: arrange(cards, layout.cards) } : null), [layout, cards]);

  const saveTimer = useRef<number | undefined>(undefined);
  const update = useCallback(
    (l: WorkshopLayout) => {
      setLayout(l);
      window.clearTimeout(saveTimer.current);
      saveTimer.current = window.setTimeout(() => {
        api.workshopSaveLayout(l).catch((e: unknown) => toast.error(e instanceof AtlasError ? e.message : "The layout could not be saved"));
      }, 500);
    },
    [setLayout],
  );

  const aside = useCallback(
    (key: string) => {
      if (!placed) return;
      update({ ...placed, cards: placed.cards.map((p) => (p.key === key ? { ...p, hidden: true } : p)) });
      const title = cards.find((c) => c.key === key)?.title ?? "Card";
      toast(`Put aside: ${title}`, {
        description: "Only the card is hidden. The file or record is unchanged.",
        action: {
          label: "Undo",
          onClick: () => {
            const cur = useWorkshop.getState().layouts[scope];
            if (cur) update({ ...cur, cards: cur.cards.map((p) => (p.key === key ? { ...p, hidden: false } : p)) });
          },
        },
      });
    },
    [placed, update, cards, scope],
  );

  const zoomTo = (z: number) => placed && update({ ...placed, viewport: { ...placed.viewport, zoom: Math.min(2.5, Math.max(0.3, Math.round(z * 100) / 100)) } });
  const fit = () => placed && update({ ...placed, viewport: fitViewport(placed.cards) });

  // A canvas seen for the first time (nothing saved yet) starts fitted to its cards.
  const fitted = useRef(new Set<string>());
  useEffect(() => {
    if (!placed || fitted.current.has(scope)) return;
    if (placed.updated_at !== null) return void fitted.current.add(scope);
    if (placed.cards.length === 0) return; // cards still loading
    if (!document.querySelector("[data-testid=workshop-canvas]")) return;
    fitted.current.add(scope);
    setLayout({ ...placed, viewport: fitViewport(placed.cards) });
  }, [placed, scope, setLayout]);
  const rearrange = () => placed && update({ ...placed, cards: arrange(cards, placed.cards, { reset: true }), viewport: { x: 0, y: 0, zoom: placed.viewport.zoom } });
  const hiddenCount = placed?.cards.filter((p) => p.hidden && cards.some((c) => c.key === p.key)).length ?? 0;
  const [grouping, setGrouping] = useState<{ key: string; name: string } | null>(null);
  const groupSelected = () => {
    const key = canvas.current?.selected();
    if (!key || !placed) return void toast("Select a card first, then name its group.");
    setGrouping({ key, name: placed.cards.find((p) => p.key === key)?.group ?? "" });
  };
  const applyGroup = () => {
    if (!grouping || !placed) return;
    const name = grouping.name.trim().slice(0, 60);
    update({ ...placed, cards: placed.cards.map((p) => (p.key === grouping.key ? { ...p, group: name || null } : p)) });
    setGrouping(null);
  };
  const groupNames = [...new Set((placed?.cards ?? []).flatMap((p) => (p.group ? [p.group] : [])))];
  const setOrb = async (on: boolean) => {
    if (!settings.data) return;
    try {
      await api.updateSettings({ ...settings.data, workshop: { ...settings.data.workshop, orb_enabled: on } });
    } catch (e) {
      toast.error(e instanceof AtlasError ? e.message : String(e));
    }
  };
  const place = (entry: { path: string; kind: "file" | "dir" }) => {
    if (!placed) return;
    const key = `${entry.kind === "dir" ? "dir" : "file"}:${entry.path}`;
    const existing = placed.cards.find((p) => p.key === key);
    const cards2: CardPlacement[] = existing
      ? placed.cards.map((p) => (p.key === key ? { ...p, hidden: false, pinned: true } : p))
      : [...placed.cards, { key, ...xy(freeSlot("files", placed.cards)), scale: 1, group: null, hidden: false, pinned: true }];
    update({ ...placed, cards: cards2 });
    toast(`Placed on the canvas: ${entry.path}`, { description: "The file stays where it is." });
  };

  const c = stateColour(activity.state);
  const colour = `rgb(${c[0]} ${c[1]} ${c[2]})`;
  const project = projects.data?.find((p) => p.id === projectId);
  const ov = overview.data;

  return (
    <div className="flex h-full min-h-0 flex-col" data-testid="workshop">
      <header className="flex h-[3.75rem] shrink-0 items-center gap-3 border-b border-line-1 px-4">
        <div className="shrink-0 whitespace-nowrap">
          <p className="hidden font-mono text-[0.65rem] font-semibold uppercase tracking-[0.16em] text-accent xl:block">Spatial AI Workshop</p>
          <h1 className="font-display text-[1.05rem] font-semibold leading-tight">Workshop</h1>
        </div>
        <label className="sr-only" htmlFor="workshop-scope">
          Canvas
        </label>
        <select
          id="workshop-scope"
          value={scope}
          onChange={(e) => setScope(e.target.value)}
          className="h-9 min-w-0 max-w-[10rem] rounded-md xl:max-w-[13rem] border border-line-2 bg-bg-2 px-3 text-sm text-text-1"
        >
          <option value="workspace">Workspace folder</option>
          {(projects.data ?? []).map((p) => (
            <option key={p.id} value={`project:${p.id}`}>
              {p.name}
            </option>
          ))}
        </select>
        <span
          className="inline-flex h-7 min-w-0 shrink items-center gap-2 whitespace-nowrap rounded-full xl:shrink-0 border px-3 font-mono text-[0.68rem] font-semibold tracking-[0.12em]"
          style={{ color: colour, borderColor: `rgb(${c[0]} ${c[1]} ${c[2]} / 0.35)`, background: `rgb(${c[0]} ${c[1]} ${c[2]} / 0.08)` }}
          title={`From: ${activity.source}`}
          data-testid="workshop-state"
          aria-live="polite"
        >
          <span className="size-1.5 shrink-0 rounded-full" style={{ background: colour }} aria-hidden />
          <span className="truncate">{STATE_LABEL[activity.state]}</span>
        </span>
        <div className="min-w-0 flex-1" />
        <Button size="sm" icon={<Plus className="size-3.5" aria-hidden />} onClick={() => setAdding(true)} disabled={!ws} aria-label="Add from workspace" title="Place workspace files on this canvas">
          <span className="hidden xl:inline">Add from workspace</span>
        </Button>
        <Button size="sm" icon={<LayoutGrid className="size-3.5" aria-hidden />} onClick={rearrange} aria-label={"Arrange"} title={"Arrange the cards again (groups and put-aside cards are kept)"}>
          <span className="hidden 2xl:inline">Arrange</span>
        </Button>
        <Button size="sm" icon={<Tags className="size-3.5" aria-hidden />} onClick={groupSelected} aria-label={"Group"} title={"Group the selected card"}>
          <span className="hidden 2xl:inline">Group</span>
        </Button>
        <div className="flex h-7 items-center overflow-hidden rounded-sm border border-line-2 font-mono text-xs text-text-2">
          <button className="h-full px-2 hover:bg-bg-3" aria-label="Zoom out" onClick={() => zoomTo((placed?.viewport.zoom ?? 1) / 1.15)}>
            <Minus className="size-3.5" aria-hidden />
          </button>
          <span className="border-x border-line-1 px-2" aria-live="polite">
            {Math.round((placed?.viewport.zoom ?? 1) * 100)}%
          </span>
          <button className="h-full px-2 hover:bg-bg-3" aria-label="Zoom in" onClick={() => zoomTo((placed?.viewport.zoom ?? 1) * 1.15)}>
            <Plus className="size-3.5" aria-hidden />
          </button>
          <button className="flex h-full items-center gap-1 border-l border-line-1 px-2 hover:bg-bg-3" onClick={fit}>
            <Maximize className="size-3.5" aria-hidden /> Fit
          </button>
        </div>
        {cfg?.hand_tracking.enabled ? (
          <Button size="sm" variant={tracking ? "subtle" : "secondary"} icon={<Hand className="size-3.5" aria-hidden />} onClick={() => setTracking((t) => !t)} aria-pressed={tracking} aria-label={tracking ? "Stop hand tracking (experimental)" : "Hand tracking (experimental)"} title={tracking ? "Stop hand tracking" : "Hand tracking (experimental)"}>
            <span className="hidden xl:inline">{tracking ? "Stop hand tracking" : "Hand tracking"}</span>
            <span className="hidden xl:inline rounded-xs border border-[color:var(--warn)]/40 px-1 font-mono text-[0.55rem] tracking-wider text-warn">EXPERIMENTAL</span>
          </Button>
        ) : (
          <Button size="sm" variant="ghost" icon={<Hand className="size-3.5" aria-hidden />} onClick={() => openSettings("workshop")} title="Hand tracking is off. Turn it on in Settings → Workshop." aria-label="Hand tracking: off">
            <span className="hidden xl:inline">Hand tracking: off</span>
          </Button>
        )}
        <Button size="sm" variant={cfg?.orb_enabled ? "subtle" : "secondary"} icon={<CircleDot className="size-3.5" aria-hidden />} onClick={() => void setOrb(!cfg?.orb_enabled)} aria-pressed={!!cfg?.orb_enabled} aria-label="Orb" title="Floating orb">
          <span className="hidden lg:inline">Orb</span>
        </Button>
      </header>

      <div className="flex min-h-0 flex-1">
        <aside className="hidden w-72 shrink-0 flex-col gap-5 overflow-y-auto border-r xl:flex border-line-1 bg-[rgb(7_12_23/0.7)] p-4" aria-label="Projects">
          <section>
            <h2 className="mb-2 font-mono text-[0.65rem] font-semibold uppercase tracking-[0.14em] text-text-3">Projects</h2>
            {projects.data === undefined ? (
              <Skeleton className="h-24" />
            ) : (
              <ul className="space-y-1">
                <li>
                  <button className={cn("w-full rounded-lg border px-3 py-2 text-left", scope === "workspace" ? "border-line-2 bg-bg-3" : "border-transparent hover:bg-bg-2")} onClick={() => setScope("workspace")}>
                    <span className="flex items-center gap-2 text-[0.85rem] font-semibold">
                      <FolderOpen className="size-3.5 text-accent" aria-hidden /> Workspace folder
                    </span>
                    <span className="mt-0.5 block truncate text-xs text-text-3">{ws ?? "Not chosen yet"}</span>
                  </button>
                </li>
                {projects.data.map((p) => (
                  <li key={p.id}>
                    <button className={cn("w-full rounded-lg border px-3 py-2 text-left", scope === `project:${p.id}` ? "border-line-2 bg-bg-3" : "border-transparent hover:bg-bg-2")} onClick={() => setScope(`project:${p.id}`)}>
                      <span className="block truncate text-[0.85rem] font-semibold">{p.name}</span>
                      <span className="mt-0.5 block truncate text-xs text-text-3">{p.description || "No description"}</span>
                    </button>
                  </li>
                ))}
                {projects.data.length === 0 && <li className="px-3 py-2 text-xs text-text-3">No projects yet. Create one in Projects to give its records a canvas.</li>}
              </ul>
            )}
          </section>
          {project && ov && (
            <>
              <section>
                <h2 className="mb-2 font-mono text-[0.65rem] font-semibold uppercase tracking-[0.14em] text-text-3">Brief</h2>
                <p className="text-[0.8rem] leading-relaxed text-text-2">{ov.project.brief || "No brief yet. Write one in Projects so ATLAS knows what “done” means."}</p>
              </section>
              <section>
                <h2 className="mb-2 font-mono text-[0.65rem] font-semibold uppercase tracking-[0.14em] text-text-3">Records</h2>
                <dl className="grid grid-cols-2 gap-1.5 text-xs">
                  {(
                    [
                      ["Goals", ov.goals.length],
                      ["Requirements", ov.requirements.length],
                      ["Milestones", `${ov.progress.milestones_done}/${ov.progress.milestones_total}`],
                      ["Decisions", ov.decisions.length],
                      ["Blockers", ov.blockers.filter((b) => b.status === "open").length],
                      ["Tasks", `${ov.progress.tasks_done}/${ov.progress.tasks_total}`],
                    ] as const
                  ).map(([k, v]) => (
                    <div key={k} className="flex justify-between rounded-md border border-line-1 bg-bg-2 px-2.5 py-2">
                      <dt className="text-text-2">{k}</dt>
                      <dd className={cn("font-mono font-semibold", k === "Blockers" && v !== 0 ? "text-warn" : "text-text-1")}>{v}</dd>
                    </div>
                  ))}
                </dl>
              </section>
              {ov.next_action.kind !== "none" && (
                <section className="rounded-lg border border-line-2 bg-accent-softer p-3 text-[0.8rem] leading-snug">
                  {ov.next_action.text}
                  <span className="mt-1.5 block text-[0.7rem] text-text-3">Suggested from your records · {ov.next_action.reason}</span>
                </section>
              )}
            </>
          )}
          {hiddenCount > 0 && placed && (
            <Button size="sm" variant="ghost" icon={<Undo2 className="size-3.5" aria-hidden />} onClick={() => update({ ...placed, cards: placed.cards.map((p) => ({ ...p, hidden: false })) })}>
              Bring back {hiddenCount} card{hiddenCount === 1 ? "" : "s"} put aside
            </Button>
          )}
        </aside>

        <main className="relative min-w-0 flex-1 overflow-hidden bg-[radial-gradient(900px_600px_at_50%_46%,rgb(20_40_80/0.35),transparent_70%)] bg-bg-0" aria-label="Spatial canvas">
          <Visualizer state={activity.state} planSteps={activity.planSteps} intensity={cfg?.intensity ?? "full"} />
          <div className="pointer-events-none absolute left-1/2 top-[calc(50%+4.6rem)] z-[1] -translate-x-1/2 text-center">
            <p className="font-mono text-xs font-semibold tracking-[0.22em]" style={{ color: colour }}>
              {STATE_LABEL[activity.state]}
            </p>
            <p className="mt-1.5 max-w-[20rem] text-xs text-text-2">{activity.detail}</p>
          </div>
          {!ws && !projectId ? (
            <div className="absolute inset-x-0 bottom-16 z-[2] mx-auto max-w-md">
              <EmptyState
                icon={<FolderOpen className="size-5" aria-hidden />}
                title="Choose a workspace folder"
                body="The Workshop shows the files in your workspace folder, and your projects' records. Atlas only reads inside the folder you choose."
                action={<Button onClick={() => useUi.getState().navigate("files")}>Open Files</Button>}
              />
            </div>
          ) : placed ? (
            <SpatialCanvas ref={canvas} cards={cards} layout={placed} onLayout={update} onOpen={setPreview} onAside={aside} hover={hover} />
          ) : (
            <Skeleton className="absolute inset-10 opacity-40" />
          )}
          {projectId && ov && cards.length === 0 && (
            <p className="absolute inset-x-0 bottom-16 z-[2] mx-auto max-w-sm rounded-md border border-line-2 bg-bg-2 px-4 py-3 text-center text-xs text-text-2">
              This project has no records yet. Add goals, requirements or milestones in Projects, or place workspace files here.
            </p>
          )}
          <div className="pointer-events-none absolute inset-x-4 bottom-3.5 z-[2] flex items-end justify-between gap-3 text-[0.7rem] text-text-3">
            <div className="flex shrink-0 items-center gap-3.5 rounded-md border border-line-1 bg-[rgb(7_12_23/0.8)] px-3 py-1.5">
              <span className="flex items-center gap-1.5">
                <i className="h-0.5 w-4 bg-[#94a3b8]" /> Ambient (decoration)
              </span>
              <span className="flex items-center gap-1.5">
                <i className="h-0.5 w-4 bg-accent" /> Live activity
              </span>
            </div>
            <p className="min-w-0 truncate rounded-md border border-line-1 bg-[rgb(7_12_23/0.8)] px-3 py-1.5" title="Drag to move · Enter opens · Delete puts aside · cards never move files">
              Drag to move · Enter opens · Delete puts aside · cards never move files
            </p>
          </div>
          {hiddenCount > 0 && placed && (
            <button
              className="absolute left-4 top-3.5 z-[3] flex items-center gap-1.5 rounded-md border border-line-2 bg-bg-2 px-2.5 py-1.5 text-xs text-text-2 hover:text-text-1 xl:hidden"
              onClick={() => update({ ...placed, cards: placed.cards.map((p) => ({ ...p, hidden: false })) })}
            >
              <Undo2 className="size-3.5" aria-hidden /> Bring back {hiddenCount} put aside
            </button>
          )}
          {tracking && cfg && (
            <Suspense fallback={null}>
              <HandTracking settings={cfg.hand_tracking} canvas={canvas} model={model} previewOpen={preview?.kind === "model"} onHover={setHover} onStop={() => setTracking(false)} />
            </Suspense>
          )}
        </main>

        <ActivityPanel tasks={tasks.data} missions={missions} overview={ov ?? null} />
      </div>

      <CardPreview card={preview} onClose={() => setPreview(null)} modelRef={model} />
      <Dialog
        open={!!grouping}
        onOpenChange={(o) => !o && setGrouping(null)}
        title="Group card"
        description="Cards with the same group name are framed together. Leave empty to take the card out of its group."
        footer={
          <div className="flex justify-end gap-2">
            <Button onClick={() => setGrouping(null)}>Cancel</Button>
            <Button variant="primary" onClick={applyGroup}>
              Save
            </Button>
          </div>
        }
      >
        <label className="text-xs text-text-2" htmlFor="workshop-group">
          Group name
        </label>
        <input
          id="workshop-group"
          list="workshop-groups"
          autoFocus
          maxLength={60}
          value={grouping?.name ?? ""}
          onChange={(e) => setGrouping((g) => (g ? { ...g, name: e.target.value } : g))}
          onKeyDown={(e) => e.key === "Enter" && applyGroup()}
          className="mt-1 h-9 w-full rounded-md border border-line-2 bg-bg-1 px-3 text-sm"
        />
        <datalist id="workshop-groups">
          {groupNames.map((g) => (
            <option key={g} value={g} />
          ))}
        </datalist>
      </Dialog>
      <AddFromWorkspace open={adding} onClose={() => setAdding(false)} onPlace={place} />
    </div>
  );
}

function AddFromWorkspace({ open, onClose, onPlace }: { open: boolean; onClose: () => void; onPlace: (e: { path: string; kind: "file" | "dir" }) => void }) {
  const [path, setPath] = useState(".");
  const listing = useAtlasQuery(`workshop:add:${open}:${path}`, () => (open ? api.browseWorkspace(path) : Promise.resolve(null)), []);
  const crumbs = path === "." ? [] : path.split("/");
  return (
    <Dialog open={open} onOpenChange={(o) => !o && onClose()} title="Add from workspace" description="Place workspace files on this canvas. The files are not moved or copied." width="max-w-xl">
      <nav aria-label="Folder path" className="mb-2 flex flex-wrap items-center gap-1 text-xs">
        <button className="rounded-xs px-1 text-accent-strong hover:underline" onClick={() => setPath(".")}>
          Workspace
        </button>
        {crumbs.map((c, i) => (
          <span key={i} className="flex items-center gap-1">
            <ChevronRight className="size-3 text-text-3" aria-hidden />
            <button className="rounded-xs px-1 hover:underline" onClick={() => setPath(crumbs.slice(0, i + 1).join("/"))}>
              {c}
            </button>
          </span>
        ))}
      </nav>
      <ul className="max-h-80 overflow-y-auto rounded-md border border-line-1">
        {(listing.data?.entries ?? []).map((e) => (
          <li key={e.path} className="flex items-center gap-2 border-b border-line-1 px-3 py-1.5 text-sm last:border-0">
            {e.kind === "dir" ? (
              <button className="flex-1 truncate text-left hover:underline" onClick={() => setPath(e.path)}>
                <Folder className="mr-1.5 inline size-3.5 text-accent" aria-hidden />
                {e.name}
              </button>
            ) : (
              <span className="flex-1 truncate">{e.name}</span>
            )}
            <Button size="sm" onClick={() => onPlace({ path: e.path, kind: e.kind })}>
              Place
            </Button>
          </li>
        ))}
        {listing.data && listing.data.entries.length === 0 && <li className="px-3 py-6 text-center text-xs text-text-3">This folder is empty.</li>}
      </ul>
    </Dialog>
  );
}
