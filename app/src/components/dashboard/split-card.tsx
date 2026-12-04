"use client";

// The paycheck split: take-home divided into bills, debt, savings and investing.
// The four parts come from the engine and add up to net pay.

import { usd } from "@/lib/format";
import type { Plan, SplitBucket } from "@/lib/types";

import { Notes, SectionCard, Swatch, Warnings } from "./parts";

// Block order and colours: fixed per bucket, in the chart palette's order.
const BUCKETS: { id: SplitBucket["id"]; color: string; ink: string }[] = [
  { id: "bills", color: "var(--chart-1)", ink: "#ffffff" },
  { id: "debt", color: "var(--chart-2)", ink: "#ffffff" },
  { id: "savings", color: "var(--chart-3)", ink: "#ffffff" },
  { id: "investing", color: "var(--chart-4)", ink: "#0b0b0b" },
];
const WIDE_ENOUGH_FOR_A_LABEL = 9; // percent of the bar

export function SplitCard({ plan, className }: { plan: Plan; className?: string }) {
  return (
    <SectionCard
      id="split"
      title="Where one paycheck goes"
      section={plan.sections.split}
      className={className}
    >
      {(result) => {
        const parts = BUCKETS.map((style) => ({ ...style, bucket: result.buckets.find((b) => b.id === style.id)! })).filter(
          (part) => part.bucket,
        );
        return (
          <>
            <div
              className="flex h-7 gap-0.5"
              role="img"
              aria-label={parts.map((p) => `${p.bucket.label} ${usd(p.bucket.per_check)}, ${p.bucket.percent_of_net_pay}%`).join("; ")}
            >
              {parts
                .filter((p) => p.bucket.per_check > 0)
                .map((p) => (
                  <div
                    key={p.id}
                    title={`${p.bucket.label}: ${usd(p.bucket.per_check)} (${p.bucket.percent_of_net_pay}%)`}
                    className="flex min-w-1 items-center rounded-[4px] px-1.5 text-xs font-medium"
                    style={{ flexGrow: p.bucket.per_check, flexBasis: 0, background: p.color, color: p.ink }}
                  >
                    {p.bucket.percent_of_net_pay >= WIDE_ENOUGH_FOR_A_LABEL && `${p.bucket.percent_of_net_pay}%`}
                  </div>
                ))}
            </div>

            <ul className="space-y-2">
              {parts.map((p) => (
                <li key={p.id} className="text-sm">
                  <div className="flex items-center gap-2">
                    <Swatch color={p.color} />
                    <span className="font-medium">{p.bucket.label}</span>
                    <span className="ml-auto font-semibold tabular-nums">{usd(p.bucket.per_check)}</span>
                  </div>
                  {p.id !== "bills" &&
                    p.bucket.items.map((item) => (
                      <div key={item.id} className="flex gap-2 pl-[18px] text-xs text-muted-foreground">
                        <span>{item.label}</span>
                        <span className="ml-auto whitespace-nowrap tabular-nums">
                          {usd(item.per_check)}
                          {item.per_month != null && ` (${usd(item.per_month)} a month)`}
                        </span>
                      </div>
                    ))}
                </li>
              ))}
              <li className="flex items-center gap-2 border-t pt-2 text-sm">
                <span className="font-medium">Take-home</span>
                <span className="ml-auto font-semibold tabular-nums">{usd(result.total)}</span>
              </li>
            </ul>

            {result.saved_before_net_pay.length > 0 && (
              <div className="rounded-xl bg-muted/60 p-3.5 text-sm">
                <p className="font-medium">Before take-home</p>
                {result.saved_before_net_pay.map((line) => (
                  <div key={line.id} className="flex gap-2 text-xs text-muted-foreground">
                    <span>{line.label}</span>
                    <span className="ml-auto tabular-nums">{usd(line.per_check)}</span>
                  </div>
                ))}
              </div>
            )}
            <Warnings warnings={result.warnings} />
            <Notes notes={result.notes} />
          </>
        );
      }}
    </SectionCard>
  );
}
