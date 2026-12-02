"use client";

// Data hooks: one SWR key per API path, cached in memory for the page's lifetime.

import { useSyncExternalStore } from "react";
import useSWR, { mutate } from "swr";

import { get, getMe, getStatus, subscribeToStatus, type ApiStatus, type Me } from "./api";
import type { Disclaimer, DocumentInfo, Field, GlossaryTerm, Plan, Profile, QuizOptions } from "./types";

export const usePlan = () => useSWR<Plan>("/plan", get);
export const useFields = () => useSWR<Field[]>("/fields", get);
export const useDocuments = () => useSWR<DocumentInfo[]>("/documents", get);
export const useProfile = () => useSWR<Profile>("/profile", get);
export const useQuizOptions = () => useSWR<QuizOptions>("/quiz/options", get);
export const useDisclaimer = () => useSWR<Disclaimer>("/disclaimer", get, { revalidateOnFocus: false });
export const useGlossary = () =>
  useSWR<{ terms: GlossaryTerm[] }>("/glossary", get, { revalidateOnFocus: false });

/** Whether sign-in is on and who is signed in. */
export const useMe = () => useSWR<Me>("me", getMe, { revalidateOnFocus: false });

/** Refetch everything a write can change: documents, fields, the profile and the plan. */
export const refreshAll = () =>
  Promise.all(["/documents", "/fields", "/profile", "/plan"].map((key) => mutate(key)));

/** "live" once a request reached the API, "stub" once one could not. */
export function useApiStatus(): ApiStatus {
  return useSyncExternalStore(subscribeToStatus, getStatus, () => "unknown");
}
