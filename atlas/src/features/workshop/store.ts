import { create } from "zustand";
import type { WorkshopLayout } from "@/lib/schemas";

/**
 * Workshop state that must survive leaving the page and coming back: which scope is open and the
 * layouts already loaded (saved to the core as they change, unless "Remember layouts" is off, in
 * which case they live here until ATLAS closes). The camera session is deliberately NOT kept here:
 * leaving the Workshop stops hand tracking.
 */
interface WorkshopStore {
  scope: string;
  setScope: (s: string) => void;
  layouts: Record<string, WorkshopLayout>;
  setLayout: (l: WorkshopLayout) => void;
}

export const useWorkshop = create<WorkshopStore>((set) => ({
  scope: "workspace",
  setScope: (scope) => set({ scope }),
  layouts: {},
  setLayout: (l) => set((st) => ({ layouts: { ...st.layouts, [l.scope]: l } })),
}));
