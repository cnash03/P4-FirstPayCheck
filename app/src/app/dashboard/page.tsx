"use client";

// Step 3: the plan. Every figure on this screen is a calculator's output, shown unchanged.

import { ArrowRightIcon } from "lucide-react";
import Link from "next/link";

import { BonusCard } from "@/components/dashboard/bonus-card";
import { ContributionCard } from "@/components/dashboard/contribution-card";
import { EsppCard } from "@/components/dashboard/espp-card";
import { HealthPlansCard } from "@/components/dashboard/health-plans-card";
import { MissingPay } from "@/components/dashboard/missing-pay";
import { RsuCard } from "@/components/dashboard/rsu-card";
import { TimelineCard } from "@/components/dashboard/timeline-card";
import { SplitCard } from "@/components/dashboard/split-card";
import { TakeHomeCard } from "@/components/dashboard/take-home-card";
import { useDashboard } from "@/components/dashboard/use-dashboard";
import { EstimateNote } from "@/components/disclaimer";
import { PageHeader } from "@/components/page-header";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import type { Plan } from "@/lib/types";

const SECTIONS = [
  ["take-home", "Take-home"],
  ["split", "Paycheck split"],
  ["bonus", "Bonuses"],
  ["timeline", "When it arrives"],
  ["health", "Health plans"],
  ["savings", "Savings order"],
  ["stock", "Stock purchase"],
  ["rsu", "RSUs"],
];

function NextStep({ ready, hasPay }: { ready: Plan["ready"]; hasPay: boolean }) {
  const step =
    ready.documents === 0
      ? hasPay
        ? null // everything was typed in instead
        : { text: "No documents yet", href: "/documents", action: "Upload" }
      : ready.fields_confirmed < ready.fields_total
        ? {
            text: `${ready.fields_total - ready.fields_confirmed} values not confirmed yet`,
            href: "/documents",
            action: "Confirm",
          }
        : !ready.quiz
          ? { text: "Quiz not finished", href: "/quiz", action: "Finish" }
          : null;
  if (!step) return null;
  return (
    <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-primary/25 bg-accent/70 px-5 py-4">
      <p className="text-sm font-medium">{step.text}</p>
      <Button asChild size="sm">
        <Link href={step.href}>{step.action}</Link>
      </Button>
    </div>
  );
}

export default function DashboardPage() {
  const dashboard = useDashboard();
  const { plan } = dashboard;
  return (
    <>
      <PageHeader title="Your plan">
        <EstimateNote />
      </PageHeader>
      {!plan ? (
        <div className="grid gap-6 lg:grid-cols-5">
          <Skeleton className="h-[30rem] rounded-2xl lg:col-span-3" />
          <Skeleton className="h-[30rem] rounded-2xl lg:col-span-2" />
        </div>
      ) : (
        <>
          <NextStep ready={plan.ready} hasPay={plan.sections.paycheck.status === "ok"} />
          <MissingPay plan={plan} />
          <nav
            aria-label="Sections of your plan"
            className="sticky top-[7.75rem] z-10 flex w-fit max-w-full gap-1 overflow-x-auto rounded-full bg-card/90 p-1 shadow-card backdrop-blur lg:top-[4.75rem]"
          >
            {SECTIONS.filter(
              ([id]) =>
                (id !== "stock" || plan.controls.espp_offered) &&
                (id !== "bonus" || plan.sections.bonus) &&
                (id !== "timeline" || plan.sections.timeline) &&
                (id !== "rsu" || plan.sections.rsu),
            ).map(([id, label]) => (
              <a
                key={id}
                href={`#${id}`}
                className="rounded-full px-3 py-1.5 text-sm font-medium whitespace-nowrap text-muted-foreground transition-colors hover:bg-muted hover:text-foreground"
              >
                {label}
              </a>
            ))}
          </nav>
          <div className="grid grid-cols-1 items-start gap-6 lg:grid-cols-5">
            <TakeHomeCard plan={plan} dashboard={dashboard} className="lg:col-span-3" />
            <div className="space-y-6 lg:col-span-2">
              <SplitCard plan={plan} />
              {plan.sections.bonus && <BonusCard section={plan.sections.bonus} />}
            </div>
            {plan.sections.timeline && <TimelineCard section={plan.sections.timeline} className="lg:col-span-5" />}
            <HealthPlansCard plan={plan} dashboard={dashboard} className="lg:col-span-5" />
            <ContributionCard plan={plan} dashboard={dashboard} className="lg:col-span-3" />
            <div className="space-y-6 lg:col-span-2">
              {plan.controls.espp_offered && <EsppCard plan={plan} dashboard={dashboard} />}
              {plan.sections.rsu && <RsuCard section={plan.sections.rsu} />}
            </div>
          </div>
          <div className="flex justify-end">
            <Button asChild size="lg" className="group">
              <Link href="/checklist">
                Next
                <ArrowRightIcon className="transition-transform group-hover:translate-x-0.5" aria-hidden />
              </Link>
            </Button>
          </div>
        </>
      )}
    </>
  );
}
