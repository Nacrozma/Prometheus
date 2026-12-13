import { TooltipProvider } from "@radix-ui/react-tooltip";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { Step, Task, TaskDetail } from "@/lib/schemas";

const detail = vi.fn();
const reconcileStep = vi.fn().mockResolvedValue({ checks: [] });
const resolveStep = vi.fn().mockResolvedValue({ checks: [] });
const retryStep = vi.fn().mockResolvedValue({});
const dismissTask = vi.fn().mockResolvedValue(undefined);

const task: Task = {
  id: "t1", conversation_id: null, request: "write the note", status: "recoverable", summary: null,
  error: "Atlas was closed while an action was running; check it before doing anything else", verification: null,
  created_at: new Date().toISOString(), updated_at: new Date().toISOString(), finished_at: null, step_count: 2,
};
const step = (o: Partial<Step>): Step => ({
  id: "s1", task_id: "t1", seq: 1, tool_id: "files.create", input: { path: "notes/plan.md" }, permission: "local_write", status: "uncertain", output: null,
  error: "Atlas was closed while this action was running, so whether it took effect is not known. It was not run again.", approval_id: null, duration_ms: null,
  started_at: new Date().toISOString(), finished_at: new Date().toISOString(), recovery: null, ...o,
});
const check = (o: Record<string, unknown>) => ({
  conclusion: "not_applied", summary: "No trace of Create a file was found in the workspace folder configured now.", method: "Looked for Workspace / notes/plan.md.",
  observed: { exists: false }, tool_id: "files.create", retry_allowed: false, checked_at: new Date().toISOString(), ...o,
});

vi.mock("@/lib/bridge", () => ({
  AtlasError: class AtlasError extends Error {},
  api: {
    tasks: () => Promise.resolve([task]),
    missions: () => Promise.resolve([]),
    taskDetail: () => detail(),
    tools: () => Promise.resolve([
      { id: "files.create", permission: "local_write", network: false },
      { id: "test.echo", permission: "read_only", network: false },
    ]),
    reconcileStep: (id: string) => reconcileStep(id),
    resolveStep: (id: string, d: string) => resolveStep(id, d),
    retryStep: (id: string) => retryStep(id),
    dismissTask: (id: string) => dismissTask(id),
    cancelTask: vi.fn(),
  },
}));
vi.mock("@/lib/events", () => ({ onChange: () => () => {} }));
vi.mock("@/app/Rail", () => ({ emergencyStop: vi.fn() }));
vi.mock("@/features/siblings/avatar/PrometheusAvatar", () => ({ PrometheusAvatar: () => null }));

const { MissionControlPage } = await import("@/features/mission-control/MissionControl");
const show = () => render(<TooltipProvider><MissionControlPage /></TooltipProvider>);
const withSteps = (steps: Step[], status: Task["status"] = "recoverable"): TaskDetail => ({ task: { ...task, status }, steps, approvals: [] });

describe("Mission Control: actions a restart left uncertain", () => {
  beforeEach(() => {
    for (const f of [detail, reconcileStep, resolveStep, retryStep, dismissTask]) f.mockClear();
  });

  it("explains the uncertain action, offers only a read-only check first, and cannot be dismissed", async () => {
    detail.mockResolvedValue(withSteps([step({})]));
    show();
    expect(await screen.findByText(/whether it took effect is not known\. Nothing was run again/)).toBeTruthy();
    expect(screen.getByText("outcome unknown")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Dismiss" })).toBeNull();
    expect(screen.queryByRole("button", { name: "It happened" })).toBeNull();
    expect(screen.queryByRole("button", { name: /Run this read-only step again/ })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Check what happened" }));
    await waitFor(() => expect(reconcileStep).toHaveBeenCalledWith("s1"));
    expect(retryStep).not.toHaveBeenCalled();
  });

  it("shows the evidence, then records the owner's decision; a write is never offered a re-run", async () => {
    detail.mockResolvedValue(withSteps([step({ recovery: { checks: [check({})], decision: null } })]));
    show();
    expect(await screen.findByText(/No trace of Create a file was found/)).toBeTruthy();
    expect(screen.getByText(/How Atlas checked: Looked for Workspace/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: /Run this read-only step again/ })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "It did not happen" }));
    await waitFor(() => expect(resolveStep).toHaveBeenCalledWith("s1", "did_not_happen"));
    expect(retryStep).not.toHaveBeenCalled();
  });

  it("offers a re-run only for a checked read-only, offline step", async () => {
    detail.mockResolvedValue(withSteps([step({ tool_id: "test.echo", permission: "read_only", recovery: { checks: [check({ conclusion: "no_side_effects", summary: "Echo only reads.", tool_id: "test.echo", retry_allowed: true })], decision: null } })]));
    show();
    fireEvent.click(await screen.findByRole("button", { name: /Run this read-only step again/ }));
    await waitFor(() => expect(retryStep).toHaveBeenCalledWith("s1"));
  });

  it("shows the recorded decision and allows dismissal once nothing is uncertain", async () => {
    const decided = { checks: [check({})], decision: { decision: "did_not_happen" as const, by: "user", at: new Date().toISOString() } };
    detail.mockResolvedValue(withSteps([step({ status: "resolved_not_done", recovery: decided })], "interrupted"));
    show();
    expect(await screen.findByText("did not happen (your decision)")).toBeTruthy();
    fireEvent.click(screen.getByText("files.create"));
    expect(screen.getByText("It did not happen", { selector: "strong" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Check again" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Dismiss" }));
    await waitFor(() => expect(dismissTask).toHaveBeenCalledWith("t1"));
  });
});
