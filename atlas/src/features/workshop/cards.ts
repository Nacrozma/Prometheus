/**
 * The objects on the spatial canvas. Every card is built from a real record: a workspace file or
 * folder, a project record, a project task, a specialist mission or a linked ORBIT session. A
 * card's position is presentation only (see `core/src/workshop.rs`): moving it never moves a file.
 */
import type { CardPlacement, ProjectOverview, SpecialistMission, WorkspaceListing } from "@/lib/schemas";

export type CardKind =
  | "folder"
  | "document"
  | "code"
  | "image"
  | "pdf"
  | "model"
  | "file"
  | "goal"
  | "requirement"
  | "milestone"
  | "decision"
  | "note"
  | "blocker"
  | "reference"
  | "task"
  | "mission"
  | "session";

export type Tone = "neutral" | "accent" | "ok" | "warn" | "err" | "info";

export interface CardData {
  key: string;
  kind: CardKind;
  title: string;
  subtitle: string;
  badge?: { text: string; tone: Tone };
  /** Workspace-relative path (files and folders). */
  path?: string;
  bytes?: number | null;
  /** Free text shown in the preview (record bodies, mission results). */
  body?: string;
  /** Where the card belongs in the automatic arrangement. */
  lane: "files" | "records" | "work";
  refId?: string;
}

const EXT: Record<string, CardKind> = {
  md: "document", txt: "document", rtf: "document", docx: "pdf", odt: "document", csv: "document",
  pdf: "pdf",
  png: "image", jpg: "image", jpeg: "image", gif: "image", webp: "image", bmp: "image",
  stl: "model", obj: "model", glb: "model",
  ts: "code", tsx: "code", js: "code", jsx: "code", rs: "code", py: "code", json: "code", toml: "code", yaml: "code", yml: "code",
  html: "code", css: "code", c: "code", h: "code", cpp: "code", go: "code", java: "code", sh: "code", sql: "code", xml: "code",
};

export function fileKind(name: string): CardKind {
  const ext = name.includes(".") ? name.split(".").pop()!.toLowerCase() : "";
  return EXT[ext] ?? "file";
}

/** What the preview can show for a file kind. */
export function previewMode(kind: CardKind, path = ""): "text" | "document" | "image" | "model" | "none" {
  if (kind === "image") return "image";
  if (kind === "model") return "model";
  if (kind === "pdf") return /\.(pdf|docx)$/i.test(path) ? "document" : "none";
  if (kind === "document" || kind === "code" || kind === "file") return "text";
  return "none";
}

export const KIND_LABEL: Record<CardKind, string> = {
  folder: "Folder", document: "Document", code: "Code", image: "Image", pdf: "Document", model: "3D model", file: "File",
  goal: "Goal", requirement: "Requirement", milestone: "Milestone", decision: "Decision", note: "Note", blocker: "Blocker",
  reference: "Reference", task: "Task", mission: "Specialist result", session: "ORBIT session",
};

export function formatSize(b: number | null | undefined) {
  if (b == null) return "";
  if (b < 1024) return `${b} B`;
  if (b < 1048576) return `${Math.round(b / 1024)} KB`;
  return `${(b / 1048576).toFixed(1)} MB`;
}

function dirOf(p: string) {
  const i = p.lastIndexOf("/");
  return i > 0 ? `${p.slice(0, i)}/` : "workspace root";
}

export function fileCard(e: { name: string; path: string; kind: "file" | "dir"; bytes: number | null }): CardData {
  if (e.kind === "dir") return { key: `dir:${e.path}`, kind: "folder", title: e.name, subtitle: dirOf(e.path), path: e.path, lane: "files" };
  const kind = fileKind(e.name);
  return { key: `file:${e.path}`, kind, title: e.name, subtitle: [dirOf(e.path), formatSize(e.bytes)].filter(Boolean).join(" · "), path: e.path, bytes: e.bytes, lane: "files" };
}

/** A pinned file card whose listing entry is not loaded (shown from its path alone). */
export function pinnedCard(key: string): CardData {
  const path = key.slice(key.indexOf(":") + 1);
  const name = path.split("/").pop() ?? path;
  return fileCard({ name, path, kind: key.startsWith("dir:") ? "dir" : "file", bytes: null });
}

const ITEM_TONE = (status: string, overdue: boolean): CardData["badge"] =>
  overdue ? { text: "Overdue", tone: "err" } : status === "done" ? { text: "Done", tone: "ok" } : status === "dropped" ? { text: "Dropped", tone: "neutral" } : undefined;

export function projectCards(ov: ProjectOverview, missions: SpecialistMission[]): CardData[] {
  const out: CardData[] = [];
  const records = [...ov.goals, ...ov.requirements, ...ov.milestones, ...ov.decisions, ...ov.blockers, ...ov.notes, ...ov.references];
  for (const it of records) {
    if (it.status === "dropped") continue;
    const due = it.due_date ? `Due ${it.due_date}` : "";
    const who = it.source === "atlas" ? "Recorded by Atlas" : "From your records";
    out.push({
      key: `item:${it.id}`,
      kind: it.kind as CardKind,
      title: it.title,
      subtitle: [due, it.status === "open" ? "Open" : it.status === "done" ? "Done" : "", who].filter(Boolean).join(" · "),
      badge: ITEM_TONE(it.status, it.overdue) ?? (it.kind === "blocker" && it.status === "open" ? { text: "Blocking", tone: "warn" } : undefined),
      body: it.body,
      lane: "records",
      refId: it.id,
    });
  }
  for (const t of ov.tasks) {
    out.push({
      key: `task:${t.id}`,
      kind: "task",
      title: t.title,
      subtitle: [t.status.replace("_", " "), t.due_date ? `due ${t.due_date}` : "", t.priority !== "normal" ? t.priority : ""].filter(Boolean).join(" · "),
      badge: t.overdue ? { text: "Overdue", tone: "err" } : t.status === "done" ? { text: "Done", tone: "ok" } : undefined,
      lane: "work",
      refId: t.id,
    });
  }
  for (const m of missions) {
    const results = m.steps.flatMap((s) => (s.result ? [s.result] : []));
    const warnings = results.reduce((n, r) => n + r.warnings.length, 0);
    const uncertain = results.reduce((n, r) => n + r.uncertainties.length, 0);
    out.push({
      key: `mission:${m.id}`,
      kind: "mission",
      title: m.title,
      subtitle: [m.status, warnings ? `${warnings} warning${warnings === 1 ? "" : "s"}` : "", uncertain ? `${uncertain} uncertain` : ""].filter(Boolean).join(" · "),
      badge: m.status === "running" ? { text: "Running", tone: "accent" } : m.status === "failed" || m.status === "interrupted" ? { text: m.status === "failed" ? "Failed" : "Interrupted", tone: "err" } : m.status === "partial" ? { text: "Partial", tone: "warn" } : undefined,
      body: results.map((r) => r.summary).join("\n\n"),
      lane: "work",
      refId: m.id,
    });
  }
  for (const s of ov.orbit_sessions) {
    out.push({ key: `session:${s.id}`, kind: "session", title: s.title, subtitle: s.workflow_state ? `ORBIT · ${s.workflow_state}` : "ORBIT session", lane: "work", refId: s.id });
  }
  return out;
}

export function workspaceCards(listing: WorkspaceListing | null | undefined): CardData[] {
  return (listing?.entries ?? []).slice(0, 120).map(fileCard);
}

export const CARD_W = 200;
export const CARD_H = 104;
const GAP_X = 20;
const GAP_Y = 22;
/** The area around the ATLAS core that cards keep clear of (world units, centred on 0,0). */
export const CORE_CLEAR = { w: 360, h: 300 };

const ROWS = 5;

/** The n-th slot of a lane (world units, top-left corner). */
function slot(lane: CardData["lane"], n: number): { x: number; y: number } {
  if (lane === "work") {
    const perRow = 4;
    return {
      x: (n % perRow) * (CARD_W + GAP_X) - (perRow * (CARD_W + GAP_X)) / 2 + GAP_X / 2,
      y: CORE_CLEAR.h / 2 + 40 + Math.floor(n / perRow) * (CARD_H + GAP_Y),
    };
  }
  const col = Math.floor(n / ROWS);
  const row = n % ROWS;
  const side = lane === "files" ? -1 : 1;
  return {
    x: side * (CORE_CLEAR.w / 2 + 20 + col * (CARD_W + GAP_X)) + (side < 0 ? -CARD_W : 0),
    y: -((ROWS * (CARD_H + GAP_Y)) / 2) + row * (CARD_H + GAP_Y) - 60,
  };
}

const overlaps = (a: { x: number; y: number }, b: CardPlacement) =>
  !b.hidden && a.x < b.x + CARD_W * b.scale && a.x + CARD_W > b.x && a.y < b.y + CARD_H * b.scale && a.y + CARD_H > b.y;

/** The first slot in `lane`, from slot `from` on, that no visible card covers (and its index). */
export function freeSlot(lane: CardData["lane"], taken: CardPlacement[], from = 0): { x: number; y: number; n: number } {
  for (let n = from; n < MAX_SLOTS; n++) {
    const s = slot(lane, n);
    if (!taken.some((t) => overlaps(s, t))) return { ...s, n };
  }
  return { ...slot(lane, MAX_SLOTS), n: MAX_SLOTS };
}
const MAX_SLOTS = 1000;

/**
 * Place cards that have no saved position: files in columns to the left of the core, records to
 * the right, work (tasks, missions, sessions) along the bottom, each in the first free slot so new
 * cards never land on existing ones. Saved placements are kept as they are (unless `reset`).
 */
export function arrange(cards: CardData[], saved: CardPlacement[], opts: { reset?: boolean } = {}): CardPlacement[] {
  const byKey = new Map(saved.map((p) => [p.key, p]));
  const out: CardPlacement[] = [];
  if (!opts.reset) for (const c of cards) {
    const prev = byKey.get(c.key);
    if (prev) out.push(prev);
  }
  // Slots only fill up while placing, so each lane's search resumes where the last one stopped.
  const next = { files: 0, records: 0, work: 0 };
  for (const c of cards) {
    const prev = byKey.get(c.key);
    if (prev && !opts.reset) continue;
    const { x, y, n } = freeSlot(c.lane, out, next[c.lane]);
    next[c.lane] = n + 1;
    out.push({ key: c.key, x, y, scale: 1, group: prev?.group ?? null, hidden: prev?.hidden ?? false, pinned: prev?.pinned ?? false });
  }
  // Keep placements for pinned or hidden cards that are not in view now (so they are not forgotten).
  const placed = new Set(out.map((o) => o.key));
  for (const p of saved) if (!placed.has(p.key) && (p.pinned || p.hidden || p.group)) out.push(p);
  return out;
}

/** Bounding box of the visible cards, for "Fit". */
export function bounds(placements: CardPlacement[]) {
  const vis = placements.filter((p) => !p.hidden);
  if (vis.length === 0) return { x: -CORE_CLEAR.w / 2, y: -CORE_CLEAR.h / 2, w: CORE_CLEAR.w, h: CORE_CLEAR.h };
  const xs = vis.flatMap((p) => [p.x, p.x + CARD_W * p.scale]);
  const ys = vis.flatMap((p) => [p.y, p.y + CARD_H * p.scale]);
  const x = Math.min(...xs, -CORE_CLEAR.w / 2);
  const y = Math.min(...ys, -CORE_CLEAR.h / 2);
  return { x, y, w: Math.max(...xs, CORE_CLEAR.w / 2) - x, h: Math.max(...ys, CORE_CLEAR.h / 2) - y };
}
