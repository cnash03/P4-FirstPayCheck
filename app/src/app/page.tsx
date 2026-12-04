"use client";

// Home: the four steps and how far along you are.

import { ArrowRightIcon, CheckIcon, ChevronRightIcon } from "lucide-react";
import Link from "next/link";

import { Button } from "@/components/ui/button";
import { PAY_FREQUENCY, usd } from "@/lib/format";
import { usePlan } from "@/lib/hooks";

export default function HomePage() {
  const { data: plan } = usePlan();
  const ready = plan?.ready;
  const started = !!ready && ready.documents > 0;
  const steps = [
    {
      href: "/documents",
      title: "Upload and confirm your documents",
      done: !!ready && ready.fields_total > 0 && ready.fields_confirmed === ready.fields_total,
      status: started ? `${ready.fields_confirmed} of ${ready.fields_total}` : null,
    },
    { href: "/quiz", title: "Answer six questions", done: !!ready?.quiz, status: null },
    { href: "/dashboard", title: "See your plan", done: false, status: null },
    { href: "/checklist", title: "Work through the checklist", done: false, status: null },
  ];
  const next = steps.find((step) => !step.done) ?? steps[2];
  const pay = plan?.sections.paycheck.status === "ok" ? plan.sections.paycheck.result : null;

  return (
    <div className="mx-auto max-w-2xl space-y-8 pt-8">
      <section className="animate-rise space-y-5">
        <h1 className="text-5xl leading-[1.08] font-semibold tracking-tight">
          Know your first paycheck before it arrives
        </h1>
        <Button asChild size="lg" className="group">
          <Link href={next.href}>
            {started ? "Continue" : "Start"}
            <ArrowRightIcon className="transition-transform group-hover:translate-x-0.5" aria-hidden />
          </Link>
        </Button>
      </section>

      {pay && (
        <Link
          href="/dashboard"
          className="group flex items-center justify-between gap-4 rounded-2xl bg-card px-6 py-5 shadow-card transition-shadow hover:shadow-raised"
        >
          <div>
            <p className="text-4xl font-semibold tracking-tight tabular-nums">{usd(pay.net_pay)}</p>
            <p className="text-sm text-muted-foreground">
              take-home, {PAY_FREQUENCY[pay.pay_frequency] ?? pay.pay_frequency}
            </p>
          </div>
          <ChevronRightIcon className="size-5 text-muted-foreground transition-transform group-hover:translate-x-0.5" aria-hidden />
        </Link>
      )}

      <ol className="overflow-hidden rounded-2xl bg-card shadow-card">
        {steps.map((step, i) => (
          <li key={step.href} className="border-b last:border-b-0">
            <Link href={step.href} className="group flex items-center gap-4 px-5 py-4 transition-colors hover:bg-muted/60">
              <span
                className={`grid size-7 shrink-0 place-items-center rounded-full text-xs font-semibold ${
                  step.done
                    ? "bg-success text-white"
                    : step === next
                      ? "bg-primary text-primary-foreground"
                      : "bg-muted text-muted-foreground"
                }`}
              >
                {step.done ? <CheckIcon className="size-3.5" aria-label="Done" /> : i + 1}
              </span>
              <span className="flex-1 font-medium">{step.title}</span>
              {step.status && !step.done && (
                <span className="text-sm text-muted-foreground tabular-nums">{step.status}</span>
              )}
              <ChevronRightIcon className="size-4 shrink-0 text-muted-foreground transition-transform group-hover:translate-x-0.5" aria-hidden />
            </Link>
          </li>
        ))}
      </ol>
    </div>
  );
}
