import { AlertTriangle, CheckCircle2, CircleDashed, Clock3, Loader2, ShieldAlert, XCircle } from "lucide-react";
import type { ReactNode } from "react";
import { Button, Skeleton } from "@/components/ui/primitives";
import { api } from "@/lib/bridge";
import { cn, relativeTime } from "@/lib/format";
import { useAtlasQuery } from "@/lib/query";
import type { ProjectOverview, SpecialistMission, Task } from "@/lib/schemas";
import { useUi } from "@/state/ui";

const STEP_ICON: Record<string, ReactNode> = {
  succeeded: <CheckCircle2 className="size-4 text-ok" aria-hidden />,
  failed: <XCircle className="size-4 text-err" aria-hidden />,
  running: <Loader2 className="size-4 animate-spin text-accent" aria-hidden />,
  awaiting_approval: <ShieldAlert className="size-4 text-warn" aria-hidden />,
  uncertain: <AlertTriangle className="size-4 text-warn" aria-hidden />,
};
const STEP_TEXT: Record<string, string> = {
  succeeded: "done",
  failed: "failed",
  running: "running",
  awaiting_approval: "waiting for your approval",
  pending: "queued",
  uncertain: "outcome unknown",
  denied: "denied",
  rejected: "rejected",
  cancelled: "cancelled",
  expired: "expired",
};

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section>
      <h3 className="mb-2 font-mono text-[0.65rem] font-semibold uppercase tracking-[0.14em] text-text-3">{title}</h3>
      {children}
    </section>
  );
}

/**
 * The right-hand activity panel: the real current task and its steps, approvals waiting (decided
 * only in the existing approval card), uncertain outcomes from a restart, and recent events. It
 * reads the same task, approval, mission and project records as the rest of ATLAS; it has no task
 * engine of its own.
 */
export function ActivityPanel({ tasks, missions, overview }: { tasks: Task[] | undefined; missions: SpecialistMission[]; overview: ProjectOverview | null }) {
  const approvals = useAtlasQuery("approvals", api.pendingApprovals, ["approvals"]);
  const openTask = useUi((s) => s.openTask);
  const current = tasks?.find((t) => ["running", "awaiting_approval", "verifying", "planning", "ready", "created"].includes(t.status));
  const detail = useAtlasQuery(`workshop:task:${current?.id ?? "none"}`, () => (current ? api.taskDetail(current.id) : Promise.resolve(null)), ["tasks", "approvals"]);
  const toCheck = (tasks ?? []).filter((t) => t.status === "recoverable");
  const runningMission = missions.find((m) => m.status === "running");

  type Ev = { at: string; text: string; tone: "ok" | "err" | "warn" | "neutral" };
  const feed: Ev[] = [];
  for (const t of tasks ?? []) {
    if (!t.finished_at) continue;
    const tone = t.status === "completed" ? "ok" : t.status === "failed" ? "err" : t.status === "interrupted" || t.status === "recoverable" ? "warn" : "neutral";
    feed.push({ at: t.finished_at, text: `${t.status === "completed" ? "Finished" : t.status === "failed" ? "Failed" : t.status === "cancelled" ? "Cancelled" : "Interrupted"}: ${t.request}`, tone });
  }
  for (const m of missions) if (m.finished_at) feed.push({ at: m.finished_at, text: `Specialists ${m.status}: ${m.title}`, tone: m.status === "completed" ? "ok" : m.status === "failed" ? "err" : "warn" });
  for (const a of overview?.activity ?? []) feed.push({ at: a.at, text: `${a.action.replace("_", " ")}${a.detail ? `: ${a.detail}` : ""}`, tone: "neutral" });
  feed.sort((a, b) => b.at.localeCompare(a.at));

  return (
    <aside className="hidden w-72 shrink-0 flex-col xl:w-[21rem] lg:flex gap-5 overflow-y-auto border-l border-line-1 bg-[rgb(7_12_23/0.7)] p-4" aria-label="Activity">
      <Section title="Now">
        {tasks === undefined ? (
          <Skeleton className="h-28" />
        ) : current ? (
          <div className="rounded-lg border border-line-2 bg-bg-2 p-3">
            <button className="text-left text-[0.85rem] font-semibold text-text-1 hover:underline" onClick={() => openTask(current.id)}>
              {current.request}
            </button>
            <p className="mt-0.5 text-xs text-text-3">
              Task · {current.status.replace("_", " ")} · started {relativeTime(current.created_at)}
            </p>
            <ul className="mt-2.5 space-y-1.5">
              {(detail.data?.steps ?? []).map((s) => (
                <li key={s.id} className="flex items-center gap-2 text-[0.8rem] text-text-2">
                  {STEP_ICON[s.status] ?? <CircleDashed className="size-4 text-text-3" aria-hidden />}
                  <span className="font-mono text-xs">{s.tool_id}</span>
                  <span className="text-text-3">· {STEP_TEXT[s.status] ?? s.status}</span>
                </li>
              ))}
              {detail.data && detail.data.steps.length === 0 && <li className="text-xs text-text-3">No tool steps yet.</li>}
            </ul>
          </div>
        ) : runningMission ? (
          <div className="rounded-lg border border-line-2 bg-bg-2 p-3">
            <p className="text-[0.85rem] font-semibold">{runningMission.title}</p>
            <p className="mt-0.5 text-xs text-text-3">Specialist mission · {runningMission.workflow.join(" → ").replaceAll("_", " ")}</p>
          </div>
        ) : (
          <p className="rounded-lg border border-dashed border-line-2 px-3 py-4 text-center text-xs text-text-3">Nothing is running. Ask ATLAS in the Companion or start a specialist mission.</p>
        )}
      </Section>

      {(approvals.data?.length ?? 0) > 0 && (
        <div className="rounded-lg border border-[color:var(--warn)]/35 bg-warn-soft p-3" data-testid="workshop-approval">
          <p className="font-mono text-[0.7rem] font-semibold tracking-[0.08em] text-warn">WAITING FOR YOUR APPROVAL</p>
          {approvals.data!.slice(0, 2).map((a) => (
            <p key={a.id} className="mt-1.5 text-[0.8rem] leading-snug text-text-1">
              {a.preview.action} <b className="font-semibold">{a.preview.target}</b>
            </p>
          ))}
          <p className="mt-2 text-xs text-text-2">Decide in the approval card (bottom right): it shows exactly what will run. Gestures and the Workshop never approve anything.</p>
          <Button size="sm" className="mt-2" onClick={() => openTask(approvals.data![0]!.task_id)}>
            Open in Mission Control
          </Button>
        </div>
      )}

      {toCheck.length > 0 && (
        <div className="rounded-lg border border-[color:var(--warn)]/25 p-3 text-xs text-text-2">
          <p className="font-mono text-[0.68rem] font-semibold tracking-[0.08em] text-warn">NEEDS A CHECK</p>
          <p className="mt-1">
            {toCheck.length} task{toCheck.length === 1 ? "" : "s"} stopped by a restart with an outcome nobody has confirmed. Atlas does not count {toCheck.length === 1 ? "it" : "them"} as done.
          </p>
          <Button size="sm" className="mt-2" onClick={() => openTask(toCheck[0]!.id)}>
            Check in Mission Control
          </Button>
        </div>
      )}

      <Section title="Recent">
        {feed.length === 0 ? (
          <p className="text-xs text-text-3">No recent activity.</p>
        ) : (
          <ul className="space-y-2">
            {feed.slice(0, 9).map((e, i) => (
              <li key={i} className="grid grid-cols-[0.5rem_1fr_auto] items-baseline gap-2 text-xs text-text-2">
                <i className={cn("size-1.5 rounded-full", e.tone === "ok" ? "bg-ok" : e.tone === "err" ? "bg-err" : e.tone === "warn" ? "bg-warn" : "bg-line-3")} />
                <span className="line-clamp-2">{e.text}</span>
                <time className="flex items-center gap-1 font-mono text-[0.65rem] text-text-3" dateTime={e.at}>
                  <Clock3 className="size-3" aria-hidden />
                  {relativeTime(e.at)}
                </time>
              </li>
            ))}
          </ul>
        )}
      </Section>
    </aside>
  );
}
