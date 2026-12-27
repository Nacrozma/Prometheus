import { Box, CheckSquare, FileCode2, FileImage, FileText, Flag, Folder, Gavel, Goal, Link2, ListChecks, OctagonAlert, Orbit, ScrollText, StickyNote, Users, File as FileIcon } from "lucide-react";
import { forwardRef, useCallback, useImperativeHandle, useRef, useState, type ReactNode } from "react";
import type { CardPlacement, WorkshopLayout } from "@/lib/schemas";
import { cn } from "@/lib/format";
import { CARD_H, CARD_W, type CardData, type CardKind, KIND_LABEL } from "./cards";

const ICON: Record<CardKind, ReactNode> = {
  folder: <Folder className="size-3.5" aria-hidden />,
  document: <FileText className="size-3.5" aria-hidden />,
  code: <FileCode2 className="size-3.5" aria-hidden />,
  image: <FileImage className="size-3.5" aria-hidden />,
  pdf: <ScrollText className="size-3.5" aria-hidden />,
  model: <Box className="size-3.5" aria-hidden />,
  file: <FileIcon className="size-3.5" aria-hidden />,
  goal: <Goal className="size-3.5" aria-hidden />,
  requirement: <ListChecks className="size-3.5" aria-hidden />,
  milestone: <Flag className="size-3.5" aria-hidden />,
  decision: <Gavel className="size-3.5" aria-hidden />,
  note: <StickyNote className="size-3.5" aria-hidden />,
  blocker: <OctagonAlert className="size-3.5" aria-hidden />,
  reference: <Link2 className="size-3.5" aria-hidden />,
  task: <CheckSquare className="size-3.5" aria-hidden />,
  mission: <Users className="size-3.5" aria-hidden />,
  session: <Orbit className="size-3.5" aria-hidden />,
};

const KIND_TINT: Partial<Record<CardKind, string>> = {
  document: "text-info bg-info-soft",
  code: "text-info bg-info-soft",
  image: "text-accent-teal bg-accent-softer",
  pdf: "text-err bg-err-soft",
  model: "text-[#a5b4fc] bg-[rgb(129_140_248/0.14)]",
  folder: "text-accent-strong bg-accent-softer",
  requirement: "text-warn bg-warn-soft",
  milestone: "text-ok bg-ok-soft",
  goal: "text-ok bg-ok-soft",
  blocker: "text-warn bg-warn-soft",
  task: "text-accent-strong bg-accent-soft",
  mission: "text-accent-strong bg-accent-soft",
};

const BADGE: Record<string, string> = {
  neutral: "bg-bg-4 text-text-2",
  accent: "bg-accent-soft text-accent-strong",
  ok: "bg-ok-soft text-ok",
  warn: "bg-warn-soft text-warn",
  err: "bg-err-soft text-err",
  info: "bg-info-soft text-info",
};

export interface CanvasController {
  /** Card under a point in client (screen) coordinates. */
  hit: (clientX: number, clientY: number) => string | null;
  select: (key: string | null) => void;
  moveBy: (key: string, dxScreen: number, dyScreen: number) => void;
  scale: (key: string, factor: number) => void;
  aside: (key: string) => void;
  open: (key: string) => void;
  selected: () => string | null;
}

interface Props {
  cards: CardData[];
  layout: WorkshopLayout;
  onLayout: (l: WorkshopLayout) => void;
  onOpen: (c: CardData) => void;
  onAside: (key: string) => void;
  /** Card keys being highlighted by a hand cursor. */
  hover?: string | null;
  children?: ReactNode;
}

/**
 * The spatial canvas: real cards that can be selected, moved, scaled, grouped, opened and put
 * aside. Mouse, touch and keyboard all work; hand tracking drives the same controller. Changing
 * the layout changes presentation only.
 */
export const SpatialCanvas = forwardRef<CanvasController, Props>(function SpatialCanvas({ cards, layout, onLayout, onOpen, onAside, hover, children }, ref) {
  const root = useRef<HTMLDivElement>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const drag = useRef<{ key: string | null; x: number; y: number; moved: boolean; pointer: number } | null>(null);
  const layoutRef = useRef(layout);
  layoutRef.current = layout;
  const byKey = new Map(layout.cards.map((p) => [p.key, p]));
  const { x: vx, y: vy, zoom } = layout.viewport;

  const patch = useCallback(
    (key: string, f: (p: CardPlacement) => CardPlacement) => {
      const l = layoutRef.current;
      onLayout({ ...l, cards: l.cards.map((p) => (p.key === key ? f(p) : p)) });
    },
    [onLayout],
  );
  const toScreen = (p: CardPlacement) => {
    const r = root.current?.getBoundingClientRect();
    const cx = (r?.width ?? 0) / 2;
    const cy = (r?.height ?? 0) / 2;
    return { left: cx + (p.x - vx) * zoom, top: cy + (p.y - vy) * zoom };
  };

  const hit = (clientX: number, clientY: number): string | null => {
    const r = root.current?.getBoundingClientRect();
    if (!r) return null;
    const wx = (clientX - r.left - r.width / 2) / zoom + vx;
    const wy = (clientY - r.top - r.height / 2) / zoom + vy;
    const vis = layoutRef.current.cards.filter((p) => !p.hidden && cards.some((c) => c.key === p.key));
    for (let i = vis.length - 1; i >= 0; i--) {
      const p = vis[i]!;
      if (wx >= p.x && wx <= p.x + CARD_W * p.scale && wy >= p.y && wy <= p.y + CARD_H * p.scale) return p.key;
    }
    return null;
  };

  const ctl: CanvasController = {
    hit,
    select: setSelected,
    moveBy: (key, dx, dy) => patch(key, (p) => ({ ...p, x: p.x + dx / zoom, y: p.y + dy / zoom })),
    scale: (key, f) => patch(key, (p) => ({ ...p, scale: Math.min(2.5, Math.max(0.5, p.scale * f)) })),
    aside: (key) => onAside(key),
    open: (key) => {
      const c = cards.find((x) => x.key === key);
      if (c) onOpen(c);
    },
    selected: () => selected,
  };
  useImperativeHandle(ref, () => ctl);

  const onPointerDown = (e: React.PointerEvent, key: string | null) => {
    if (e.button !== 0) return;
    e.stopPropagation();
    (e.currentTarget as HTMLElement).setPointerCapture(e.pointerId);
    drag.current = { key, x: e.clientX, y: e.clientY, moved: false, pointer: e.pointerId };
    if (key) setSelected(key);
  };
  const onPointerMove = (e: React.PointerEvent) => {
    const d = drag.current;
    if (!d || d.pointer !== e.pointerId) return;
    const dx = e.clientX - d.x;
    const dy = e.clientY - d.y;
    if (!d.moved && Math.hypot(dx, dy) < 3) return;
    d.moved = true;
    d.x = e.clientX;
    d.y = e.clientY;
    if (d.key) ctl.moveBy(d.key, dx, dy);
    else onLayout({ ...layoutRef.current, viewport: { ...layoutRef.current.viewport, x: vx - dx / zoom, y: vy - dy / zoom } });
  };
  const onPointerUp = (e: React.PointerEvent) => {
    const d = drag.current;
    drag.current = null;
    if (d && !d.moved && !d.key && e.target === root.current) setSelected(null);
  };
  const onWheel = (e: React.WheelEvent) => {
    const z = Math.min(2.5, Math.max(0.3, zoom * (e.deltaY < 0 ? 1.1 : 1 / 1.1)));
    onLayout({ ...layoutRef.current, viewport: { ...layoutRef.current.viewport, zoom: Math.round(z * 100) / 100 } });
  };
  const onKey = (e: React.KeyboardEvent, c: CardData) => {
    const step = e.shiftKey ? 64 : 16;
    const moves: Record<string, [number, number]> = { ArrowLeft: [-step, 0], ArrowRight: [step, 0], ArrowUp: [0, -step], ArrowDown: [0, step] };
    if (moves[e.key]) {
      e.preventDefault();
      const [dx, dy] = moves[e.key]!;
      patch(c.key, (p) => ({ ...p, x: p.x + dx, y: p.y + dy }));
    } else if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      onOpen(c);
    } else if (e.key === "Delete" || e.key === "Backspace") {
      e.preventDefault();
      onAside(c.key);
    } else if (e.key === "+" || e.key === "=") {
      ctl.scale(c.key, 1.15);
    } else if (e.key === "-") {
      ctl.scale(c.key, 1 / 1.15);
    }
  };

  // Group frames: the bounding box of cards sharing a group name.
  const groups = new Map<string, CardPlacement[]>();
  for (const p of layout.cards) if (p.group && !p.hidden && cards.some((c) => c.key === p.key)) groups.set(p.group, [...(groups.get(p.group) ?? []), p]);

  return (
    <div
      ref={root}
      className="absolute inset-0 touch-none select-none overflow-hidden"
      onPointerDown={(e) => onPointerDown(e, null)}
      onPointerMove={onPointerMove}
      onPointerUp={onPointerUp}
      onWheel={onWheel}
      data-testid="workshop-canvas"
    >
      {children}
      {[...groups].map(([name, ps]) => {
        const minX = Math.min(...ps.map((p) => p.x)) - 14;
        const minY = Math.min(...ps.map((p) => p.y)) - 18;
        const maxX = Math.max(...ps.map((p) => p.x + CARD_W * p.scale)) + 14;
        const maxY = Math.max(...ps.map((p) => p.y + CARD_H * p.scale)) + 14;
        const s = toScreen({ key: "", x: minX, y: minY, scale: 1, group: null, hidden: false, pinned: false });
        return (
          <div key={name} className="pointer-events-none absolute rounded-xl border border-dashed border-line-3/70 bg-accent-softer/40" style={{ left: s.left, top: s.top, width: (maxX - minX) * zoom, height: (maxY - minY) * zoom }}>
            <span className="absolute -top-2.5 left-3.5 rounded-xs bg-bg-0 px-2 font-mono text-[0.65rem] uppercase tracking-[0.1em] text-text-3">{name}</span>
          </div>
        );
      })}
      {cards.map((c) => {
        const p = byKey.get(c.key);
        if (!p || p.hidden) return null;
        const s = toScreen(p);
        const sel = selected === c.key;
        return (
          <div
            key={c.key}
            role="button"
            tabIndex={0}
            aria-label={`${KIND_LABEL[c.kind]}: ${c.title}. ${c.subtitle}. Press Enter to open, arrow keys to move, Delete to put aside.`}
            aria-pressed={sel}
            data-card={c.key}
            onPointerDown={(e) => onPointerDown(e, c.key)}
            onDoubleClick={() => onOpen(c)}
            onKeyDown={(e) => onKey(e, c)}
            onFocus={() => setSelected(c.key)}
            className={cn(
              "absolute cursor-grab rounded-lg border bg-[rgb(11_19_35/0.88)] px-3 py-2.5 text-xs shadow-2 backdrop-blur-sm outline-none active:cursor-grabbing",
              sel ? "border-accent shadow-[0_0_0_1px_rgb(60_207_230/0.35),0_0_24px_rgb(60_207_230/0.18)]" : "border-line-2 hover:border-line-3",
              hover === c.key && !sel && "border-accent/70",
            )}
            style={{ left: s.left, top: s.top, width: CARD_W, minHeight: CARD_H, transform: `scale(${p.scale * zoom})`, transformOrigin: "0 0" }}
          >
            <div className="flex items-center gap-1.5 font-mono text-[0.6rem] font-semibold uppercase tracking-[0.12em] text-text-3">
              <span className={cn("grid size-5 place-items-center rounded-xs", KIND_TINT[c.kind] ?? "bg-bg-4 text-text-2")}>{ICON[c.kind]}</span>
              {KIND_LABEL[c.kind]}
              {p.pinned && <span className="ml-auto text-accent" title="Placed on this canvas by you">●</span>}
            </div>
            <div className="mt-2 line-clamp-2 text-[0.8rem] font-semibold leading-snug text-text-1">{c.title}</div>
            <div className="mt-1 line-clamp-2 text-[0.7rem] leading-snug text-text-3">{c.subtitle}</div>
            {c.badge && <span className={cn("mt-2 inline-flex rounded-xs px-1.5 py-0.5 font-mono text-[0.6rem] font-semibold uppercase tracking-wide", BADGE[c.badge.tone])}>{c.badge.text}</span>}
          </div>
        );
      })}
    </div>
  );
});
