/**
 * Typed bridge to the trusted core. The UI never handles secrets beyond passing a newly typed
 * key once to `setProviderKey`; nothing here can read a stored key back.
 */
import { Channel, invoke } from "@tauri-apps/api/core";
import { z } from "zod";
import * as S from "./schemas";

export class AtlasError extends Error {
  constructor(
    public code: string,
    message: string,
  ) {
    super(message);
    this.name = "AtlasError";
  }
}

export function isTauri(): boolean {
  return typeof window !== "undefined" && "__TAURI_INTERNALS__" in window;
}

function toAtlasError(e: unknown): AtlasError {
  const parsed = S.AppErrorSchema.safeParse(e);
  if (parsed.success) return new AtlasError(parsed.data.code, parsed.data.message);
  if (e instanceof Error) return new AtlasError("internal", e.message);
  return new AtlasError("internal", typeof e === "string" ? e : "Unexpected error");
}

async function call<T extends z.ZodType>(cmd: string, args: Record<string, unknown>, schema: T): Promise<z.infer<T>> {
  let raw: unknown;
  try {
    raw = await invoke(cmd, args);
  } catch (e) {
    throw toAtlasError(e);
  }
  const parsed = schema.safeParse(raw);
  if (!parsed.success) {
    console.error(`[atlas] ${cmd} returned an unexpected shape`, parsed.error.issues);
    throw new AtlasError("contract", `Atlas received an unexpected response from "${cmd}".`);
  }
  return parsed.data;
}

const Void = z.null();

/** A command whose response is raw bytes (tauri::ipc::Response), not JSON. */
async function binary(cmd: string, args: Record<string, unknown>): Promise<ArrayBuffer> {
  try {
    const out = await invoke<ArrayBuffer | number[]>(cmd, args);
    return out instanceof ArrayBuffer ? out : new Uint8Array(out).buffer;
  } catch (e) {
    throw toAtlasError(e);
  }
}
const Opt = <T extends z.ZodType>(t: T) => t.nullable();

export const api = {
  appInfo: () => call("app_info", {}, S.AppInfoSchema),
  diagnostics: () => call("diagnostics", {}, z.record(z.string(), z.unknown())),
  recentErrors: (limit = 30) => call("recent_errors", { limit }, z.array(S.AuditEventSchema)),
  openExternal: (url: string) => call("open_external", { url }, Void),
  saveTextViaDialog: (suggestedName: string, extension: "json" | "md" | "txt" | "csv", content: string) =>
    call("save_text_via_dialog", { suggestedName, extension, content }, Opt(z.string())),

  todos: (filter: S.TodoFilter) => call("todos_list", { filter }, z.array(S.TodoSchema)),
  todoDetail: (id: string) => call("todo_detail", { id }, S.TodoDetailSchema),
  todoCreate: (task: { title: string; parent_id?: string | null; project_id?: string | null }) => call("todo_create", { task }, S.TodoSchema),
  todoQuickAdd: (line: string, projectId: string | null = null) => call("todo_quick_add", { line, projectId }, S.TodoSchema),
  todoQuickPreview: (line: string) => call("todo_quick_preview", { line }, S.QuickPreviewSchema),
  todoUpdate: (id: string, patch: S.TodoPatch) => call("todo_update", { id, patch }, S.TodoSchema),
  todoSetStatus: (id: string, status: S.Todo["status"]) => call("todo_set_status", { id, status }, S.TodoSchema),
  todoPostpone: (id: string, days: number) => call("todo_postpone", { id, days }, S.TodoSchema),
  todoDelete: (id: string) => call("todo_delete", { id }, z.number()),
  todoOverview: () => call("todo_overview", {}, S.TodoOverviewSchema),
  todoSnooze: (id: string, minutes: number) => call("todo_snooze", { id, minutes }, S.TodoSchema),
  scheduleJobs: (limit = 100) => call("schedule_jobs", { limit }, S.ScheduleSchema),
  commandCenter: () => call("command_center", {}, S.CommandCenterSchema),
  focusStatus: () => call("focus_status", {}, S.FocusStatusSchema),
  focusStart: (minutes: number, todoId: string | null, label: string) => call("focus_start", { minutes, todoId, label }, S.FocusSessionSchema),
  focusStop: () => call("focus_stop", {}, S.FocusSessionSchema.nullable()),
  recap: () => call("recap_get", {}, S.RecapSchema.nullable()),
  recapDismiss: () => call("recap_dismiss", {}, z.null()),
  vaultPickFiles: () => call("vault_pick_files", {}, z.array(S.VaultCandidateSchema)),
  vaultImport: (paths: string[], projectId: string | null) => call("vault_import", { paths, projectId }, z.array(S.VaultImportResultSchema)),
  vaultList: (library: S.VaultLibrary = { kind: "all" }) => call("vault_list", { filter: { library } }, S.VaultListSchema),
  vaultSearch: (query: string, library: S.VaultLibrary, kinds: string[] = [], documentId: string | null = null) =>
    call("vault_search", { query, library, kinds, documentId, limit: 40 }, z.array(S.VaultHitSchema)),
  vaultReader: (id: string) => call("vault_reader", { id }, S.VaultReaderSchema),
  vaultReindex: (id: string) => call("vault_reindex", { id }, S.VaultDocumentSchema),
  vaultCancel: (id: string) => call("vault_cancel", { id }, z.boolean()),
  vaultMove: (id: string, projectId: string | null) => call("vault_move", { id, projectId }, S.VaultDocumentSchema),
  vaultRemove: (id: string) => call("vault_remove", { id }, S.VaultDocumentSchema),
  vaultCheckChanges: () => call("vault_check_changes", {}, z.number()),
  vaultConversationSources: (conversationId: string) => call("vault_conversation_sources", { conversationId }, z.record(z.string(), z.array(S.VaultSourceSchema))),

  desktopStatus: () => call("desktop_status", {}, S.DesktopStatusSchema),
  notifications: (limit = 50) => call("notifications_list", { limit }, S.NotificationListSchema),
  notificationsMarkRead: (opts: { id?: string; target?: string } = {}) => call("notifications_mark_read", { id: opts.id ?? null, target: opts.target ?? null }, Void),
  notificationsClear: () => call("notifications_clear", {}, Void),
  notificationTest: () => call("notification_test", {}, S.NotificationSchema),
  windowHide: () => call("window_hide", {}, Void),

  voiceStatus: () => call("voice_status", {}, S.VoiceStatusSchema),
  voiceInstall: (id: string, onProgress: (p: S.DownloadProgress) => void) => {
    const channel = new Channel<unknown>();
    channel.onmessage = (raw) => {
      const parsed = S.DownloadProgressSchema.safeParse(raw);
      if (parsed.success) onProgress(parsed.data);
    };
    return call("voice_install", { id, onProgress: channel }, S.VoiceStatusSchema);
  },
  // ---- Spatial Workshop: presentation state and read-only previews ----
  workshopLayout: (scope: string) => call("workshop_layout", { scope }, S.WorkshopLayoutSchema),
  workshopSaveLayout: (layout: S.WorkshopLayout) => call("workshop_layout_save", { layout }, S.WorkshopLayoutSchema),
  workshopAsset: async (path: string): Promise<ArrayBuffer> => binary("workshop_asset", { path }),
  workshopDocument: (path: string) => call("workshop_document", { path }, S.DocumentPreviewSchema),
  handModelStatus: () => call("workshop_hand_model_status", {}, S.HandModelStatusSchema),
  handModelInstall: (onProgress: (p: S.DownloadProgress) => void) => {
    const channel = new Channel<unknown>();
    channel.onmessage = (raw) => {
      const parsed = S.DownloadProgressSchema.safeParse(raw);
      if (parsed.success) onProgress(parsed.data);
    };
    return call("workshop_hand_model_install", { onProgress: channel }, S.HandModelStatusSchema);
  },
  handModelRemove: () => call("workshop_hand_model_remove", {}, S.HandModelStatusSchema),
  handModelBytes: async (): Promise<ArrayBuffer> => binary("workshop_hand_model_bytes", {}),
  // ---- the floating orb (a view; it relays state and can only open ATLAS or hide itself) ----
  orbSetState: (state: { phase: "idle" | "listening" | "thinking" | "speaking" | "approval" | "offline"; level: number; reduced_motion: boolean; calm: boolean }) =>
    call("orb_set_state", { state }, Void),
  orbOpenMain: () => call("orb_open_main", {}, Void),
  // ---- Presence: the core owns the voice lifecycle; the window asks before using the microphone ----
  presenceStatus: () => call("presence_status", {}, S.PresenceSnapshotSchema),
  /** Rejects (code "permission_denied" or "conflict") when the core refuses: then do not capture or send. */
  presenceEvent: (event: S.PresenceEvent) => call("presence_event", { event }, S.PresenceSnapshotSchema),
  presenceSetPrivate: (on: boolean) => call("presence_set_private", { on }, S.PresenceSnapshotSchema),
  presenceHistory: () => call("presence_history", {}, z.array(S.PresenceTransitionSchema)),
  orbHide: () => call("orb_hide", {}, Void),
  orbDragEnd: () => call("orb_drag_end", {}, Void),
  voiceInstallCancel: (id: string) => call("voice_install_cancel", { id }, z.boolean()),
  voiceRemove: (id: string) => call("voice_remove", { id }, S.VoiceStatusSchema),
  voiceVerify: (id: string) => call("voice_verify", { id }, z.array(z.string())),
  /** WAV bytes for playback. */
  voiceSynthesize: async (text: string, speed?: number): Promise<ArrayBuffer> => {
    try {
      const out = await invoke<ArrayBuffer | number[]>("voice_synthesize", { text, speed: speed ?? null });
      return out instanceof ArrayBuffer ? out : new Uint8Array(out).buffer;
    } catch (e) {
      throw toAtlasError(e);
    }
  },
  voiceStopSpeech: () => call("voice_stop_speech", {}, Void),
  /** Send a 16-bit PCM recording as raw bytes; it is transcribed in memory and discarded. */
  /** `afterWake`: the recording followed the wake word, so the core removes a leading "Atlas". */
  voiceTranscribe: async (pcm: Int16Array, sampleRate: number, afterWake = false) => {
    let raw: unknown;
    try {
      const headers: Record<string, string> = { "x-sample-rate": String(sampleRate) };
      if (afterWake) headers["x-after-wake"] = "1";
      raw = await invoke("voice_transcribe", new Uint8Array(pcm.buffer, pcm.byteOffset, pcm.byteLength), { headers });
    } catch (e) {
      throw toAtlasError(e);
    }
    const parsed = S.TranscriptSchema.safeParse(raw);
    if (!parsed.success) throw new AtlasError("contract", "Atlas received an unexpected transcription result.");
    return parsed.data;
  },
  voiceCancelTranscription: () => call("voice_cancel_transcription", {}, z.boolean()),
  wakeStatus: () => call("wake_status", {}, S.WakeStatusSchema),
  /** One block of 16 kHz audio for the wake-word spotter (analysed in memory by the core, then dropped). */
  wakeFeed: async (pcm: Int16Array) => {
    let raw: unknown;
    try {
      raw = await invoke("wake_feed", new Uint8Array(pcm.buffer, pcm.byteOffset, pcm.byteLength), { headers: { "x-sample-rate": "16000" } });
    } catch (e) {
      throw toAtlasError(e);
    }
    const parsed = S.WakeFeedSchema.safeParse(raw);
    if (!parsed.success) throw new AtlasError("contract", "Atlas received an unexpected wake-word result.");
    return parsed.data;
  },
  wakeOutcome: (request: boolean) => call("wake_outcome", { request }, Void),
  wakeResetStats: () => call("wake_reset_stats", {}, S.WakeStatusSchema),
  voiceBenchmark: () => call("voice_benchmark", {}, S.BenchmarkSchema),
  settings: () => call("settings_get", {}, S.SettingsSchema),
  updateSettings: (settings: S.Settings) => call("settings_update", { settings }, S.SettingsSchema),
  /** Record that the one-time introduction finished or was skipped (idempotent). */
  completeFirstLaunch: () => call("first_launch_complete", {}, S.SettingsSchema),
  pickWorkspace: () => call("workspace_pick", {}, Opt(S.SettingsSchema)),
  useDefaultWorkspace: () => call("workspace_use_default", {}, S.SettingsSchema),
  addSampleFile: () => call("workspace_add_sample", {}, z.string()),
  browseWorkspace: (path?: string) => call("workspace_browse", { path: path ?? null }, S.WorkspaceListingSchema),
  previewWorkspaceFile: (path: string) =>
    call(
      "workspace_preview",
      { path },
      z.object({
        path: z.string(),
        content: z.string().optional(),
        bytes: z.number().optional(),
        truncated: z.boolean().optional(),
        error: z.string().optional(),
        code: z.string().optional(),
      }),
    ),
  revealWorkspace: (path?: string) => call("workspace_reveal", { path: path ?? null }, Void),

  providerTemplates: () => call("provider_templates", {}, z.array(S.ProviderTemplateSchema)),
  providers: () => call("providers_list", {}, z.array(S.ProviderConfigSchema)),
  addProvider: (p: { kind: S.ProviderKind; label: string; baseUrl: string; defaultModel: string | null }) =>
    call("provider_add", { provider: p }, S.ProviderConfigSchema),
  updateProvider: (id: string, label: string, baseUrl: string, defaultModel: string | null, enabled: boolean) =>
    call("provider_update", { id, label, baseUrl, defaultModel, enabled }, S.ProviderConfigSchema),
  deleteProvider: (id: string) => call("provider_delete", { id }, Void),
  setProviderKey: (id: string, key: string) => call("provider_set_key", { id, key }, S.ProviderConfigSchema),
  clearProviderKey: (id: string) => call("provider_clear_key", { id }, S.ProviderConfigSchema),
  testProvider: (id: string) => call("provider_test", { id }, S.ProviderTestResultSchema),

  integrations: () => call("integrations_list", {}, z.array(S.IntegrationSchema)),
  setIntegrationKey: (id: string, key: string) => call("integration_set_key", { id, key }, S.IntegrationSchema),
  clearIntegrationKey: (id: string) => call("integration_clear_key", { id }, S.IntegrationSchema),
  setIntegrationEnabled: (id: string, enabled: boolean) =>
    call("integration_set_enabled", { id, enabled }, S.IntegrationSchema),
  testIntegration: (id: string) => call("integration_test", { id }, S.IntegrationSchema),
  tools: () => call("tools_list", {}, z.array(S.ToolInfoSchema)),
  setToolEnabled: (id: string, enabled: boolean) => call("tool_set_enabled", { id, enabled }, Void),

  conversations: (opts: { projectId?: string | null; includeArchived?: boolean; limit?: number; offset?: number } = {}) =>
    call(
      "conversations_list",
      {
        projectId: opts.projectId ?? null,
        includeArchived: opts.includeArchived ?? false,
        limit: opts.limit ?? 200,
        offset: opts.offset ?? 0,
      },
      z.array(S.ConversationSchema),
    ),
  createConversation: (projectId: string | null, title?: string) =>
    call("conversation_create", { projectId, title: title ?? null }, S.ConversationSchema),
  messages: (id: string) => call("conversation_messages", { id }, z.array(S.MessageSchema)),
  renameConversation: (id: string, title: string) => call("conversation_rename", { id, title }, Void),
  archiveConversation: (id: string, archived: boolean) => call("conversation_archive", { id, archived }, Void),
  moveConversation: (id: string, projectId: string | null) => call("conversation_move", { id, projectId }, Void),
  deleteConversation: (id: string) => call("conversation_delete", { id }, Void),
  searchConversations: (query: string) => call("conversations_search", { query }, z.array(S.SearchHitSchema)),
  exportConversation: (id: string) => call("conversation_export", { id }, Opt(z.string())),

  /** Stream a turn. `onEvent` receives validated events; malformed events are dropped and logged. */
  send: (
    params: { conversationId: string; text: string; providerId?: string | null; model?: string | null; budgetOverride?: boolean; regenerate?: boolean; orbitSessionId?: string | null },
    onEvent: (e: S.TurnEvent) => void,
  ) => {
    const channel = new Channel<unknown>();
    channel.onmessage = (raw) => {
      const parsed = S.TurnEventSchema.safeParse(raw);
      if (parsed.success) onEvent(parsed.data);
      else console.error("[atlas] malformed turn event", parsed.error.issues);
    };
    return call(
      "chat_send",
      {
        params: {
          conversationId: params.conversationId,
          text: params.text,
          providerId: params.providerId ?? null,
          model: params.model ?? null,
          budgetOverride: params.budgetOverride ?? false,
          regenerate: params.regenerate ?? false,
          orbitSessionId: params.orbitSessionId ?? null,
        },
        onEvent: channel,
      },
      S.TurnSummarySchema,
    );
  },
  cancel: (conversationId: string) => call("chat_cancel", { conversationId }, z.boolean()),

  // ORBIT: every action is checked by the core (atlas_core::orbit); the UI never writes a session.
  orbitSessions: () => call("orbit_sessions", {}, z.array(S.OrbitRowSchema)),
  orbitCreate: (title: string, autonomy: string, projectId: string | null = null) => call("orbit_create", { title, autonomy, projectId }, S.OrbitSessionSchema),
  orbitSetProject: (id: string, projectId: string | null) => call("orbit_set_project", { id, projectId }, S.OrbitSessionSchema),
  orbitGet: (id: string) => call("orbit_get", { id }, S.OrbitSessionSchema),
  orbitApply: (id: string, action: Record<string, unknown>) => call("orbit_apply", { id, action }, S.OrbitResultSchema),
  orbitPropose: (id: string) => call("orbit_propose", { id }, S.OrbitResultSchema),
  orbitRunTodo: (id: string, node: string) => call("orbit_run_todo", { id, node }, S.OrbitResultSchema),
  orbitDelete: (id: string) => call("orbit_delete", { id }, z.boolean()),

  pendingApprovals: () => call("approvals_pending", {}, z.array(S.ApprovalSchema)),
  decideApproval: (id: string, approve: boolean) => call("approval_decide", { id, approve }, Void),
  tasks: (status?: string | null, limit = 200) => call("tasks_list", { status: status ?? null, limit }, z.array(S.TaskSchema)),
  taskDetail: (id: string) => call("task_detail", { id }, S.TaskDetailSchema),
  cancelTask: (id: string) => call("task_cancel", { id }, z.boolean()),
  dismissTask: (id: string) => call("task_dismiss", { id }, Void),
  retryStep: (stepId: string) => call("task_retry_step", { stepId }, z.unknown()),
  /** Read-only check of a step whose outcome is uncertain after a restart; never runs it. */
  reconcileStep: (stepId: string) => call("task_reconcile_step", { stepId }, S.StepRecoverySchema),
  resolveStep: (stepId: string, decision: "happened" | "did_not_happen" | "unknown") =>
    call("task_resolve_step", { stepId, decision }, S.StepRecoverySchema),
  emergencyStop: () => call("emergency_stop", {}, z.number()),
  activeTurns: () =>
    call(
      "active_turns",
      {},
      z.array(z.object({ turn_id: z.string(), conversation_id: z.string(), started_at: z.string(), task_id: z.string().nullable() })),
    ),

  memories: (scope: "all" | "global" | string = "all") => call("memories_list", { scope }, z.array(S.MemorySchema)),
  createMemory: (m: { projectId: string | null; kind: S.MemoryKind; content: string; pinned?: boolean }) =>
    call("memory_create", { projectId: m.projectId, kind: m.kind, content: m.content, pinned: m.pinned ?? false }, S.MemorySchema),
  updateMemory: (
    id: string,
    patch: { content?: string; kind?: S.MemoryKind; pinned?: boolean; projectId?: string | null },
  ) => call("memory_update", { id, patch }, S.MemorySchema),
  deleteMemory: (id: string) => call("memory_delete", { id }, Void),
  confirmMemory: (id: string) => call("memory_confirm", { id }, S.MemorySchema),
  markMemoryOutdated: (id: string) => call("memory_mark_outdated", { id }, S.MemorySchema),
  restoreMemory: (id: string) => call("memory_restore", { id }, S.MemorySchema),
  replaceMemory: (id: string, content: string) => call("memory_replace", { id, content }, S.MemorySchema),
  memoryHistory: (id: string) => call("memory_history", { id }, z.array(S.MemoryHistorySchema)),
  memorySimilar: (content: string, projectId: string | null, except: string | null) => call("memory_similar", { content, projectId, except }, z.array(S.MemorySimilarSchema)),
  specialistsOverview: () => call("specialists_overview", {}, S.SpecialistsOverviewSchema),
  setSpecialistEnabled: (id: string, enabled: boolean) => call("specialist_set_enabled", { id, enabled }, Void),
  startSpecialistMission: (objective: string, specialists: string[], projectId: string | null, forgeProjectId: string | null) =>
    call("specialist_mission_start", { objective, specialists, projectId, forgeProjectId }, S.SpecialistMissionSchema),
  cancelSpecialistMission: (id: string) => call("specialist_mission_cancel", { id }, z.boolean()),
  trustOverview: () => call("trust_overview", {}, S.TrustOverviewSchema),
  trustTimeline: (filter: S.TrustFilter) => call("trust_timeline", { filter }, z.array(S.AuditEventSchema)),
  trustExport: (days: number) => call("trust_export", { days }, z.string().nullable()),
  trustClear: (days: number, confirm: string) => call("trust_clear", { days, confirm }, z.number()),
  deleteAllMemories: (confirm: string) => call("memory_delete_all", { confirm }, z.number()),
  searchMemories: (query: string, projectId?: string | null) =>
    call("memory_search", { query, projectId: projectId ?? null }, z.array(S.RetrievedSchema)),
  exportMemories: () => call("memory_export", {}, Opt(z.string())),

  projects: (includeArchived = true) => call("projects_list", { includeArchived }, z.array(S.ProjectSchema)),
  createProject: (name: string, description: string, instructions: string) =>
    call("project_create", { name, description, instructions }, S.ProjectSchema),
  updateProject: (id: string, name: string, description: string, instructions: string, archived: boolean) =>
    call("project_update", { id, name, description, instructions, archived }, S.ProjectSchema),
  deleteProject: (id: string) => call("project_delete", { id }, Void),
  exportProject: (id: string) => call("project_export", { id }, Opt(z.string())),
  projectSummaries: (limit = 4) => call("project_summaries", { limit }, z.array(S.ProjectSummarySchema)),
  projectOverview: (id: string) => call("project_overview", { id }, S.ProjectOverviewSchema),
  projectSetBrief: (id: string, brief: string) => call("project_set_brief", { id, brief }, S.ProjectSchema),
  projectItemAdd: (projectId: string, kind: S.ProjectItemKind, title: string, body = "", dueDate: string | null = null) =>
    call("project_item_add", { projectId, kind, title, body, dueDate }, S.ProjectItemSchema),
  projectItemUpdate: (id: string, patch: { title?: string; body?: string; due_date?: string; clear_due_date?: boolean; status?: S.ProjectItem["status"] }) =>
    call("project_item_update", { id, patch }, S.ProjectItemSchema),
  projectItemDelete: (id: string) => call("project_item_delete", { id }, Void),

  shareFile: () => call("file_share_pick", {}, Opt(S.GrantSchema)),
  grants: () => call("grants_list", {}, z.array(S.GrantSchema)),
  revokeGrant: (id: string) => call("grant_revoke", { id }, Void),

  usage: () => call("usage_summary", {}, S.UsageSummarySchema),
  graph: () => call("map_graph", {}, S.GraphSchema),

  exportAll: () => call("export_all", {}, Opt(z.string())),
  backupCreate: () => call("backup_create", {}, Opt(z.string())),
  backupInspect: () => call("backup_inspect", {}, Opt(z.record(z.string(), z.unknown()))),
  backupRestoreConfirm: () => call("backup_restore_confirm", {}, Void),
  removeAllCredentials: (confirm: string) => call("credentials_remove_all", { confirm }, Void),
  pricingSchedule: () => call("pricing_schedule", {}, S.PricingScheduleSchema),

  forgeProjects: () => call("forge_projects", {}, z.array(S.ForgeProjectSchema)),
  forgePickProject: (testCommand: string | null) => call("forge_project_pick", { testCommand }, Opt(S.ForgeProjectSchema)),
  forgeUpdateProject: (id: string, name: string, testCommand: string | null, buildCommand: string | null) =>
    call("forge_project_update", { id, name, testCommand, buildCommand }, S.ForgeProjectSchema),
  forgeRemoveProject: (id: string) => call("forge_project_remove", { id }, Void),
  forgeTree: (projectId: string, path: string, depth = 1) => call("forge_tree", { projectId, path, depth }, S.ForgeTreeSchema),
  forgeReadFile: (projectId: string, path: string) => call("forge_read_file", { projectId, path }, z.object({ path: z.string(), content: z.string() })),
  forgeCreateSession: (projectId: string, discipline: S.Discipline) => call("forge_session_create", { projectId, discipline }, S.ConversationSchema),
  forgeSessions: (projectId: string) => call("forge_sessions", { projectId }, z.array(S.ConversationSchema)),
  forgeSetDiscipline: (conversationId: string, discipline: S.Discipline) => call("forge_set_discipline", { conversationId, discipline }, S.ConversationSchema),
  forgeRun: (projectId: string, command: string) => call("forge_run", { projectId, command }, S.ForgeRunSchema),
  forgeCancelRun: (runId: string) => call("forge_run_cancel", { runId }, z.boolean()),
  forgeRuns: (projectId: string) => call("forge_runs", { projectId }, z.array(S.ForgeRunSchema)),
  forgeGitStatus: (projectId: string) => call("forge_git_status", { projectId }, S.GitStatusSchema),
  forgeGitDiff: (projectId: string, path: string | null) => call("forge_git_diff", { projectId, path }, z.string()),
  forgeGitLog: (projectId: string) => call("forge_git_log", { projectId }, z.array(S.GitCommitSchema)),
  forgeGitCommit: (projectId: string, message: string, paths: string[]) => call("forge_git_commit", { projectId, message, paths }, z.string()),
  forgeGitBranch: (projectId: string, name: string) => call("forge_git_branch", { projectId, name }, Void),
  forgeChanges: (projectId: string) => call("forge_changes", { projectId }, z.array(S.ForgeChangeSchema)),
  forgeChangeDiff: (changeId: string) => call("forge_change_diff", { changeId }, z.string()),
  forgeRevert: (changeId: string) => call("forge_revert", { changeId }, S.ForgeChangeSchema),

  siblings: () => call("siblings_list", {}, z.array(S.SiblingSchema)),
  pairSibling: (endpoint: string, code: string) => call("sibling_pair", { endpoint, code }, S.SiblingSchema),
  refreshSibling: (id: string) => call("sibling_refresh", { id }, S.SiblingSchema),
  revokeSibling: (id: string) => call("sibling_revoke", { id }, S.SiblingSchema),
  forgetSibling: (id: string) => call("sibling_forget", { id }, Void),
  missions: () => call("missions_list", {}, z.array(S.MissionSchema)),
  missionDetail: (id: string) => call("mission_detail", { id }, S.MissionDetailSchema),
  createMission: (m: { title: string; mode: S.MissionMode; objective: string; sharedContext: string; siblingId: string | null; forgeProjectId: string | null; conversationId: string | null }) =>
    call("mission_create", { mission: m }, S.MissionSchema),
  updateMission: (id: string, title: string, objective: string, sharedContext: string, siblingId: string | null) =>
    call("mission_update", { id, title, objective, sharedContext, siblingId }, S.MissionSchema),
  missionTransition: (id: string, to: S.MissionState) => call("mission_transition", { id, to }, S.MissionSchema),
  sendMission: (id: string) => call("mission_send", { id }, S.MissionSchema),
  missionMessage: (id: string, text: string) => call("mission_message", { id, text }, S.MissionSchema),
  acceptMission: (id: string, note: string) => call("mission_accept", { id, note }, S.MissionSchema),
  cancelMission: (id: string) => call("mission_cancel", { id }, S.MissionSchema),
  syncMission: (id: string) => call("mission_sync", { id }, S.MissionSchema),
  missionNote: (id: string, text: string) => call("mission_note", { id, text }, Void),
};

export type Api = typeof api;
