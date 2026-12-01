import {
  AlertTriangle,
  ArrowLeft,
  Check,
  CircleDot,
  Flag,
  Gavel,
  Lightbulb,
  Link2,
  ListChecks,
  MessageSquarePlus,
  NotebookPen,
  Plus,
  RotateCcw,
  Satellite,
  Sparkles,
  Target,
  Trash2,
  X,
} from "lucide-react";
import { useEffect, useState, type ReactNode } from "react";
import { toast } from "sonner";
import { newConversation } from "@/app/CommandPalette";
import { Badge, Button, EmptyState, ErrorNote, IconButton, Input, Panel, Skeleton, Textarea } from "@/components/ui/primitives";
import { api, AtlasError } from "@/lib/bridge";
import { cn, relativeTime } from "@/lib/format";
import { useAtlasQuery } from "@/lib/query";
import type { ProjectItem, ProjectItemKind, ProjectOverview } from "@/lib/schemas";
import { useUi } from "@/state/ui";

const err = (e: unknown) => toast.error(e instanceof AtlasError ? e.message : String(e));

/** How each kind of record is presented. "close" is the verb for status done; "drop" for dropped. */
export const KIND_UI: Record<ProjectItemKind, { label: string; plural: string; icon: typeof Flag; placeholder: string; close: string; drop: string; dated?: boolean; tone: string }> = {
  milestone: { label: "Milestone", plural: "Milestones", icon: Flag, placeholder: "e.g. Prototype driving on its own", close: "Reached", drop: "Drop", dated: true, tone: "text-accent" },
  decision: { label: "Decision", plural: "Decisions", icon: Gavel, placeholder: "e.g. Use a Raspberry Pi 5 for the controller", close: "Done", drop: "Superseded", tone: "text-accent" },
  blocker: { label: "Blocker", plural: "Blockers", icon: AlertTriangle, placeholder: "What is stopping progress?", close: "Resolved", drop: "Drop", tone: "text-warn" },
  goal: { label: "Goal", plural: "Goals", icon: Target, placeholder: "What should this project achieve?", close: "Met", drop: "Abandon", tone: "text-accent" },
  requirement: { label: "Requirement", plural: "Requirements", icon: ListChecks, placeholder: "e.g. Runs two hours on one charge", close: "Met", drop: "Drop", tone: "text-text-2" },
  note: { label: "Note", plural: "Notes", icon: NotebookPen, placeholder: "Anything worth keeping with the project", close: "Done", drop: "Archive", tone: "text-text-2" },
  reference: { label: "Reference", plural: "References", icon: Link2, placeholder: "A link, document or source", close: "Done", drop: "Archive", tone: "text-text-2" },
};

function AddRecord({ projectId, kind, onDone }: { projectId: string; kind: ProjectItemKind; onDone?: () => void }) {
  const ui = KIND_UI[kind];
  const [title, setTitle] = useState("");
  const [body, setBody] = useState("");
  const [due, setDue] = useState("");
  const [more, setMore] = useState(false);
  const [busy, setBusy] = useState(false);
  const add = async () => {
    if (!title.trim()) return;
    setBusy(true);
    try {
      await api.projectItemAdd(projectId, kind, title.trim(), body.trim(), ui.dated && due ? due : null);
      setTitle("");
      setBody("");
      setDue("");
      setMore(false);
      onDone?.();
    } catch (e) {
      err(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <form
      className="mt-2 space-y-2"
      onSubmit={(e) => {
        e.preventDefault();
        void add();
      }}
    >
      <div className="flex gap-2">
        <Input aria-label={`New ${ui.label.toLowerCase()}`} value={title} maxLength={200} placeholder={ui.placeholder} onChange={(e) => setTitle(e.target.value)} className="h-8 text-sm" />
        {ui.dated && <Input aria-label="Due date" type="date" value={due} onChange={(e) => setDue(e.target.value)} className="h-8 w-[9.5rem] text-sm" />}
        <Button type="submit" size="sm" variant="subtle" loading={busy} disabled={!title.trim()} icon={<Plus className="size-3.5" aria-hidden />}>Add</Button>
      </div>
      {more ? (
        <Textarea aria-label="Details" value={body} maxLength={4000} rows={2} placeholder="Details (optional)" onChange={(e) => setBody(e.target.value)} className="text-sm" />
      ) : (
        title.trim() && <button type="button" className="text-xs text-text-3 hover:text-text-1" onClick={() => setMore(true)}>+ details</button>
      )}
    </form>
  );
}

function RecordRow({ it }: { it: ProjectItem }) {
  const ui = KIND_UI[it.kind];
  const open = it.status === "open";
  const set = (status: ProjectItem["status"]) => api.projectItemUpdate(it.id, { status }).catch(err);
  return (
    <li className={cn("group flex items-start gap-2 rounded-md px-2 py-1.5 hover:bg-bg-1", !open && "opacity-60")}>
      <ui.icon className={cn("mt-0.5 size-3.5 shrink-0", open ? ui.tone : "text-text-3")} aria-hidden />
      <div className="min-w-0 flex-1">
        <p className={cn("text-sm", !open && "line-through decoration-text-3")}>{it.title}</p>
        {it.body && <p className="mt-0.5 whitespace-pre-wrap text-xs text-text-3">{it.body}</p>}
        <div className="mt-0.5 flex flex-wrap items-center gap-1.5 text-[11px] text-text-3">
          {it.due_date && <span className={cn(it.overdue && "font-medium text-err")}>{it.overdue ? "Overdue · " : "Due "}{it.due_date}</span>}
          {it.source === "atlas" && <Badge tone="accent">saved by Atlas</Badge>}
          {!open && <span>{it.status === "done" ? ui.close.toLowerCase() : it.kind === "decision" ? "superseded" : "dropped"}{it.closed_at ? ` ${relativeTime(it.closed_at)}` : ""}</span>}
        </div>
      </div>
      <div className="flex shrink-0 gap-0.5 opacity-0 transition group-hover:opacity-100 group-focus-within:opacity-100">
        {open ? (
          <>
            <IconButton size="sm" variant="ghost" label={`${ui.close}: ${it.title}`} icon={<Check className="size-3.5" />} onClick={() => void set("done")} />
            <IconButton size="sm" variant="ghost" label={`${ui.drop}: ${it.title}`} icon={<X className="size-3.5" />} onClick={() => void set("dropped")} />
          </>
        ) : (
          <IconButton size="sm" variant="ghost" label={`Reopen: ${it.title}`} icon={<RotateCcw className="size-3.5" />} onClick={() => void set("open")} />
        )}
        <IconButton size="sm" variant="ghost" label={`Delete: ${it.title}`} icon={<Trash2 className="size-3.5" />} onClick={() => void api.projectItemDelete(it.id).catch(err)} />
      </div>
    </li>
  );
}

function RecordSection({ projectId, kind, items, empty, action }: { projectId: string; kind: ProjectItemKind; items: ProjectItem[]; empty: string; action?: ReactNode }) {
  const ui = KIND_UI[kind];
  const [showClosed, setShowClosed] = useState(false);
  const open = items.filter((i) => i.status === "open");
  const closed = items.filter((i) => i.status !== "open");
  // A reached milestone counts as progress, so it stays visible.
  const visible = kind === "milestone" ? items.filter((i) => i.status !== "dropped" || showClosed) : showClosed ? items : open;
  const hidden = kind === "milestone" ? items.filter((i) => i.status === "dropped").length : closed.length;
  return (
    <Panel className="p-4" aria-label={ui.plural}>
      <div className="flex items-center gap-2">
        <ui.icon className={cn("size-4", ui.tone)} aria-hidden />
        <h3 className="text-sm font-semibold">{ui.plural}</h3>
        <span className="text-xs text-text-3">{open.length} open</span>
        <div className="ml-auto flex items-center gap-2">
          {action}
          {hidden > 0 && (
            <button className="text-xs text-text-3 hover:text-text-1" onClick={() => setShowClosed((v) => !v)}>
              {showClosed ? "Hide closed" : `Show ${hidden} closed`}
            </button>
          )}
        </div>
      </div>
      {visible.length ? <ul className="mt-2 space-y-0.5">{visible.map((it) => <RecordRow key={it.id} it={it} />)}</ul> : <p className="mt-2 text-xs text-text-3">{empty}</p>}
      <AddRecord projectId={projectId} kind={kind} />
    </Panel>
  );
}

function Brief({ ov }: { ov: ProjectOverview }) {
  const p = ov.project;
  const [edit, setEdit] = useState(false);
  const [text, setText] = useState(p.brief);
  const [busy, setBusy] = useState(false);
  useEffect(() => setText(p.brief), [p.brief]);
  const save = async () => {
    setBusy(true);
    try {
      await api.projectSetBrief(p.id, text);
      setEdit(false);
    } catch (e) {
      err(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Panel className="p-5" aria-label="Project brief">
      <div className="flex items-center gap-2">
        <Lightbulb className="size-4 text-accent" aria-hidden />
        <h3 className="text-sm font-semibold">Brief</h3>
        {!edit && <Button size="sm" variant="ghost" className="ml-auto" onClick={() => setEdit(true)}>{p.brief ? "Edit" : "Write the brief"}</Button>}
      </div>
      {edit ? (
        <div className="mt-2 space-y-2">
          <Textarea aria-label="Project brief" value={text} maxLength={4000} rows={5} autoFocus onChange={(e) => setText(e.target.value)} placeholder="What is this project, who is it for, and what does done look like?" />
          <div className="flex justify-end gap-2">
            <Button size="sm" variant="ghost" onClick={() => (setEdit(false), setText(p.brief))}>Cancel</Button>
            <Button size="sm" variant="primary" loading={busy} onClick={save}>Save brief</Button>
          </div>
        </div>
      ) : p.brief ? (
        <p className="mt-2 whitespace-pre-wrap text-sm leading-relaxed text-text-2">{p.brief}</p>
      ) : (
        <p className="mt-2 text-sm text-text-3">{p.description || "No brief yet. A few sentences here help Atlas pick up the project where you left it."}</p>
      )}
    </Panel>
  );
}

function Meter({ label, done, total }: { label: string; done: number; total: number }) {
  const pct = total ? Math.round((done / total) * 100) : 0;
  return (
    <div className="min-w-0 flex-1">
      <div className="flex items-baseline justify-between text-xs"><span className="text-text-2">{label}</span><span className="tabular-nums text-text-3">{done}/{total}</span></div>
      <div className="mt-1 h-1.5 overflow-hidden rounded-full bg-bg-2" role="progressbar" aria-label={label} aria-valuemin={0} aria-valuemax={total} aria-valuenow={done}>
        <div className="h-full rounded-full bg-accent transition-[width]" style={{ width: `${pct}%` }} />
      </div>
    </div>
  );
}

function NextStep({ ov }: { ov: ProjectOverview }) {
  const n = ov.next_action;
  return (
    <Panel className="relative overflow-hidden border-accent/30 p-5" aria-label="Suggested next step">
      <div className="pointer-events-none absolute -right-10 -top-10 size-40 rounded-full bg-accent/10 blur-2xl" aria-hidden />
      <p className="flex items-center gap-1.5 text-[11px] font-medium uppercase tracking-wider text-accent"><Sparkles className="size-3.5" aria-hidden /> Suggested next step</p>
      <p className="mt-2 text-base font-semibold leading-snug">{n.text}</p>
      <p className="mt-1 text-xs text-text-3">{n.reason} <span className="text-text-3/80">· Worked out from your records, not by a model.</span></p>
      <div className="mt-4 flex gap-4">
        <Meter label="Milestones reached" done={ov.progress.milestones_done} total={ov.progress.milestones_total} />
        <Meter label="Tasks done" done={ov.progress.tasks_done} total={ov.progress.tasks_total} />
      </div>
    </Panel>
  );
}

function Tasks({ ov }: { ov: ProjectOverview }) {
  const [line, setLine] = useState("");
  const add = async () => {
    if (!line.trim()) return;
    try {
      await api.todoQuickAdd(line.trim(), ov.project.id);
      setLine("");
    } catch (e) {
      err(e);
    }
  };
  const open = ov.tasks.filter((t) => t.status !== "done");
  const done = ov.tasks.filter((t) => t.status === "done");
  return (
    <Panel className="p-4" aria-label="Project tasks">
      <div className="flex items-center gap-2">
        <CircleDot className="size-4 text-accent" aria-hidden />
        <h3 className="text-sm font-semibold">Tasks</h3>
        <span className="text-xs text-text-3">{open.length} open · in your task list</span>
      </div>
      {ov.tasks.length ? (
        <ul className="mt-2 space-y-0.5">
          {[...open, ...done.slice(0, 5)].map((t) => (
            <li key={t.id} className="flex items-center gap-2 rounded-md px-2 py-1 hover:bg-bg-1">
              <input
                type="checkbox"
                aria-label={`Done: ${t.title}`}
                checked={t.status === "done"}
                onChange={(e) => void api.todoSetStatus(t.id, e.target.checked ? "done" : "open").catch(err)}
                className="size-3.5 accent-[var(--color-accent)]"
              />
              <span className={cn("min-w-0 flex-1 truncate text-sm", t.status === "done" && "text-text-3 line-through")}>{t.title}</span>
              {(t.priority === "high" || t.priority === "urgent") && t.status !== "done" && <Badge tone="warn">{t.priority}</Badge>}
              {t.due_date && t.status !== "done" && <span className={cn("text-[11px]", t.overdue ? "font-medium text-err" : "text-text-3")}>{t.overdue ? "overdue · " : ""}{t.due_date}</span>}
            </li>
          ))}
        </ul>
      ) : (
        <p className="mt-2 text-xs text-text-3">No tasks in this project yet.</p>
      )}
      <form className="mt-2 flex gap-2" onSubmit={(e) => (e.preventDefault(), void add())}>
        <Input aria-label="New task" value={line} placeholder="Add a task, e.g. “order wheels by Friday”" onChange={(e) => setLine(e.target.value)} className="h-8 text-sm" />
        <Button type="submit" size="sm" variant="subtle" disabled={!line.trim()} icon={<Plus className="size-3.5" aria-hidden />}>Add</Button>
      </form>
    </Panel>
  );
}

const ACTION_WORD: Record<string, string> = { added: "added", edited: "edited", status: "changed", deleted: "deleted", brief: "updated the brief" };

function Activity({ ov }: { ov: ProjectOverview }) {
  return (
    <Panel className="p-4" aria-label="Project activity">
      <h3 className="text-sm font-semibold">Activity</h3>
      {ov.activity.length ? (
        <ol className="mt-2 space-y-2 border-l border-line-2 pl-3">
          {ov.activity.slice(0, 15).map((a, i) => (
            <li key={i} className="text-xs">
              <span className="text-text-2">{a.actor === "atlas" ? "Atlas" : "You"} {ACTION_WORD[a.action] ?? a.action}</span>
              {a.action !== "brief" && <span className="text-text-3"> · {a.detail}</span>}
              <div className="text-[11px] text-text-3">{relativeTime(a.at)}</div>
            </li>
          ))}
        </ol>
      ) : (
        <p className="mt-2 text-xs text-text-3">Changes to the brief and records appear here.</p>
      )}
    </Panel>
  );
}

function OrbitLinks({ ov }: { ov: ProjectOverview }) {
  const navigate = useUi((s) => s.navigate);
  const [busy, setBusy] = useState(false);
  const open = (id: string) => {
    try {
      localStorage.setItem("orbit.session", id);
    } catch {
      /* storage unavailable: ORBIT opens its latest session */
    }
    navigate("orbit");
  };
  const start = async () => {
    setBusy(true);
    try {
      let autonomy = "approval_first";
      try {
        autonomy = localStorage.getItem("orbit.autonomy") ?? autonomy;
      } catch {
        /* default */
      }
      const s = await api.orbitCreate(ov.project.name, autonomy, ov.project.id);
      open(s.id);
    } catch (e) {
      err(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Panel className="p-4" aria-label="ORBIT sessions">
      <div className="flex items-center gap-2">
        <Satellite className="size-4 text-accent" aria-hidden />
        <h3 className="text-sm font-semibold">ORBIT</h3>
        <Button size="sm" variant="ghost" className="ml-auto" loading={busy} disabled={ov.project.archived} onClick={start}>New session</Button>
      </div>
      {ov.orbit_sessions.length ? (
        <ul className="mt-2 space-y-1">
          {ov.orbit_sessions.map((s) => (
            <li key={s.id}>
              <button className="flex w-full items-center gap-2 rounded-md px-2 py-1 text-left text-sm hover:bg-bg-1" onClick={() => open(s.id)}>
                <span className="min-w-0 flex-1 truncate">{s.title}</span>
                {s.workflow_state && <Badge>{s.workflow_state.replace(/_/g, " ")}</Badge>}
                <span className="text-[11px] text-text-3">{relativeTime(s.updated_at)}</span>
              </button>
            </li>
          ))}
        </ul>
      ) : (
        <p className="mt-2 text-xs text-text-3">Plan this project with Atlas in ORBIT. Sessions started here carry the project&apos;s records.</p>
      )}
    </Panel>
  );
}

export function ProjectWorkspace({ id, onBack }: { id: string; onBack: () => void }) {
  const ov = useAtlasQuery(`project-overview-${id}`, () => api.projectOverview(id), ["projects", "todos", "conversations"]);
  if (ov.error && !ov.data) {
    return (
      <div className="px-8 py-6">
        <Button variant="ghost" icon={<ArrowLeft className="size-4" aria-hidden />} onClick={onBack}>All projects</Button>
        <div className="mt-4"><ErrorNote message={ov.error.message} onRetry={ov.reload} /></div>
      </div>
    );
  }
  if (!ov.data) {
    return (
      <div className="grid gap-4 px-8 py-6 lg:grid-cols-3">
        <Skeleton className="h-40 lg:col-span-2" />
        <Skeleton className="h-40" />
      </div>
    );
  }
  const o = ov.data;
  const p = o.project;
  const nothingYet = !p.brief && !o.goals.length && !o.milestones.length && !o.decisions.length && !o.tasks.length;
  return (
    <div className="h-full overflow-y-auto">
      <header className="border-b border-line-1 px-8 pb-5 pt-6">
        <button className="flex items-center gap-1.5 text-xs text-text-3 hover:text-text-1" onClick={onBack}><ArrowLeft className="size-3.5" aria-hidden /> All projects</button>
        <div className="mt-2 flex flex-wrap items-end gap-3">
          <div className="min-w-0 flex-1">
            <h1 className="text-2xl font-semibold tracking-tight">{p.name} {p.archived && <Badge>archived</Badge>}</h1>
            <p className="mt-1 text-xs text-text-3">
              {p.conversation_count} conversations · {p.memory_count} memories · {o.vault_documents} Vault documents · updated {relativeTime(p.updated_at)}
            </p>
          </div>
          <Button variant="primary" icon={<MessageSquarePlus className="size-4" aria-hidden />} disabled={p.archived} onClick={() => newConversation(p.id)}>Talk about this project</Button>
        </div>
      </header>
      <div className="grid gap-4 px-8 py-6 xl:grid-cols-[minmax(0,1fr)_22rem]">
        <div className="min-w-0 space-y-4">
          {nothingYet && (
            <EmptyState
              icon={<Sparkles className="size-5" aria-hidden />}
              title="Give this project a shape"
              body="Write a brief, set a goal or a first milestone and add a few tasks. Atlas reads these records in every conversation in this project, so you can pick up where you left off."
            />
          )}
          <div className="grid gap-4 lg:grid-cols-2">
            <Brief ov={o} />
            <NextStep ov={o} />
          </div>
          {o.blockers.some((b) => b.status === "open") && <RecordSection projectId={p.id} kind="blocker" items={o.blockers} empty="" />}
          <div className="grid gap-4 lg:grid-cols-2">
            <RecordSection projectId={p.id} kind="milestone" items={o.milestones} empty="No milestones yet. Milestones with dates show up in the next-step suggestion." />
            <Tasks ov={o} />
          </div>
          <RecordSection projectId={p.id} kind="decision" items={o.decisions} empty="Decisions you record here are treated as settled in every conversation about this project, until you change them." />
          <div className="grid gap-4 lg:grid-cols-2">
            <RecordSection projectId={p.id} kind="goal" items={o.goals} empty="No goals yet." />
            <RecordSection projectId={p.id} kind="requirement" items={o.requirements} empty="No requirements yet." />
          </div>
        </div>
        <aside className="space-y-4">
          {!o.blockers.some((b) => b.status === "open") && <RecordSection projectId={p.id} kind="blocker" items={o.blockers} empty="Nothing blocking. Record a blocker and it becomes the suggested next step." />}
          <OrbitLinks ov={o} />
          <RecordSection projectId={p.id} kind="note" items={o.notes} empty="No notes yet." />
          <RecordSection projectId={p.id} kind="reference" items={o.references} empty="No references yet." />
          <Activity ov={o} />
        </aside>
      </div>
    </div>
  );
}
