/**
 * What ATLAS is doing right now, derived only from real application events: the live turn's tool
 * steps, pending approvals, voice capture and playback, running tasks and specialist missions.
 * Nothing here invents activity; with no event the state is IDLE.
 */
import { useEffect, useMemo, useState } from "react";
import { api } from "@/lib/bridge";
import { useAtlasQuery } from "@/lib/query";
import type { Approval, SpecialistMission, Task } from "@/lib/schemas";
import { type ToolActivity, type TurnState, useTurns } from "@/state/turns";
import { useVoice, voicePhase, type VoicePhase } from "@/state/voice";
import { type ActivityState, STATE_LABEL } from "./circuit";

export interface Activity {
  state: ActivityState;
  /** One line for people: what is happening. */
  detail: string;
  /** Which real event produced the state (shown on hover, for transparency). */
  source: string;
  /** Steps in the real plan, for the planning network (0 = unknown). */
  planSteps: number;
}

export interface ActivityInput {
  turns: TurnState[];
  voice: VoicePhase;
  approvals: Pick<Approval, "tool_id" | "preview">[];
  tasks: Pick<Task, "status" | "request" | "step_count">[];
  missions: Pick<SpecialistMission, "status" | "title" | "workflow" | "steps">[];
  /** ms since the last turn finished, with its outcome (for ERROR and INTERRUPTED). */
  lastOutcome?: { outcome: string; error?: string; ago: number };
}

const SEARCH = new Set(["web.search", "vault.search", "memory.search", "forge.search"]);
const READ = new Set(["files.read", "files.list", "forge.read_file", "forge.tree", "forge.git_status", "forge.git_diff", "forge.git_log", "tasks.status", "todo.list", "time.now"]);
const VERIFY = new Set(["forge.run_tests"]);
const ANALYSE = new Set(["sibling.consult"]);

/** The state a tool's activity stands for. */
export function toolState(toolId: string): ActivityState {
  if (SEARCH.has(toolId)) return "searching";
  if (READ.has(toolId)) return "reading";
  if (VERIFY.has(toolId)) return "verifying";
  if (ANALYSE.has(toolId)) return "analysing";
  return "executing";
}

const SPECIALIST_STATE: Record<string, ActivityState> = {
  planner: "planning",
  project_coordinator: "planning",
  researcher: "searching",
  document_analyst: "reading",
  data_analyst: "analysing",
  security_reviewer: "verifying",
  engineer: "analysing",
  writer: "analysing",
};

const LIVE: ToolActivity["status"][] = ["preparing", "pending", "running"];

export function deriveActivity(i: ActivityInput): Activity {
  const act = (state: ActivityState, detail: string, source: string, planSteps = 0): Activity => ({ state, detail, source, planSteps });

  if (i.voice === "error") return act("error", "Voice reported a problem", "voice: error");
  if (i.lastOutcome && i.lastOutcome.ago < 8000 && (i.lastOutcome.outcome === "failed" || i.lastOutcome.outcome === "error")) {
    return act("error", i.lastOutcome.error ? `The last turn failed: ${i.lastOutcome.error}` : "The last turn failed", "turn finished: failed");
  }
  if (i.voice === "interrupted") return act("interrupted", "Speech was interrupted", "voice: interrupted");
  if (i.lastOutcome && i.lastOutcome.ago < 4000 && i.lastOutcome.outcome === "cancelled") return act("interrupted", "The turn was stopped", "turn finished: cancelled");

  const waiting = i.turns.flatMap((t) => t.tools).find((t) => t.status === "awaiting_approval");
  if (i.approvals.length > 0 || waiting) {
    const a = i.approvals[0];
    const what = a ? `${a.preview.action} ${a.preview.target}`.trim() : waiting ? waiting.toolId : "an action";
    return act("approval", `Waiting for your approval: ${what}`, `${i.approvals.length || 1} pending approval${i.approvals.length === 1 ? "" : "s"}`);
  }
  if (i.voice === "listening") return act("listening", "Listening to you", "voice: microphone open");
  if (i.voice === "transcribing") return act("thinking", "Transcribing what you said", "voice: transcribing");
  if (i.voice === "speaking") return act("speaking", "Speaking the reply", "voice: playback");

  const running = i.turns.filter((t) => t.running);
  for (const t of running) {
    const live = [...t.tools].reverse().find((x) => LIVE.includes(x.status));
    if (live) {
      const s = toolState(live.toolId);
      return act(s, `${STATE_LABEL[s][0]}${STATE_LABEL[s].slice(1).toLowerCase()} · ${live.toolId}`, `tool ${live.toolId}: ${live.status}`);
    }
  }
  if (running.length > 0) return act("thinking", running[0]!.text ? "Writing the reply" : "Thinking", "a conversation turn is running");

  for (const m of i.missions) {
    if (m.status !== "running") continue;
    const step = m.steps.find((s) => s.status === "running");
    if (step?.awaiting_approval) return act("approval", `Waiting for your approval (${m.title})`, "specialist step awaiting approval");
    if (step) {
      const s = SPECIALIST_STATE[step.specialist_id] ?? "analysing";
      return act(s, `${m.title} · ${step.specialist_id.replace("_", " ")}`, `specialist mission step: ${step.specialist_id}`, m.workflow.length);
    }
  }
  for (const t of i.tasks) {
    if (t.status === "verifying") return act("verifying", `Verifying: ${t.request}`, "task status: verifying", t.step_count);
    if (t.status === "planning") return act("planning", `Planning: ${t.request}`, "task status: planning", t.step_count);
    if (t.status === "running") return act("executing", t.request, "task status: running", t.step_count);
  }
  return act("idle", "Ready", "no activity");
}

/**
 * The orb's simpler vocabulary. OFFLINE means ATLAS's offline mode is on (no network providers);
 * the orb also shows it by itself when the main window stops sending. Voice being off is not
 * "offline": ATLAS still works by text.
 */
export function orbPhase(a: Activity, offlineMode: boolean): "idle" | "listening" | "thinking" | "speaking" | "approval" | "offline" {
  if (a.state === "approval") return "approval";
  if (a.state === "listening") return "listening";
  if (a.state === "speaking") return "speaking";
  if (a.state === "idle" || a.state === "interrupted" || a.state === "error") return offlineMode ? "offline" : "idle";
  return "thinking";
}

/** Live activity for React: subscribes to the stores and the real queries. */
export function useActivity(opts: { withTasks?: boolean } = {}): Activity {
  const byConversation = useTurns((s) => s.byConversation);
  const voice = useVoice();
  const approvals = useAtlasQuery("approvals", api.pendingApprovals, ["approvals"]);
  const tasks = useAtlasQuery(opts.withTasks ? "workshop:tasks" : "workshop:no-tasks", () => (opts.withTasks ? api.tasks(null, 40) : Promise.resolve([])), ["tasks"]);
  const specialists = useAtlasQuery(opts.withTasks ? "specialists" : "workshop:no-specialists", () => (opts.withTasks ? api.specialistsOverview() : Promise.resolve(null)), ["specialists"]);
  // Re-derive time-based states (interrupted, recent failure) once they lapse.
  const [, tick] = useState(0);
  const turns = useMemo(() => Object.values(byConversation), [byConversation]);
  const finished = turns.find((t) => !t.running && t.outcome);
  const [finishedAt, setFinishedAt] = useState<{ key: string; at: number } | null>(null);
  const key = finished ? `${finished.revision}:${finished.outcome}` : "";
  useEffect(() => {
    if (!key) return;
    setFinishedAt({ key, at: performance.now() });
    const t = window.setTimeout(() => tick((n) => n + 1), 8100);
    return () => window.clearTimeout(t);
  }, [key]);
  const phase = voicePhase(voice);
  useEffect(() => {
    if (phase !== "interrupted") return;
    const t = window.setTimeout(() => tick((n) => n + 1), 800);
    return () => window.clearTimeout(t);
  }, [phase]);
  return deriveActivity({
    turns,
    voice: phase,
    approvals: approvals.data ?? [],
    tasks: tasks.data ?? [],
    missions: specialists.data?.missions ?? [],
    lastOutcome: finished && finishedAt?.key === key ? { outcome: finished.outcome!, error: finished.error, ago: performance.now() - finishedAt.at } : undefined,
  });
}
