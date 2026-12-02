"use client";

// When the plan is waiting on something about your pay that no document states (how often you
// are paid, your salary, your start date), ask for it here instead of sending you to look for
// the right box on another screen. Saves to the same profile keys as the Documents screen's Pay card.

import { useState } from "react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { saveProfile } from "@/lib/api";
import { PAY_FREQUENCY } from "@/lib/format";
import { refreshAll, useApiStatus, useQuizOptions } from "@/lib/hooks";
import type { Plan, Profile } from "@/lib/types";

/** The values the Pay card holds, by the name a waiting section gives them. */
export const PAY_FIELDS = ["offer.pay_frequency", "offer.annual_salary", "offer.start_date"];

/** Which pay values some section is waiting on: no document states them, or two documents disagree. */
export function missingPay(plan: Plan) {
  const waiting = Object.values(plan.sections).flatMap((section) =>
    section?.status === "blocked" ? section.missing.filter((m) => m.reason === "not_found" || m.reason === "conflict") : [],
  );
  return {
    needed: PAY_FIELDS.filter((name) => waiting.some((m) => m.name === name)),
    disagree: waiting.some((m) => m.reason === "conflict" && PAY_FIELDS.includes(m.name)),
  };
}

export function MissingPay({ plan }: { plan: Plan }) {
  const { needed, disagree } = missingPay(plan);
  const options = useQuizOptions();
  const readOnly = useApiStatus() === "stub";
  const [draft, setDraft] = useState({ frequency: "", salary: "", start: "" });
  const [busy, setBusy] = useState(false);
  if (needed.length === 0 || readOnly) return null;

  const asks = (name: string) => needed.includes(name);
  const changes: Partial<Profile> = {
    ...(draft.frequency && { pay_frequency: draft.frequency }),
    ...(draft.salary !== "" && Number(draft.salary) >= 0 && { annual_salary: Number(draft.salary) }),
    ...(draft.start && { start_date: draft.start }),
  };

  async function save() {
    setBusy(true);
    try {
      await saveProfile(changes);
      await refreshAll();
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Could not save that.");
    }
    setBusy(false);
  }

  return (
    <section id="missing-pay" className="space-y-3 rounded-2xl border border-primary/25 bg-accent/70 px-5 py-4">
      <h2 className="text-sm font-semibold">{disagree ? "Your documents disagree. Which is right?" : "Not in your documents"}</h2>
      <div className="flex flex-wrap items-end gap-3">
        {asks("offer.pay_frequency") && (
          <div className="space-y-1.5">
            <Label>How often you are paid</Label>
            <Select value={draft.frequency} onValueChange={(frequency) => setDraft({ ...draft, frequency })}>
              <SelectTrigger className="w-56 bg-card capitalize" aria-label="How often you are paid">
                <SelectValue placeholder="Choose" />
              </SelectTrigger>
              <SelectContent>
                {(options.data?.pay_frequencies ?? []).map((name) => (
                  <SelectItem key={name} value={name} className="capitalize">
                    {PAY_FREQUENCY[name] ?? name}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>
        )}
        {asks("offer.annual_salary") && (
          <div className="space-y-1.5">
            <Label htmlFor="missing-salary">Annual salary ($)</Label>
            <Input id="missing-salary" type="number" min={0} step="any" inputMode="decimal" className="w-40 bg-card"
              value={draft.salary} onChange={(event) => setDraft({ ...draft, salary: event.target.value })} />
          </div>
        )}
        {asks("offer.start_date") && (
          <div className="space-y-1.5">
            <Label htmlFor="missing-start">Start date</Label>
            <Input id="missing-start" type="date" className="w-44 bg-card"
              value={draft.start} onChange={(event) => setDraft({ ...draft, start: event.target.value })} />
          </div>
        )}
        <Button disabled={busy || Object.keys(changes).length === 0} onClick={save}>
          Save
        </Button>
      </div>
    </section>
  );
}
