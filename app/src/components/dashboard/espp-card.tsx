"use client";

// The stock purchase plan: money in, the built-in gain from the discount, and the cautions.
// It never says "always buy": the calculator's cautions are shown with the numbers.

import { TriangleAlertIcon } from "lucide-react";

import { usd } from "@/lib/format";
import type { EsppResult, Plan } from "@/lib/types";

import { Callout, Control, Notes, SectionCard, Stat } from "./parts";
import type { Dashboard } from "./use-dashboard";

function months(n: number) {
  return n === 1 ? "1 month" : `${n} months`;
}

function Figures({ result }: { result: EsppResult }) {
  return (
    <div className="grid grid-cols-2 gap-2">
      <Stat label="From each check" value={usd(result.per_check)} />
      <Stat label={`Per ${months(result.offering_period_months)} period`} value={usd(result.per_offering_period)} />
      <Stat label="Built-in gain per period" value={usd(result.built_in_gain_per_period)} note="If the price holds" />
      <Stat label="Return on money in" value={`${result.built_in_return_percent}%`} />
    </div>
  );
}

export function EsppCard({ plan, dashboard, className }: { plan: Plan; dashboard: Dashboard; className?: string }) {
  const section = plan.sections.espp;
  const example = section.status === "ok" ? section.example : undefined;
  const discount = section.inputs.find((input) => input.name === "espp.discount_percent")?.value;
  const max = plan.controls.espp_max_percent ?? 15;
  // Also shown when the calculator refuses the saved percent (the plan's cap was lowered since), so it can be brought down.
  const control = (
    <Control
      id="espp"
      label="Your contribution"
      value={plan.controls.espp_percent}
      max={max}
      step={1}
      coarse={5}
      fine={0.5}
      suffix="% of pay"
      marks={[{ value: max, label: `Max ${max}%` }]}
      detail="After tax"
      onPreview={(value) => dashboard.preview({ espp_percent: value })}
      onCommit={(value) => dashboard.commit({ espp_percent: value })}
    />
  );
  return (
    <SectionCard
      id="stock"
      title="Stock purchase plan (ESPP)"
      description="Buying company shares at a discount, out of your paycheck"
      section={section}
      className={className}
      repair={control}
    >
      {(result) => {
        const serious = result.cautions.filter((c) => result.hard_case_triggers.includes(c.id));
        return (
        <>
          <dl className="grid grid-cols-2 gap-x-4 gap-y-1 text-sm">
            <dt className="text-muted-foreground">Discount</dt>
            <dd className="text-right font-medium">{typeof discount === "number" ? `${discount}%` : "Not stated"}</dd>
            <dt className="text-muted-foreground">Lookback</dt>
            <dd className="text-right font-medium">{result.lookback ? "Yes" : "No"}</dd>
            <dt className="text-muted-foreground">Holding period</dt>
            <dd className="text-right font-medium">
              {result.holding_period_months == null
                ? "Not stated"
                : result.holding_period_months === 0
                  ? "None"
                  : months(result.holding_period_months)}
            </dd>
          </dl>

          {control}

          {example ? (
            <>
              <p className="text-sm font-medium">Example at {example.contribution_percent}% of pay</p>
              <Figures result={example} />
            </>
          ) : (
            <Figures result={result} />
          )}

          {serious.length > 0 && (
            <ul className="space-y-1.5 text-sm">
              {serious.map((caution) => (
                <li key={caution.id} className="flex items-start gap-2">
                  <TriangleAlertIcon className="mt-0.5 size-4 shrink-0 text-amber-600" aria-label="Important" />
                  <span className="font-medium">{caution.message}</span>
                </li>
              ))}
            </ul>
          )}
          <Callout>
            <strong>Rule of thumb:</strong> {result.rule_of_thumb}
          </Callout>
          <Notes notes={result.cautions.filter((c) => !result.hard_case_triggers.includes(c.id)).map((c) => c.message)} />
        </>
        );
      }}
    </SectionCard>
  );
}
