import { ExternalLink, FolderOpen, RotateCcw } from "lucide-react";
import { lazy, Suspense, useEffect, useRef, useState, type ReactNode } from "react";
import { Button, ErrorNote, Skeleton } from "@/components/ui/primitives";
import { Dialog } from "@/components/ui/dialog";
import { api, AtlasError } from "@/lib/bridge";
import { useUi } from "@/state/ui";
import { type CardData, formatSize, KIND_LABEL, previewMode } from "./cards";
import type { ModelHandle } from "./ModelViewer";

const ModelViewer = lazy(() => import("./ModelViewer").then((m) => ({ default: m.ModelViewer })));

type Loaded = { kind: "text"; text: string; note?: string } | { kind: "image"; url: string } | { kind: "model"; data: ArrayBuffer } | { kind: "error"; message: string };

const message = (e: unknown) => (e instanceof AtlasError ? e.message : e instanceof Error ? e.message : String(e));

/** Load a file's preview through the read-only workshop commands. */
async function load(c: CardData): Promise<Loaded | null> {
  if (!c.path) return null;
  const mode = previewMode(c.kind, c.path);
  try {
    if (mode === "text") {
      const r = await api.previewWorkspaceFile(c.path);
      if (r.error) return { kind: "error", message: r.error };
      return { kind: "text", text: r.content ?? "", note: r.truncated ? "Showing the beginning of the file." : undefined };
    }
    if (mode === "document") {
      const d = await api.workshopDocument(c.path);
      const pages = d.pages ? `${d.pages} page${d.pages === 1 ? "" : "s"} · ` : "";
      return { kind: "text", text: d.text || "(No text could be read from this document.)", note: `${pages}${formatSize(d.bytes)} · text only${d.truncated ? ", beginning shown" : ""}` };
    }
    if (mode === "image") {
      const bytes = await api.workshopAsset(c.path);
      return { kind: "image", url: URL.createObjectURL(new Blob([bytes])) };
    }
    if (mode === "model") return { kind: "model", data: await api.workshopAsset(c.path) };
  } catch (e) {
    return { kind: "error", message: message(e) };
  }
  return null;
}

export function CardPreview({ card, onClose, modelRef }: { card: CardData | null; onClose: () => void; modelRef?: React.RefObject<ModelHandle | null> }) {
  const [loaded, setLoaded] = useState<Loaded | null | undefined>(undefined);
  const navigate = useUi((s) => s.navigate);
  const openTodo = useUi((s) => s.openTodo);
  const localModel = useRef<ModelHandle | null>(null);
  const model = modelRef ?? localModel;

  useEffect(() => {
    setLoaded(undefined);
    if (!card) return;
    let gone = false;
    let url: string | null = null;
    void load(card).then((l) => {
      if (l?.kind === "image") url = l.url;
      if (!gone) setLoaded(l);
    });
    return () => {
      gone = true;
      if (url) URL.revokeObjectURL(url);
    };
  }, [card]);

  if (!card) return null;
  const isFile = Boolean(card.path) && card.kind !== "folder";
  let body: ReactNode;
  if (card.kind === "folder") body = <p className="text-sm text-text-2">A folder in your workspace. Use “Add from workspace” to place its files on this canvas, or open it in Files.</p>;
  else if (!isFile) body = <RecordBody card={card} />;
  else if (loaded === undefined) body = <Skeleton className="h-64" />;
  else if (loaded === null) body = <p className="text-sm text-text-2">This kind of file has no preview yet. Show it in your file manager to open it with another app.</p>;
  else if (loaded.kind === "error") body = <ErrorNote title="No preview" message={loaded.message} />;
  else if (loaded.kind === "image") body = <img src={loaded.url} alt={card.title} className="max-h-[28rem] w-full rounded-md border border-line-1 bg-bg-0 object-contain" />;
  else if (loaded.kind === "model")
    body = (
      <Suspense fallback={<Skeleton className="h-[26rem]" />}>
        <ModelViewer ref={model} name={card.title} data={loaded.data} />
      </Suspense>
    );
  else
    body = (
      <>
        {loaded.note && <p className="mb-2 font-mono text-[0.7rem] text-text-3">{loaded.note}</p>}
        <pre className="max-h-[28rem] overflow-auto whitespace-pre-wrap rounded-md border border-line-1 bg-[color:var(--code-bg)] p-3 font-mono text-xs leading-relaxed text-text-2">{loaded.text}</pre>
      </>
    );

  return (
    <Dialog
      open
      onOpenChange={(o) => !o && onClose()}
      title={card.title}
      description={`${KIND_LABEL[card.kind]} · ${card.subtitle}`}
      width={loaded && loaded !== null && loaded.kind === "model" ? "max-w-3xl" : "max-w-2xl"}
      footer={
        <div className="flex flex-wrap justify-end gap-2">
          {loaded && loaded.kind === "model" && (
            <Button icon={<RotateCcw className="size-4" aria-hidden />} onClick={() => model.current?.reset()}>
              Reset view
            </Button>
          )}
          {card.path && (
            <Button icon={<FolderOpen className="size-4" aria-hidden />} onClick={() => void api.revealWorkspace(card.path).catch(() => undefined)}>
              Show in file manager
            </Button>
          )}
          {card.kind === "task" && card.refId && <Button onClick={() => (onClose(), openTodo(card.refId!))}>Open in Tasks</Button>}
          {card.kind === "mission" && <Button onClick={() => (onClose(), navigate("specialists"))}>Open in Specialists</Button>}
          {card.kind === "session" && <Button icon={<ExternalLink className="size-4" aria-hidden />} onClick={() => (onClose(), navigate("orbit"))}>Open ORBIT</Button>}
          {card.key.startsWith("item:") && <Button onClick={() => (onClose(), navigate("projects"))}>Open in Projects</Button>}
          <Button variant="primary" onClick={onClose}>
            Close
          </Button>
        </div>
      }
    >
      {body}
      <p className="mt-3 text-[0.7rem] text-text-3">Read-only preview. Moving or putting aside this card never changes the {isFile ? "file" : "record"}.</p>
    </Dialog>
  );
}

function RecordBody({ card }: { card: CardData }) {
  return card.body ? <p className="whitespace-pre-wrap text-sm leading-relaxed text-text-2">{card.body}</p> : <p className="text-sm text-text-3">No further details were recorded.</p>;
}
