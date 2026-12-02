"use client";

// The advisor disclaimer, worded once in safety/disclaimer.json and served by the API.

import { InfoIcon } from "lucide-react";

import { useDisclaimer } from "@/lib/hooks";

/** On every screen that shows a plan, recommendation or dollar amount. */
export function PlanDisclaimer({ className = "" }: { className?: string }) {
  const { data } = useDisclaimer();
  if (!data) return null;
  return (
    <p role="note" className={`flex items-start gap-2 text-[0.8rem] leading-relaxed text-muted-foreground ${className}`}>
      <InfoIcon className="mt-0.5 size-3.5 shrink-0 text-primary" aria-hidden />
      {data.plan_screen}
    </p>
  );
}

/** Next to take-home pay, plan cost and contribution figures. */
export function EstimateNote() {
  const { data } = useDisclaimer();
  return data ? <p className="text-xs text-muted-foreground">{data.estimate_note}</p> : null;
}

/** Under each agent answer in the chat panel. */
export function ChatFooter() {
  const { data } = useDisclaimer();
  return data ? <p className="text-xs text-muted-foreground">{data.chat_footer}</p> : null;
}
