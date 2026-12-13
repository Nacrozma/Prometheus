/**
 * Visual QA harness: the real Mission Control page showing a task a restart left `recoverable`, with
 * the Tauri IPC answered from fixed sample records (parsed by the app's real schemas). Scenes:
 * ?scene=unchecked | checked | decided. Nothing here ships in the app.
 */
import "@/styles/globals.css";
import * as Tooltip from "@radix-ui/react-tooltip";
import { createRoot } from "react-dom/client";
import { MissionControlPage } from "@/features/mission-control/MissionControl";

declare global {
  interface Window {
    __TAURI_INTERNALS__: unknown;
  }
}
const scene = new URLSearchParams(location.search).get("scene") ?? "unchecked";
const ago = (min: number) => new Date(Date.now() - min * 60_000).toISOString();
const check = {
  conclusion: "not_applied",
  summary:
    "No trace of Create a file was found in the workspace folder configured now, so it most likely did not take effect. If you changed the workspace folder since, look there too. It will not be run again automatically; ask Atlas again if you still want it.",
  method: "Looked for Workspace / notes/trip-plan.md and compared its content with the exact content this action was to write (SHA-256 of the action).",
  observed: { path: "notes/trip-plan.md", exists: false },
  tool_id: "files.create",
  retry_allowed: false,
  checked_at: ago(1),
};
const decided = scene === "decided";
const task = {
  id: "t1",
  conversation_id: "c1",
  request: "Save the trip plan as a note and send Sam the summary",
  status: decided ? "interrupted" : "recoverable",
  summary: null,
  error: decided
    ? "Atlas was closed while an action was running; you checked it and recorded what happened"
    : "Atlas was closed while an action was running; check it before doing anything else",
  verification: null,
  created_at: ago(140),
  updated_at: ago(2),
  finished_at: decided ? ago(0) : null,
  step_count: 3,
};
const steps = [
  { id: "s1", task_id: "t1", seq: 1, tool_id: "files.read", input: { path: "notes/ideas.md" }, permission: "read_only", status: "succeeded", output: { bytes: 812 }, error: null, approval_id: null, duration_ms: 4, started_at: ago(140), finished_at: ago(140), recovery: null },
  {
    id: "s2", task_id: "t1", seq: 2, tool_id: "files.create", input: { path: "notes/trip-plan.md", content: "Day 1: canals…" }, permission: "local_write",
    status: decided ? "resolved_not_done" : "uncertain", output: null,
    error: "Atlas was closed while this action was running, so whether it took effect is not known. It was not run again.",
    approval_id: "a1", duration_ms: null, started_at: ago(139), finished_at: ago(120),
    recovery: scene === "unchecked" ? null : { checks: [check], decision: decided ? { decision: "did_not_happen", by: "user", at: ago(0) } : null },
  },
  { id: "s3", task_id: "t1", seq: 3, tool_id: "email.send", input: { to: "sam" }, permission: "consequential", status: "cancelled", output: null, error: "did not run: Atlas was closed before this action started", approval_id: null, duration_ms: null, started_at: ago(139), finished_at: ago(120), recovery: null },
];
const others = [
  { ...task, id: "t2", request: "Summarise this week's meeting notes", status: "completed", error: null, finished_at: ago(300), step_count: 2 },
  { ...task, id: "t3", request: "Find the cheapest train to Bruges", status: "interrupted", error: "Atlas was closed while this task was in progress", step_count: 1 },
];
let cb = 0;
window.__TAURI_INTERNALS__ = {
  transformCallback: () => ++cb,
  invoke: async (cmd: string, args: { id?: string }) => {
    if (cmd === "tasks_list") return [task, ...others];
    if (cmd === "task_detail") return args?.id === "t1" ? { task, steps, approvals: [] } : { task: others.find((t) => t.id === args?.id), steps: [], approvals: [] };
    if (cmd === "missions_list") return [];
    if (cmd === "tools_list") return [];
    return null;
  },
};
createRoot(document.getElementById("root")!).render(
  <Tooltip.Provider>
    <div className="h-full bg-bg-1 text-text-1">
      <MissionControlPage />
    </div>
  </Tooltip.Provider>,
);
