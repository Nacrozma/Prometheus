/**
 * ATLAS Presence — visual prototype (Phase A). Design only: sample content, no app wiring.
 *
 * Reuses production code so the prototype cannot drift from the product's identity:
 * - the floating orb's particle sphere (`src/orb/draw.ts`), drawn exactly as the real orb window draws it;
 * - the ATLAS emblem (`src/components/Emblem.tsx`);
 * - the design tokens (`src/styles/tokens.css`).
 * States that the orb does not have yet (wake, interrupted, working, error, private) are drawn as small overlays on
 * the nearest existing phase; Phase F decides their final form in `draw.ts`.
 */
import { createRoot } from "react-dom/client";
import { useEffect, useRef, type JSX, type ReactNode } from "react";
import {
  Activity, ArrowUpRight, Bell, Brain, Calendar, Check, CircleCheck, Clock, Cloud, Cpu, Eye, FileText, FolderKanban,
  FolderOpen, Hammer, Home, Library, ListChecks, Lock, MessageSquare, Mic, MicOff, Minus, Monitor, Moon, Orbit,
  Plug, ScanEye, ShieldAlert, ShieldCheck, SlidersHorizontal, Sparkles, Sunrise, TriangleAlert, Users, Volume2, Workflow, X,
} from "lucide-react";
import { drawOrb, type OrbPhase } from "../../../src/orb/draw";
import { Emblem } from "../../../src/components/Emblem";

type PState = "idle" | "wake" | "listening" | "thinking" | "speaking" | "interrupted" | "working" | "approval" | "error" | "private";

const BASE: Record<PState, OrbPhase> = {
  idle: "idle", wake: "listening", listening: "listening", thinking: "thinking", speaking: "speaking",
  interrupted: "speaking", working: "thinking", approval: "approval", error: "offline", private: "offline",
};
const LABEL: Record<PState, string> = {
  idle: "ATLAS", wake: "HEARD YOU", listening: "LISTENING", thinking: "THINKING", speaking: "SPEAKING", interrupted: "INTERRUPTED",
  working: "WORKING", approval: "NEEDS YOUR OK", error: "SOMETHING FAILED", private: "PRIVATE",
};
const LABEL_COLOUR: Record<PState, string> = {
  idle: "#7df3ff", wake: "#7df3ff", listening: "#7df3ff", thinking: "#93c5fd", speaking: "#7df3ff", interrupted: "#a8b7cf",
  working: "#93c5fd", approval: "#fbbf24", error: "#f87171", private: "#8797b3",
};
const LEVEL: Partial<Record<PState, number>> = { listening: 0.16, speaking: 0.2, wake: 0.1 };

/** The production orb, plus the proposed overlay for states the orb does not draw yet. */
function drawPresence(c: HTMLCanvasElement, t: number, s: PState) {
  drawOrb(c, s === "interrupted" ? 0 : t, { phase: BASE[s], level: LEVEL[s] ?? 0, reduced: false, calm: s === "interrupted" });
  const g = c.getContext("2d")!;
  const w = c.width, cx = w / 2, R = w * 0.3;
  g.save();
  g.lineCap = "round";
  if (s === "wake") {                                   // a single ring travelling outward: "I heard my name"
    for (const k of [0.0, 0.33]) {
      const p = ((t / 900 + k) % 1);
      g.strokeStyle = `rgba(125,243,255,${0.55 * (1 - p)})`;
      g.lineWidth = w / 90;
      g.beginPath(); g.arc(cx, cx, R * (1.05 + p * 0.55), 0, Math.PI * 2); g.stroke();
    }
  } else if (s === "interrupted") {                     // speech cut: two short gaps in a still ring
    g.strokeStyle = "rgba(168,183,207,0.55)";
    g.lineWidth = w / 110;
    for (const a of [0.15, 1.15, 2.15, 3.3, 4.3, 5.3]) { g.beginPath(); g.arc(cx, cx, R * 1.28, a, a + 0.72); g.stroke(); }
  } else if (s === "working") {                         // the emblem's orbit: work is running in the background
    const a = (t / 1400) % (Math.PI * 2);
    g.translate(cx, cx); g.rotate(-0.38);
    g.strokeStyle = "rgba(94,234,212,0.32)"; g.lineWidth = w / 160;
    g.beginPath(); g.ellipse(0, 0, R * 1.45, R * 0.44, 0, 0, Math.PI * 2); g.stroke();
    g.fillStyle = "#7df3ff";
    g.beginPath(); g.arc(Math.cos(a) * R * 1.45, Math.sin(a) * R * 0.44, w / 55, 0, Math.PI * 2); g.fill();
  } else if (s === "error") {                           // restrained: a dim sphere and a short coral arc, no flashing
    g.strokeStyle = "rgba(248,113,113,0.75)"; g.lineWidth = w / 80;
    g.beginPath(); g.arc(cx, cx, R * 1.25, -Math.PI * 0.75, -Math.PI * 0.25); g.stroke();
  } else if (s === "private") {                         // microphone off: a struck microphone on a still sphere
    g.fillStyle = "rgba(4,7,13,0.72)";
    g.beginPath(); g.arc(cx, cx, R * 0.55, 0, Math.PI * 2); g.fill();
    g.strokeStyle = "#a8b7cf"; g.lineWidth = w / 70;
    const u = R * 0.16;
    g.beginPath(); g.roundRect(cx - u * 0.7, cx - u * 1.7, u * 1.4, u * 2.3, u * 0.7); g.stroke();
    g.beginPath(); g.arc(cx, cx - u * 0.2, u * 1.25, 0.15 * Math.PI, 0.85 * Math.PI); g.stroke();
    g.beginPath(); g.moveTo(cx, cx + u * 1.05); g.lineTo(cx, cx + u * 1.6); g.stroke();
    g.strokeStyle = "#f87171";
    g.beginPath(); g.moveTo(cx - u * 1.6, cx - u * 2); g.lineTo(cx + u * 1.6, cx + u * 1.7); g.stroke();
  }
  g.restore();
}

function Orb({ state, size = 168, still = false }: { state: PState; size?: number; still?: boolean }) {
  const ref = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    const c = ref.current!;
    c.width = c.height = size * 2;
    let raf = 0;
    const tick = (t: number) => { drawPresence(c, still ? 1200 : t, state); if (!still) raf = requestAnimationFrame(tick); };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [state, size, still]);
  return <canvas ref={ref} style={{ width: size, height: size }} />;
}

function MicDot({ on }: { on: boolean }) {
  return on
    ? <span className="pill err"><span className="dot" />Microphone on</span>
    : <span className="pill"><MicOff size={12} />Microphone off</span>;
}

function Wave({ n = 22, level = 0.6 }: { n?: number; level?: number }) {
  return <div className="wave">{Array.from({ length: n }, (_, i) => {
    const h = 4 + Math.abs(Math.sin(i * 1.7) * Math.cos(i * 0.6)) * 22 * level;
    return <i key={i} style={{ height: h, opacity: 0.45 + 0.55 * (h / 26) }} />;
  })}</div>;
}

const RAIL = [Home, MessageSquare, Users, Workflow, Sparkles, FolderKanban, ListChecks, Hammer, Library, FolderOpen, Brain, Orbit, Activity, ShieldCheck, Plug, Mic];
function Rail({ on }: { on: number }) {
  return <nav className="rail">
    <Emblem size={30} />
    <div className="sep" />
    {RAIL.map((I, i) => <div key={i} className={`ico ${i === on ? "on" : ""}`}><I size={18} /></div>)}
    <div className="spacer" />
    <div className="ico"><Bell size={18} /></div>
    <div className={`ico ${on === 99 ? "on" : ""}`}><SlidersHorizontal size={18} /></div>
  </nav>;
}

/* ------------------------------------------------------------------------------------------------ boards */
const WHY: Record<PState, string> = {
  idle: "Voice ready. Wake word or shortcut on; nothing being captured.",
  wake: "The local spotter heard “ATLAS”. Shown within one audio block.",
  listening: "Capturing your request. Particles follow the real microphone level.",
  thinking: "Your request was sent; waiting for the model’s first words.",
  speaking: "Playing the spoken reply; particles follow the real output level.",
  interrupted: "You spoke over the reply: speech stopped, now listening.",
  working: "A mission or tool run is in progress in the background.",
  approval: "An action is waiting for your OK (card or voice).",
  error: "A voice, provider or tool failure. Click for the reason.",
  private: "Private mode: wake word and microphone off until you turn it off.",
};
function StatesBoard() {
  const order: PState[] = ["idle", "wake", "listening", "thinking", "speaking", "interrupted", "working", "approval", "error", "private"];
  return <div className="board" style={{ padding: "34px 48px" }}>
    <div className="row" style={{ marginBottom: 6 }}>
      <Emblem size={26} /><span className="kicker">ATLAS Presence · floating orb</span>
    </div>
    <h1>Ten states, each from a real event</h1>
    <p className="dim" style={{ margin: "8px 0 22px", maxWidth: 760, lineHeight: 1.5 }}>
      The orb is the existing ATLAS particle sphere, drawn by the same code as the orb window. It has no intelligence of its own:
      the core’s Presence state machine decides the state, the orb only shows it. Shown here at the orb window’s real size.
    </p>
    <div style={{ display: "grid", gridTemplateColumns: "repeat(5, 1fr)", rowGap: 18 }}>
      {order.map((s) => <div key={s} className="orbtile">
        <Orb state={s} />
        <span className="lab" style={{ color: LABEL_COLOUR[s] }}>{LABEL[s]}</span>
        <span className="why">{WHY[s]}</span>
      </div>)}
    </div>
    <div className="legend">Approval uses the existing amber status colour; ATLAS’s brand stays blue. Reduced motion: one still frame per state.</div>
  </div>;
}

function DesktopBoard() {
  return <div className="board">
    <div className="desk" />
    <div className="foreign">
      <div className="bar"><i /><i /><i /><span style={{ marginLeft: 10 }}>Quarterly review — Document editor</span></div>
      <div className="page">
        <div style={{ fontSize: 26, fontWeight: 700, marginBottom: 18 }}>Quarterly review</div>
        {[92, 100, 96, 64, 0, 100, 88, 97, 72, 0, 100, 91, 58].map((w, i) => w ? <div key={i} className="ln" style={{ width: `${w}%` }} /> : <div key={i} style={{ height: 18 }} />)}
      </div>
    </div>
    {/* compact voice overlay, anchored to the orb */}
    <div className="overlay" style={{ right: 214, bottom: 92, width: 420, padding: "14px 16px" }}>
      <div className="row" style={{ marginBottom: 10 }}>
        <span className="kicker" style={{ color: "var(--accent-strong)" }}>Listening</span>
        <div className="spacer" />
        <MicDot on />
        <span className="pill accent" title="What ATLAS may know about your desktop"><Eye size={12} />Sees: app name</span>
      </div>
      <div style={{ fontSize: 16, lineHeight: 1.45, marginBottom: 10 }}>
        find the slides I edited yesterday and put them next to this review<span className="faint">…</span>
      </div>
      <div className="row">
        <Wave />
        <div className="spacer" />
        <span className="faint" style={{ fontSize: 11 }}>Sends by itself when you stop · <span className="kbd">Esc</span> cancel</span>
      </div>
    </div>
    <div style={{ position: "absolute", right: 22, bottom: 58 }} className="orbtile">
      <Orb state="listening" size={150} />
      <span className="lab" style={{ color: LABEL_COLOUR.listening }}>LISTENING</span>
    </div>
    <div className="taskbar"><span>⊞</span><span className="spacer" /><span className="row" style={{ gap: 6, color: "#f87171" }}><Mic size={13} />in use</span><span>14:32</span></div>
    <div className="legend" style={{ bottom: 54, right: 420, color: "#8a93a6" }}>Another app in front · ATLAS window hidden · wake word heard</div>
  </div>;
}

function ConversationBoard() {
  return <div className="board">
    <div className="desk" />
    <div className="foreign" style={{ opacity: 0.35 }}><div className="bar"><i /><i /><i /></div></div>
    <div className="overlay" style={{ right: 40, top: 40, bottom: 60, width: 560, display: "flex", flexDirection: "column" }}>
      <div className="row" style={{ padding: "14px 18px", borderBottom: "1px solid var(--line-1)" }}>
        <Orb state="speaking" size={38} />
        <div className="col" style={{ gap: 1 }}>
          <h3>ATLAS</h3><span className="faint" style={{ fontSize: 11 }}>Same conversation as the Companion</span>
        </div>
        <div className="spacer" />
        <MicDot on />
        <span className="btn ghost" style={{ padding: "5px 8px" }}><ArrowUpRight size={14} />Open</span>
        <span className="btn ghost" style={{ padding: "5px 8px" }}><Minus size={14} /></span>
      </div>
      <div className="col" style={{ padding: "14px 18px", gap: 11, flex: 1, overflow: "hidden" }}>
        <div className="bubble-you">Tidy the Q3 folder — group the drafts and the final reports.</div>
        <div className="spoken"><span className="kicker">Spoken</span><div style={{ marginTop: 4, fontSize: 15 }}>On it. I’ve grouped the drafts, and I’m moving the—</div></div>
        <div className="row" style={{ color: "var(--text-3)", fontSize: 12 }}>
          <span className="pill"><Mic size={12} />You interrupted</span> speech stopped after 0.1 s · the reply below is kept
        </div>
        <div className="bubble-you">Wait, don’t move the reports.</div>
        <div className="spoken"><span className="kicker">Spoken</span><div style={{ marginTop: 4, fontSize: 15 }}>Got it — the reports stay where they are. The drafts are grouped.</div></div>
        <div className="written">
          <span className="kicker">Written answer</span>
          <div style={{ marginTop: 6, lineHeight: 1.55 }}>Moved <b>7 drafts</b> into <span className="mono">Q3/Drafts</span>. Left the <b>4 final reports</b> in place, as you asked.</div>
          <table className="flow" style={{ marginTop: 8 }}>
            <thead><tr><th>File</th><th>From</th><th>To</th></tr></thead>
            <tbody>
              <tr><td>budget-v2.docx</td><td className="faint">Q3/</td><td>Q3/Drafts/</td></tr>
              <tr><td className="faint" colSpan={3}>+6 more · undo available</td></tr>
            </tbody>
          </table>
        </div>
        <div className="card" style={{ padding: "12px 14px" }}>
          <div className="row"><Workflow size={15} color="var(--accent)" /><h3>Mission · Prepare the Q3 review pack</h3><div className="spacer" /><span className="pill accent">2 of 4</span></div>
          <div className="step done"><span className="s"><Check size={11} /></span><div>Find last quarter’s slides <span className="faint">· 3 found</span></div></div>
          <div className="step run"><span className="s" /><div>Summarise the review document <span className="faint">· researching</span></div></div>
          <div className="step wait"><span className="s"><Clock size={10} /></span><div>Create “Q3 pack.docx” <span className="faint">· will ask first (moderate)</span></div></div>
          <div className="step"><span className="s" /><div className="faint">Share with the team</div></div>
        </div>
      </div>
      <div className="row" style={{ padding: "12px 18px", borderTop: "1px solid var(--line-1)" }}>
        <Wave n={30} level={0.35} />
        <span className="faint" style={{ fontSize: 12 }}>Talk over ATLAS to interrupt</span>
        <div className="spacer" />
        <span className="btn" style={{ padding: "6px 10px" }}><X size={14} />Stop</span>
      </div>
    </div>
  </div>;
}

function ApprovalBoard() {
  return <div className="board">
    <Rail on={1} />
    <div className="main">
      <div className="row" style={{ height: 56, padding: "0 26px", borderBottom: "1px solid var(--line-1)" }}>
        <h2 style={{ fontSize: 16 }}>Organise the Q3 folder</h2><div className="spacer" />
        <span className="pill"><Cloud size={12} />Claude · Standard</span><MicDot on={false} />
      </div>
      <div style={{ position: "absolute", left: 160, right: 160, top: 76 }} className="col">
        <div className="bubble-you" style={{ maxWidth: 520 }}>Replace the old budget with the new one.</div>
        <div className="appr" style={{ marginTop: 10 }}>
          <div className="head">
            <ShieldAlert size={17} color="var(--warn)" /><b>Approval needed</b>
            <span className="tier high">HIGH</span><span className="pill" style={{ fontSize: 10 }}>Consequential</span>
            <div className="spacer" /><span className="row faint" style={{ fontSize: 12, gap: 5 }}><Clock size={13} />expires in 2:41</span>
          </div>
          <div className="facts">
            <div>Action</div><div>Overwrite a file</div>
            <div>Target</div><div className="mono">Workspace / Q3 / budget.xlsx</div>
            <div>What happens</div><div>The current file (edited <b>today 09:12</b>) is replaced by <span className="mono">budget-new.xlsx</span> (edited yesterday).</div>
            <div>Check</div><div style={{ color: "var(--warn)" }}><TriangleAlert size={13} style={{ verticalAlign: -2 }} /> The file you are replacing is newer than the copy you selected.</div>
            <div>Reversible</div><div>Yes — a backup copy is kept for 30 days</div>
          </div>
          <div className="foot">
            <span className="faint" style={{ fontSize: 12 }}>Approving runs this exact action once. Say <b style={{ color: "var(--text-1)" }}>“yes, replace it”</b> or <b style={{ color: "var(--text-1)" }}>“no”</b>, or use the buttons.</span>
            <div className="spacer" /><span className="btn"><X size={14} />Decline</span><span className="btn primary"><ShieldCheck size={14} />Approve</span>
          </div>
        </div>
        <div className="row" style={{ fontSize: 12, color: "var(--text-3)", marginTop: 4 }}>
          <span className="pill"><Mic size={12} />Heard: “yeah I guess”</span> Not clear enough to approve — ATLAS asks again. A “yes” said before this card appeared never counts.
        </div>
        <div className="appr" style={{ marginTop: 14, borderColor: "rgb(248 113 113 / 0.45)" }}>
          <div className="head" style={{ background: "rgb(248 113 113 / 0.06)" }}>
            <Lock size={16} color="var(--err)" /><b>Delete 12 files permanently</b><span className="tier crit">CRITICAL</span>
            <div className="spacer" /><span className="faint" style={{ fontSize: 12 }}>Not allowed by your settings</span>
          </div>
          <div className="foot" style={{ borderTop: 0 }}>
            <span className="faint" style={{ fontSize: 12 }}>Critical actions are refused. If you allow them in Settings → Presence, each one needs the code shown on its card, typed — never by voice.</span>
          </div>
        </div>
      </div>
    </div>
    <div style={{ position: "absolute", right: 18, bottom: 16 }} className="orbtile"><Orb state="approval" size={96} /></div>
  </div>;
}

function NoticesBoard() {
  const items: [JSX.Element, string, string, string, string][] = [
    [<CircleCheck size={16} />, "var(--ok)", "Mission finished · Prepare the Q3 review pack", "4 of 4 steps · report ready to read", "2 min"],
    [<ShieldAlert size={16} />, "var(--warn)", "Needs your OK · Create “Q3 pack.docx”", "Moderate · the mission is paused until you answer", "6 min"],
    [<Calendar size={16} />, "var(--info)", "Due tomorrow · Send the review to Dana", "Task · high priority", "1 h"],
    [<FileText size={16} />, "var(--accent)", "3 files processed", "PDF summaries saved to Q3/Notes · 2 more similar notices folded", "1 h ×3"],
    [<TriangleAlert size={16} />, "var(--err)", "Mission step failed · Fetch exchange rates", "The provider was unavailable; nothing was changed. Retry or skip.", "Yesterday"],
  ];
  return <div className="board">
    <Rail on={0} />
    <div className="main" style={{ padding: "30px 40px" }}>
      <div className="row"><h1>Home</h1><div className="spacer" /><span className="pill"><Moon size={12} />Quiet hours 22:00–07:00 · off now</span></div>
      <div className="card" style={{ marginTop: 20, width: 600, padding: "16px 18px" }}>
        <div className="row"><Sunrise size={17} color="var(--accent)" /><h3>Morning brief</h3><span className="faint" style={{ fontSize: 12 }}>08:00 · spoken in 20 s</span></div>
        <div className="spoken" style={{ marginTop: 10, fontSize: 14, lineHeight: 1.55 }}>Morning. Three tasks today — the review to Dana is the one with a deadline. One approval is waiting from last night, and the Q3 pack finished.</div>
        <div className="faint" style={{ fontSize: 11, marginTop: 8 }}>From your tasks, reminders, missions and approvals only. No calendar connected, so no meetings are listed.</div>
      </div>
    </div>
    <div className="overlay" style={{ right: 26, top: 22, width: 470, bottom: 26, borderRadius: 16 }}>
      <div className="row" style={{ padding: "14px 16px", borderBottom: "1px solid var(--line-1)" }}>
        <Bell size={16} /><h3>Notifications</h3><div className="spacer" />
        <span className="seg"><span className="on">All</span><span>Missions</span><span>Tasks</span><span>Files</span></span>
      </div>
      <div>{items.map(([ic, col, t, d, w], i) => <div key={i} className="notice">
        <span className="ic" style={{ color: col, background: "var(--bg-3)" }}>{ic}</span>
        <div className="col" style={{ gap: 2, flex: 1 }}><b style={{ fontWeight: 600 }}>{t}</b><span className="faint" style={{ fontSize: 12, lineHeight: 1.4 }}>{d}</span></div>
        <span className="when">{w}</span>
      </div>)}</div>
      <div style={{ padding: "12px 16px", borderTop: "1px solid var(--line-1)", fontSize: 11 }} className="faint">
        Every notice comes from a real event or a rule you set. Repeats are counted, not repeated. Urgent notices may be spoken; nothing is spoken in quiet hours.
      </div>
    </div>
    <div className="toast" style={{ left: 120, bottom: 30 }}>
      <div className="row"><Volume2 size={15} color="var(--accent)" /><b>Reminder · Call the venue</b><div className="spacer" /><span className="faint" style={{ fontSize: 11 }}>now</span></div>
      <div className="faint" style={{ fontSize: 12, marginTop: 4 }}>Spoken: “Quick reminder — call the venue before noon.”</div>
    </div>
  </div>;
}

function Settings({ children, title, sub }: { children: ReactNode; title: string; sub: string }) {
  const nav = ["Companion", "Voice", "Presence", "Desktop", "Reminders & schedule", "Models", "Model routing", "Usage & budgets", "Atlas Forge", "Sibling link", "Permissions", "Memory", "Appearance", "File workspace", "Limits & network", "Data & privacy", "Diagnostics", "Shortcuts", "About"];
  return <div className="board">
    <Rail on={99} />
    <div className="main">
      <div style={{ position: "absolute", left: 0, top: 0, bottom: 0, width: 224, borderRight: "1px solid var(--line-1)", padding: "24px 12px" }}>
        <h1 style={{ fontSize: 21, padding: "0 12px 14px" }}>Settings</h1>
        {nav.map((n) => <div key={n} style={{ padding: "6px 12px", borderRadius: 8, color: n === title ? "var(--text-1)" : "var(--text-2)", background: n === title ? "var(--bg-4)" : "transparent", fontSize: 13.5 }}>{n}{n === "Presence" && <span className="pill accent" style={{ marginLeft: 8, fontSize: 10, padding: "1px 6px" }}>new</span>}</div>)}
      </div>
      <div style={{ position: "absolute", left: 224, right: 0, top: 0, bottom: 0, padding: "28px 70px", overflow: "hidden" }}>
        <div className="row"><h1>{title}</h1><div className="spacer" /></div>
        <p className="faint" style={{ margin: "6px 0 18px" }}>{sub}</p>
        {children}
      </div>
    </div>
  </div>;
}
const S = ({ t, d, c, stack }: { t: string; d: string; c: ReactNode; stack?: boolean }) => <div className={`setting ${stack ? "stack" : ""}`}><div style={{ flex: 1 }}><div className="t">{t}</div><div className="d">{d}</div></div>{c}</div>;

function SettingsBoard() {
  return <Settings title="Presence" sub="Talk to ATLAS from anywhere. Everything here is off until you turn it on, and works on this computer unless it says otherwise.">
    <div className="row" style={{ gap: 14, alignItems: "stretch" }}>
      <div className="col" style={{ flex: 1, gap: 14 }}>
        <div className="card">
          <S t="Private mode" d="Wake word and microphone off, everywhere, until you turn this off. Hiding the orb does not turn the microphone off — this does." c={<span className="switch" />} />
          <S t="Microphone" d="Off now. Shows “on” whenever ATLAS is capturing — wake word or a request." c={<MicDot on={false} />} />
        </div>
        <div className="card">
          <S t="Wake word “ATLAS”" d="Listens on this computer for its name; no audio leaves it or is stored. Downloads a small model (about 18 MB, checked) the first time." c={<span className="switch on" />} />
          <S t="Sensitivity" d="Higher wakes more easily, and by mistake more often. Wakes by mistake today: 0." c={<span className="seg"><span>Low</span><span className="on">Medium</span><span>High</span></span>} />
          <S t="Talk shortcut" d="Works from any app. Press to talk; also works inside ATLAS." c={<span className="row" style={{ gap: 4 }}><span className="kbd">Ctrl</span><span className="kbd">Shift</span><span className="kbd">Space</span><span className="pill ok" style={{ marginLeft: 6 }}>Registered</span></span>} />
          <S stack t="Conversation mode" d="Hands-free sends when you stop talking; review first leaves the words in the box. Switches at once." c={<span className="seg"><span className="on">Hands-free</span><span>Push-to-talk</span><span>Review first</span><span>Private</span></span>} />
          <S t="Interrupt by talking" d="Speak over ATLAS to stop it and say something else." c={<span className="switch on" />} />
        </div>
      </div>
      <div className="col" style={{ flex: 1, gap: 14 }}>
        <div className="card">
          <S t="Voice" d="How ATLAS speaks." c={<span className="seg"><span className="on"><Cpu size={11} style={{ verticalAlign: -1 }} /> This computer</span><span><Cloud size={11} style={{ verticalAlign: -1 }} /> Neural (cloud)</span></span>} />
          <S t="Spoken replies" d="Short and natural; the written answer is always complete." c={<span className="seg"><span>Brief</span><span className="on">Balanced</span><span>Full</span></span>} />
          <S t="Personality" d="Friendly, occasionally witty — never during serious moments." c={<span className="seg"><span>Calm</span><span className="on">Friendly</span><span>Formal</span></span>} />
          <S t="Call me" d="Left empty, ATLAS uses no name. It never guesses one." c={<span className="btn" style={{ minWidth: 140, color: "var(--text-3)" }}>Optional</span>} />
        </div>
        <div className="card">
          <S stack t="Thinking" d="Which models answer. Uses your Model routing tiers; Local never leaves this computer. Never steps up to a paid model without saying so." c={<span className="seg"><span>Fast</span><span className="on">Standard</span><span>Heavy</span><span>Local</span><span>Manual</span></span>} />
          <S t="Floating orb" d="Over every app, only when ATLAS is not in front, or off." c={<span className="seg"><span>Off</span><span className="on">When away</span><span>Always</span></span>} />
          <S t="Desktop awareness" d="What ATLAS may know about your screen." c={<span className="pill accent"><Eye size={12} />App name · tasks</span>} />
        </div>
      </div>
    </div>
  </Settings>;
}

function PrivacyBoard() {
  return <Settings title="Presence" sub="What stays on this computer, what leaves it, and when.">
    <div className="card" style={{ padding: "6px 6px 2px" }}>
      <table className="flow">
        <thead><tr><th style={{ width: 200 }}>What</th><th>Stays on this computer</th><th>Leaves it — only if you turned it on</th></tr></thead>
        <tbody>
          <tr><td><Eye size={13} style={{ verticalAlign: -2 }} /> Listening for “ATLAS”</td><td>All of it. Audio is analysed in memory and dropped; nothing recorded.</td><td className="faint">Never</td></tr>
          <tr><td><Mic size={13} style={{ verticalAlign: -2 }} /> Your request (speech)</td><td>Turned into text by Whisper on this computer.</td><td className="faint">Never as audio</td></tr>
          <tr><td><MessageSquare size={13} style={{ verticalAlign: -2 }} /> Your request (text)</td><td>With “Local” thinking, everything.</td><td>Sent to the AI provider you chose (Claude, OpenAI, OpenRouter, Mistral, Cerebras).</td></tr>
          <tr><td><Volume2 size={13} style={{ verticalAlign: -2 }} /> ATLAS’s spoken reply</td><td>The voice on this computer (default).</td><td>The reply text goes to the neural voice provider, if you chose one.</td></tr>
          <tr><td><ScanEye size={13} style={{ verticalAlign: -2 }} /> Your screen</td><td>Not looked at unless you ask.</td><td>One picture, with that one message, after a countdown you can cancel. Not kept.</td></tr>
          <tr><td><Monitor size={13} style={{ verticalAlign: -2 }} /> The app you are using</td><td>Off by default.</td><td>The app’s name (and title, if you allow it), with your requests.</td></tr>
          <tr><td><Lock size={13} style={{ verticalAlign: -2 }} /> Keys</td><td>In the system’s credential store only (Windows Credential Manager).</td><td>Only to the provider they belong to. Never in settings files, logs or the window.</td></tr>
        </tbody>
      </table>
    </div>
    <div className="overlay" style={{ position: "relative", marginTop: 18, width: 560, padding: "18px 20px" }}>
      <div className="row"><Cloud size={17} color="var(--accent)" /><h3>Use a neural voice from the cloud?</h3></div>
      <p className="dim" style={{ lineHeight: 1.55, margin: "10px 0" }}>
        The text of each spoken reply will be sent to <b>[the voice service you pick]</b> to be turned into speech, billed to your own account with them.
        Your microphone audio is never sent. If the service fails, ATLAS uses the voice on this computer.
      </p>
      <p className="faint" style={{ fontSize: 11, margin: "0 0 12px" }}>Sample wording: which service ATLAS offers is decided in Phase G, with sourced prices.</p>
      <div className="row"><span className="btn ghost">Keep the local voice</span><div className="spacer" /><span className="btn">Preview a voice</span><span className="btn primary">Use the neural voice</span></div>
    </div>
  </Settings>;
}

const BOARDS: Record<string, () => JSX.Element> = {
  states: StatesBoard, desktop: DesktopBoard, conversation: ConversationBoard, approval: ApprovalBoard,
  notices: NoticesBoard, settings: SettingsBoard, privacy: PrivacyBoard,
};
const name = new URLSearchParams(location.search).get("board") || "states";
const Board = BOARDS[name] ?? StatesBoard;
createRoot(document.getElementById("root")!).render(<Board />);
