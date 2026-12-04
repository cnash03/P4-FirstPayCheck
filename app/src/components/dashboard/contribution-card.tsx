"use client";

// Where each saved dollar goes first: the savings goal split across accounts, in order.

import { usd } from "@/lib/format";
import type { Plan } from "@/lib/types";

import { Callout, Control, Figure, Notes, SectionCard, Warnings } from "./parts";
import type { Dashboard } from "./use-dashboard";

export function ContributionCard({ plan, dashboard, className }: { plan: Plan; dashboard: Dashboard; className?: string }) {
  const goal = plan.controls.savings_goal_per_check;
  return (
    <SectionCard
      id="savings"
      title="Where each saved dollar goes first"
      section={plan.sections.contribution_order}
      className={className}
    >
      {(result) => (
        <>
          <Control
            id="goal"
            label="Savings goal"
            value={goal}
            max={3000}
            step={25}
            coarse={100}
            fine={5}
            prefix="$"
            suffix="a check"
            onPreview={(value) => dashboard.preview({ savings_goal_per_check: value })}
            onCommit={(value) => dashboard.commit({ savings_goal_per_check: value })}
          />

          <Callout>
            <strong>Company match:</strong> {usd(result.match_per_check)} a check ({usd(result.match_per_year)} a year).
            The full match takes {usd(result.full_match_contribution_per_year)} a year from you (
            {result.full_match_contribution_percent}% of pay).
          </Callout>

          <ol className="space-y-2">
            {result.steps.map((step) => (
              <li key={step.id} className={`flex gap-3 rounded-xl border border-border p-3.5 ${step.per_check === 0 ? "opacity-55" : ""}`}>
                <span className="flex size-6 shrink-0 items-center justify-center rounded-full bg-primary text-xs font-semibold text-primary-foreground">
                  {step.step}
                </span>
                <div className="min-w-0 flex-1">
                  <p className="text-sm font-medium">{step.label}</p>
                  {step.note && <p className="text-xs text-muted-foreground">{step.note}</p>}
                </div>
                <div className="text-right">
                  <p className="text-sm font-semibold"><Figure value={usd(step.per_check)} /></p>
                  <p className="text-xs text-muted-foreground tabular-nums">{usd(step.per_year)} a year</p>
                </div>
              </li>
            ))}
          </ol>

          {result.left_over_per_check > 0 && (
            <p className="text-sm text-muted-foreground">Left over: {usd(result.left_over_per_check)} a check</p>
          )}
          <Warnings warnings={result.warnings} />
          <Notes
            notes={[
              plan.controls.hsa?.eligible
                ? `Take-home uses your own settings: ${usd(plan.controls.retirement_401k.per_year ?? 0)} a year to the 401(k) and ${usd(plan.controls.hsa.per_year ?? 0)} to the HSA. This order is advice; change those two under Take-home.`
                : `Take-home uses your 401(k) setting of ${usd(plan.controls.retirement_401k.per_year ?? 0)} a year. The extra 401(k) step is not taken out of it.`,
            ]}
          />
        </>
      )}
    </SectionCard>
  );
}
