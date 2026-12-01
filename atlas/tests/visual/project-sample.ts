/** Sample project records for visual QA (fictional). Parsed with the app's real schemas before use. */
import { ProjectOverviewSchema, ProjectSchema, ProjectSummarySchema } from "@/lib/schemas";

const t = (d: number) => new Date(Date.UTC(2026, 10, 30) - d * 86400000).toISOString();
const item = (id: string, kind: string, title: string, over: Record<string, unknown> = {}) => ({
  id, project_id: "p1", kind, title, body: "", status: "open", due_date: null, source: "user", created_at: t(5), updated_at: t(1), closed_at: null, overdue: false, ...over,
});
const project = {
  id: "p1", name: "Rocket-sim public release", description: "", instructions: "Audience: students. Use SI units.", archived: false,
  brief: "Rocket-sim is a small two-stage trajectory model. This project turns it into something other people can install and trust: a tested Windows installer, a user guide and a gallery of example flights.",
  created_at: t(20), updated_at: t(0), conversation_count: 6, memory_count: 3,
};
export const sampleProject = ProjectSchema.parse(project);
export const sampleOverview = ProjectOverviewSchema.parse({
  project,
  goals: [item("g1", "goal", "People can install and run it without Python")],
  requirements: [item("r1", "requirement", "Results match the validated model within 1 %"), item("r2", "requirement", "Runs on Windows 10 and 11")],
  milestones: [
    item("m1", "milestone", "Model reviewed and documented", { status: "done", due_date: "2026-11-20", closed_at: t(9) }),
    item("m2", "milestone", "Installer passes a clean-machine test", { due_date: "2026-12-04" }),
    item("m3", "milestone", "Public release", { due_date: "2026-12-18" }),
  ],
  decisions: [
    item("d1", "decision", "Package with PyInstaller and Inno Setup", { body: "One installer, no Python needed on the user's machine." }),
    item("d2", "decision", "Docs as a static site on GitHub Pages", { source: "atlas" }),
    item("d3", "decision", "Ship a web version first", { status: "dropped", closed_at: t(6) }),
  ],
  notes: [item("n1", "note", "Example flights: suborbital hop, two-stage to 100 km, failed staging")],
  blockers: [item("b1", "blocker", "No code-signing certificate yet", { body: "Windows SmartScreen will warn until it is signed." })],
  references: [item("f1", "reference", "US Standard Atmosphere 1976 tables")],
  tasks: [
    { id: "t1", title: "Write the installation section of the guide", status: "open", priority: "high", due_date: "2026-11-28", overdue: true },
    { id: "t2", title: "Package the installer", status: "in_progress", priority: "normal", due_date: "2026-12-02", overdue: false },
    { id: "t3", title: "Pick three example flights", status: "open", priority: "normal", due_date: null, overdue: false },
    { id: "t4", title: "Review the trajectory model", status: "done", priority: "normal", due_date: null, overdue: false },
  ],
  orbit_sessions: [{ id: "s1", title: "Rocket-sim public release", updated_at: t(0), workflow_state: "awaiting_approval" }],
  vault_documents: 4,
  progress: { milestones_done: 1, milestones_total: 3, tasks_done: 1, tasks_total: 4 },
  next_action: { text: "Resolve the blocker: No code-signing certificate yet", reason: "Open blockers stop progress, so they come first.", kind: "blocker", ref_id: "b1" },
  activity: [
    { item_id: "d2", action: "added", actor: "atlas", detail: "decision: Docs as a static site on GitHub Pages", at: t(0) },
    { item_id: "b1", action: "added", actor: "user", detail: "blocker: No code-signing certificate yet", at: t(1) },
    { item_id: "d3", action: "status", actor: "user", detail: "open → dropped", at: t(6) },
    { item_id: "m1", action: "status", actor: "user", detail: "open → done", at: t(9) },
  ],
});
export const sampleSummary = ProjectSummarySchema.parse({
  id: "p1", name: project.name, updated_at: t(0), progress: sampleOverview.progress, open_blockers: 1, overdue: 1, next_action: sampleOverview.next_action,
});
