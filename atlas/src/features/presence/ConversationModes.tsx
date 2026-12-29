import { Check, ChevronDown, Ear, Lock, MessageSquareText, Mic } from "lucide-react";
import { useEffect, useRef, useState, type ComponentType } from "react";
import { toast } from "sonner";
import { api, AtlasError } from "@/lib/bridge";
import { cn } from "@/lib/format";
import type { ConversationMode, Settings } from "@/lib/schemas";

/** What the owner picks: the three conversation modes, and Private mode as the fourth choice. */
export type ModeChoice = ConversationMode | "private";

export const MODES: { id: ModeChoice; label: string; short: string; icon: ComponentType<{ className?: string }>; desc: string }[] = [
  {
    id: "hands_free",
    label: "Hands-free",
    short: "Hands-free",
    icon: Ear,
    desc: "Say “ATLAS” and your request. It is sent when you pause, and the reply is read aloud. Turns the wake word on.",
  },
  {
    id: "push_to_talk",
    label: "Push-to-talk",
    short: "Push-to-talk",
    icon: Mic,
    desc: "Press the microphone or the talk shortcut, speak, and press again: it is sent at once. The wake word does not listen.",
  },
  {
    id: "review",
    label: "Review before sending",
    short: "Review",
    icon: MessageSquareText,
    desc: "What you said waits in the message box so you can correct it, then you press Send.",
  },
  {
    id: "private",
    label: "Private",
    short: "Private",
    icon: Lock,
    desc: "The microphone is off everywhere until you choose another mode. Typing still works.",
  },
];

export function currentChoice(p: Pick<Settings["presence"], "private" | "mode">): ModeChoice {
  return p.private ? "private" : p.mode;
}

/**
 * Apply a choice at once, in one save the core validates and audits. Leaving Private keeps the mode
 * chosen before it; choosing Hands-free turns the wake word on (that is what Hands-free means).
 * A request that is recognised but in doubt is never sent automatically in any mode.
 */
export async function chooseMode(choice: ModeChoice): Promise<Settings | null> {
  try {
    const s = await api.settings();
    const p = s.presence;
    const presence: Settings["presence"] =
      choice === "private"
        ? { ...p, private: true }
        : { ...p, private: false, mode: choice, wake_word: choice === "hands_free" ? true : p.wake_word };
    return await api.updateSettings({ ...s, presence });
  } catch (e) {
    toast.error(e instanceof AtlasError ? e.message : "The mode could not be changed");
    return null;
  }
}

/** Settings → Presence: the four choices as cards, with what each one does. */
export function ModePicker({ value, onChange }: { value: ModeChoice; onChange: (c: ModeChoice) => void }) {
  return (
    <div role="radiogroup" aria-label="How you talk to ATLAS" className="grid gap-2 sm:grid-cols-2" data-mode-picker>
      {MODES.map((m) => {
        const on = value === m.id;
        const Icon = m.icon;
        return (
          <button
            key={m.id}
            role="radio"
            aria-checked={on}
            data-mode={m.id}
            onClick={() => onChange(m.id)}
            className={cn(
              "flex items-start gap-3 rounded-lg border px-3.5 py-3 text-left transition-colors duration-[var(--dur-fast)]",
              on ? "border-accent/60 bg-accent/10" : "border-line-1 bg-bg-1 hover:border-line-3 hover:bg-bg-2",
            )}
          >
            <Icon className={cn("mt-0.5 size-4 shrink-0", on ? "text-accent" : "text-text-3")} aria-hidden />
            <span className="min-w-0">
              <span className="flex items-center gap-1.5 text-sm font-medium text-text-1">
                {m.label}
                {on && <Check className="size-3.5 text-accent" aria-hidden />}
              </span>
              <span className="mt-0.5 block text-xs leading-relaxed text-text-3">{m.desc}</span>
            </span>
          </button>
        );
      })}
    </div>
  );
}

/** Beside the microphone: the current mode, and a menu to switch without leaving the conversation. */
export function ModeMenu({ value, onChange }: { value: ModeChoice; onChange: (c: ModeChoice) => void }) {
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const away = (e: PointerEvent) => {
      if (!box.current?.contains(e.target as Node)) setOpen(false);
    };
    const esc = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.stopPropagation();
        setOpen(false);
      }
    };
    document.addEventListener("pointerdown", away);
    document.addEventListener("keydown", esc, true);
    return () => {
      document.removeEventListener("pointerdown", away);
      document.removeEventListener("keydown", esc, true);
    };
  }, [open]);
  const cur = MODES.find((m) => m.id === value) ?? MODES[2]!;
  return (
    <div ref={box} className="relative" data-mode-menu={value}>
      <button
        type="button"
        aria-haspopup="menu"
        aria-expanded={open}
        aria-label={`Voice mode: ${cur.label}. Change`}
        onClick={() => setOpen((o) => !o)}
        className="inline-flex h-7 items-center gap-1 rounded-md px-1.5 text-[0.6875rem] text-text-3 transition-colors hover:bg-bg-3 hover:text-text-1"
      >
        {cur.short}
        <ChevronDown className="size-3" aria-hidden />
      </button>
      {open && (
        <div role="menu" aria-label="Voice mode" className="absolute bottom-full left-0 z-30 mb-1 w-72 rounded-lg border border-line-2 bg-bg-2 p-1 shadow-3">
          {MODES.map((m) => {
            const Icon = m.icon;
            return (
              <button
                key={m.id}
                role="menuitemradio"
                aria-checked={value === m.id}
                data-mode-option={m.id}
                onClick={() => {
                  setOpen(false);
                  if (m.id !== value) onChange(m.id);
                }}
                className="flex w-full items-start gap-2.5 rounded-md px-2.5 py-2 text-left hover:bg-bg-3 focus-visible:bg-bg-3"
              >
                <Icon className={cn("mt-0.5 size-3.5 shrink-0", value === m.id ? "text-accent" : "text-text-3")} aria-hidden />
                <span className="min-w-0">
                  <span className="block text-xs font-medium text-text-1">{m.label}</span>
                  <span className="block text-[0.6875rem] leading-snug text-text-3">{m.desc}</span>
                </span>
              </button>
            );
          })}
        </div>
      )}
    </div>
  );
}
