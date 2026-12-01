/**
 * Visual QA harness: the real Projects page and project workspace, with the Tauri IPC answered from
 * fixed sample records (parsed by the app's real schemas). Nothing here ships in the app.
 */
import "@/styles/globals.css";
import * as Tooltip from "@radix-ui/react-tooltip";
import { createRoot } from "react-dom/client";
import { ProjectsPage } from "@/features/projects/Projects";
import { sampleOverview, sampleProject } from "./project-sample";

declare global {
  interface Window {
    __TAURI_INTERNALS__: unknown;
  }
}
const empty = new URLSearchParams(location.search).get("empty") === "1";
const second = { ...sampleProject, id: "p2", name: "Kitchen renovation", brief: "", instructions: "", description: "Quotes, layout and a budget for the new kitchen.", conversation_count: 2, memory_count: 0 };
let cb = 0;
window.__TAURI_INTERNALS__ = {
  transformCallback: () => ++cb,
  invoke: async (cmd: string) => {
    if (cmd === "projects_list") return empty ? [] : [sampleProject, second];
    if (cmd === "project_overview") return sampleOverview;
    return null;
  },
};
createRoot(document.getElementById("root")!).render(
  <Tooltip.Provider>
    <div className="h-full bg-bg-1 text-text-1">
      <ProjectsPage />
    </div>
  </Tooltip.Provider>,
);
