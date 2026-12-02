"use client";

// When money arrives: what each month brings from the start date (paychecks, bonus payments,
// vesting stock), and the date of everything that is not a regular paycheck. The dates and
// running totals come from the engine (engine/timeline.py); this card only picks the window.

import { useState } from "react";
import { Bar, BarChart, CartesianGrid, XAxis, YAxis } from "recharts";

import { Button } from "@/components/ui/button";
import { ChartContainer, ChartLegend, ChartLegendContent, ChartTooltip, type ChartConfig } from "@/components/ui/chart";
import { monthName, shortDate, usd, usdShort } from "@/lib/format";
import { cn } from "@/lib/utils";
import type { Section, TimelineMonth, TimelineResult } from "@/lib/types";

import { Figure, Notes, RepairLink, SectionCard, Stat, Swatch } from "./parts";

// Fixed per kind of money, in the chart palette's order.
const SERIES = {
  paychecks: { label: "Paychecks", color: "var(--chart-1)" },
  bonuses: { label: "Bonuses", color: "var(--chart-2)" },
  stock: { label: "Stock (share value)", color: "var(--chart-3)" },
} satisfies ChartConfig;
const KINDS = Object.keys(SERIES) as (keyof typeof SERIES)[];
const WINDOWS = [12, 24, 48]; // months
const SHOWN = 6; // dated payments listed before "Show all"
const TICKS = 8; // month labels that fit under the longer windows

type TooltipProps = { active?: boolean; payload?: { payload?: TimelineMonth }[] };

function MonthTooltip({ active, payload }: TooltipProps) {
  const month = payload?.[0]?.payload;
  if (!active || !month) return null;
  return (
    <div className="space-y-1 rounded-xl bg-card px-3 py-2 text-xs shadow-raised">
      <p className="font-medium">{monthName(month.month, true)}</p>
      {KINDS.filter((kind) => month[kind] > 0).map((kind) => (
        <p key={kind} className="flex items-center gap-2">
          <Swatch color={SERIES[kind].color} />
          <span className="text-muted-foreground">
            {SERIES[kind].label}
            {kind === "paychecks" && ` (${month.checks})`}
          </span>
          <span className="ml-auto pl-4 font-medium tabular-nums">{usd(month[kind])}</span>
        </p>
      ))}
      <p className="flex border-t border-border pt-1 font-medium">
        Total <span className="ml-auto pl-4 tabular-nums">{usd(month.total)}</span>
      </p>
    </div>
  );
}

function MonthChart({ months }: { months: TimelineMonth[] }) {
  const long = months.length > WINDOWS[0];
  return (
    <ChartContainer config={SERIES} className="aspect-auto h-64 w-full">
      <BarChart data={months} margin={{ left: 0, right: 8 }} barCategoryGap={long ? "12%" : "24%"}>
        <CartesianGrid vertical={false} stroke="var(--chart-grid)" />
        <XAxis
          dataKey="month"
          tickFormatter={(month: string) => monthName(month, long)}
          // A year shows every month where there is room; on a narrow screen the chart drops the labels that would touch.
          interval={long ? Math.ceil(months.length / TICKS) - 1 : "preserveStartEnd"}
          minTickGap={6}
          tickLine={false}
          axisLine={false}
        />
        <YAxis tickFormatter={(value: number) => usdShort(value)} tickLine={false} axisLine={false} width={64} />
        <ChartTooltip cursor={{ fill: "var(--muted)" }} content={<MonthTooltip />} />
        <ChartLegend itemSorter={null} content={<ChartLegendContent />} />
        {KINDS.map((kind) => (
          // The card-coloured outline leaves a gap between the stacked parts.
          <Bar key={kind} dataKey={kind} stackId="month" fill={`var(--color-${kind})`} stroke="var(--card)" strokeWidth={2} radius={3} />
        ))}
      </BarChart>
    </ChartContainer>
  );
}

function Timeline({ result }: { result: TimelineResult }) {
  const windows = WINDOWS.filter((months) => months <= result.by_month.length);
  const [window, setWindow] = useState(windows[0]);
  const [all, setAll] = useState(false);
  const months = result.by_month.slice(0, window);
  const last = months[months.length - 1];
  // Everything that is not a regular paycheck, up to the end of the window's last month.
  const dated = result.events.filter((event) => event.kind !== "paycheck" && event.date.slice(0, 7) <= last.month);
  const listed = all ? dated : dated.slice(0, SHOWN);

  return (
    <>
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="text-4xl font-semibold tracking-tight">
            <Figure name="timeline-total" value={usd(last.so_far.total)} />
          </p>
          <p className="mt-1 text-sm text-muted-foreground">
            {last.so_far.stock > 0 ? "cash and stock, after withholding" : "after withholding"}, {monthName(months[0].month, true)} to{" "}
            {monthName(last.month, true)}
            {result.first_paycheck && `. First paycheck ${shortDate(result.first_paycheck)}`}
          </p>
        </div>
        {windows.length > 1 && (
          <div role="group" aria-label="Months shown" className="flex gap-1 rounded-full bg-muted p-1">
            {windows.map((months) => (
              <button
                key={months}
                type="button"
                aria-pressed={months === window}
                onClick={() => setWindow(months)}
                className={cn(
                  "rounded-full px-3 py-1 text-sm font-medium transition-colors",
                  months === window ? "bg-card shadow-card" : "text-muted-foreground hover:text-foreground",
                )}
              >
                {months / 12} {months === 12 ? "year" : "years"}
              </button>
            ))}
          </div>
        )}
      </div>

      <div className="grid gap-2 sm:grid-cols-3">
        {KINDS.filter((kind) => kind === "paychecks" || last.so_far[kind] > 0).map((kind) => (
          <Stat key={kind} label={SERIES[kind].label} value={usd(last.so_far[kind])} />
        ))}
      </div>

      <MonthChart months={months} />

      {dated.length > 0 && (
        <div>
          <ul className="divide-y divide-border">
            {listed.map((event) => (
              <li key={`${event.date}-${event.name}`} className="flex flex-wrap items-baseline gap-x-3 py-2 text-sm">
                <span className="w-28 shrink-0 text-muted-foreground tabular-nums">{shortDate(event.date)}</span>
                <span className="flex items-center gap-2 font-medium">
                  <Swatch color={SERIES[event.kind === "stock" ? "stock" : "bonuses"].color} />
                  {event.name}
                </span>
                <span className="ml-auto text-right tabular-nums">
                  <span className="font-semibold">{usd(event.net)}</span>
                  {event.amount != null && <span className="text-muted-foreground"> of {usd(event.amount)}</span>}
                </span>
              </li>
            ))}
          </ul>
          {dated.length > SHOWN && (
            <Button variant="ghost" size="sm" className="mt-1" onClick={() => setAll(!all)}>
              {all ? "Show fewer" : `Show all ${dated.length}`}
            </Button>
          )}
        </div>
      )}
      <Notes notes={result.notes} />
    </>
  );
}

export function TimelineCard({ section, className }: { section: Section<TimelineResult>; className?: string }) {
  return (
    <SectionCard
      id="timeline"
      title="When money arrives"
      section={section}
      className={className}
      repair={<RepairLink href="/documents#pay">Change your pay</RepairLink>}
    >
      {(result) => <Timeline key={result.start_date} result={result} />}
    </SectionCard>
  );
}
