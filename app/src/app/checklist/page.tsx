"use client";

// Step 4: the enrollment deadline with the page it came from, and what is left to do.

import { CalendarDaysIcon, CheckIcon } from "lucide-react";
import { mutate } from "swr";
import { toast } from "sonner";

import Link from "next/link";

import { PageHeader } from "@/components/page-header";
import { PageLink, parseCite } from "@/components/page-link";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Progress } from "@/components/ui/progress";
import { Skeleton } from "@/components/ui/skeleton";
import { saveProfile } from "@/lib/api";
import { daysUntil, longDate, usdShort } from "@/lib/format";
import { useApiStatus, usePlan } from "@/lib/hooks";
import type { ChecklistItem, DatedField, Plan } from "@/lib/types";
import { cn } from "@/lib/utils";

function Cite({ cite }: { cite?: string | null }) {
  const page = cite ? parseCite(cite) : null;
  return page ? <PageLink doc={page.doc} page={page.page} /> : null;
}

function countdown(days: number) {
  if (days > 1) return `${days} days left`;
  if (days === 1) return "1 day left";
  if (days === 0) return "Due today";
  return days === -1 ? "Passed 1 day ago" : `Passed ${-days} days ago`;
}

function Deadline({ field }: { field: DatedField }) {
  const date = String(field.value);
  return (
    <div className="flex flex-col justify-between gap-6 rounded-2xl bg-primary p-6 text-primary-foreground shadow-card">
      <p className="flex items-center gap-2 text-sm font-medium text-white/85">
        <CalendarDaysIcon className="size-4" aria-hidden />
        Enrollment deadline
      </p>
      <div>
        <p className="text-4xl font-semibold tracking-tight">{longDate(date)}</p>
        <p className="mt-1 text-white/85">{countdown(daysUntil(date))}</p>
      </div>
      <div className="flex flex-wrap items-center gap-2 text-sm">
        {field.doc && field.page && <PageLink doc={field.doc} page={field.page} />}
        {field.status !== "confirmed" && <span className="text-white/85">Not confirmed yet</span>}
      </div>
    </div>
  );
}

function detail(item: ChecklistItem) {
  if (item.id === "health_plan" && item.plan) return item.plan;
  if (item.id === "401k" && item.full_match_per_year != null) return `Full match at ${usdShort(item.full_match_per_year)} a year`;
  return null;
}

function Items({ plan, readOnly }: { plan: Plan; readOnly: boolean }) {
  const done = plan.profile.checklist_done;

  // Tick at once on screen, then save; the tick goes back if saving fails.
  async function toggle(id: string, checked: boolean) {
    const next = checked ? [...done, id] : done.filter((d) => d !== id);
    const withTicks = (current: Plan): Plan => ({
      ...current,
      profile: { ...current.profile, checklist_done: next },
      checklist: {
        ...current.checklist,
        items: current.checklist.items.map((item) => (item.id === id ? { ...item, done: checked } : item)),
      },
    });
    try {
      await mutate<Plan>(
        "/plan",
        async (current) => {
          await saveProfile({ checklist_done: next });
          return current && withTicks(current);
        },
        { optimisticData: (current) => (current ? withTicks(current) : plan), rollbackOnError: true, revalidate: true },
      );
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Could not save that.");
    }
  }

  return (
    <ul>
      {plan.checklist.items.map((item) => (
        <li key={item.id} className="flex items-start gap-3.5 rounded-xl px-3 py-3 transition-colors hover:bg-muted/70">
          {item.auto ? (
            <span
              className={cn(
                "mt-0.5 grid size-5 shrink-0 place-items-center rounded-full",
                item.done ? "bg-success text-white" : "border border-input bg-card",
              )}
              aria-label={item.done ? "Done" : "Not done yet"}
            >
              {item.done && <CheckIcon className="size-3" aria-hidden />}
            </span>
          ) : (
            <Checkbox
              id={`item-${item.id}`}
              className="mt-0.5 size-5 rounded-full"
              checked={item.done}
              disabled={readOnly}
              onCheckedChange={(checked) => toggle(item.id, checked === true)}
            />
          )}
          <div className="min-w-0 flex-1 space-y-0.5">
            <label
              htmlFor={item.auto ? undefined : `item-${item.id}`}
              className={cn("text-sm font-medium transition-colors", item.done && "text-muted-foreground line-through")}
            >
              {item.label}
            </label>
            {detail(item) && <p className="text-xs text-muted-foreground">{detail(item)}</p>}
          </div>
          <Cite cite={item.cite} />
        </li>
      ))}
    </ul>
  );
}

export default function ChecklistPage() {
  const { data: plan } = usePlan();
  const readOnly = useApiStatus() === "stub";
  const items = plan?.checklist.items ?? [];
  const finished = items.filter((item) => item.done).length;
  return (
    <>
      <PageHeader title="Checklist" />
      {!plan ? (
        <Skeleton className="h-80 w-full rounded-2xl" />
      ) : (
        <div className="grid grid-cols-1 items-start gap-6 lg:grid-cols-5">
          <div className="space-y-6 lg:col-span-2">
            {plan.checklist.deadline ? (
              <Deadline field={plan.checklist.deadline} />
            ) : (
              <div className="space-y-1 rounded-2xl bg-card p-6 shadow-card">
                <p className="text-sm text-muted-foreground">Enrollment deadline</p>
                <p className="text-xl font-semibold">Not found</p>
                <p className="text-sm text-muted-foreground">Not in your documents.</p>
                <Button asChild size="sm" variant="outline" className="mt-2">
                  <Link href="/documents#typed-deadline">Type it in</Link>
                </Button>
              </div>
            )}
            {plan.checklist.start_date && (
              <div className="space-y-1 rounded-2xl bg-card p-6 shadow-card">
                <p className="text-sm text-muted-foreground">Start date</p>
                <p className="text-xl font-semibold">{longDate(String(plan.checklist.start_date.value))}</p>
                {plan.checklist.start_date.doc && plan.checklist.start_date.page && (
                  <PageLink doc={plan.checklist.start_date.doc} page={plan.checklist.start_date.page} />
                )}
              </div>
            )}
          </div>

          <section className="rounded-2xl bg-card shadow-card lg:col-span-3">
            <header className="space-y-3 px-6 pt-6 pb-2">
              <div className="flex items-baseline justify-between gap-3">
                <h2 className="text-[1.1rem] font-semibold">To do</h2>
                <p className="text-sm font-medium text-muted-foreground tabular-nums">
                  {finished} of {items.length}
                </p>
              </div>
              <Progress value={items.length ? (100 * finished) / items.length : 0} className="h-1.5" />
            </header>
            <div className="px-3 pb-3">
              <Items plan={plan} readOnly={readOnly} />
            </div>
          </section>
        </div>
      )}
    </>
  );
}
