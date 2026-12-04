"use client";

// The dashboard's plan and its what-if controls.
//
// Dragging a control asks the API for the plan with that one profile key changed (nothing
// saved), so the numbers follow the slider. Letting go saves the choice to the profile.
// With the API off, the 401(k) slider still moves, from pre-computed stub stops.

import { useCallback, useState } from "react";
import useSWR, { mutate } from "swr";
import { toast } from "sonner";

import { getStatus, saveProfile, whatIf } from "@/lib/api";
import { usePlan } from "@/lib/hooks";
import type { Plan, WhatIf } from "@/lib/types";

export type Dashboard = {
  plan: Plan | undefined;
  loading: boolean;
  /** While dragging: show the plan with these changes. */
  preview: (changes: WhatIf) => void;
  /** On release: save the changes to the profile. */
  commit: (changes: WhatIf) => void;
};

export function useDashboard(): Dashboard {
  const saved = usePlan();
  const [draft, setDraft] = useState<WhatIf | null>(null);
  const previewed = useSWR(draft ? ["/plan/what-if", draft] : null, ([, changes]) => whatIf(changes), {
    keepPreviousData: true,
    revalidateOnFocus: false,
  });

  const preview = useCallback((changes: WhatIf) => setDraft((current) => ({ ...current, ...changes })), []);

  const commit = useCallback(async (changes: WhatIf) => {
    setDraft((current) => ({ ...current, ...changes }));
    if (getStatus() === "stub") return; // nothing to save to: keep showing the what-if
    try {
      await saveProfile(changes);
      await mutate("/plan");
      await mutate("/profile");
      setDraft(null);
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Could not save that choice.");
    }
  }, []);

  return {
    plan: (draft && previewed.data) || saved.data,
    loading: saved.isLoading,
    preview,
    commit,
  };
}
