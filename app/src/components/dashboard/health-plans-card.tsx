"use client";

// Health plans: each plan's yearly cost in a low-use and a high-use year, as bars and a table.

import { Bar, BarChart, CartesianGrid, LabelList, ReferenceLine, XAxis, YAxis } from "recharts";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  ChartContainer,
  ChartLegend,
  ChartLegendContent,
  ChartTooltip,
  type ChartConfig,
} from "@/components/ui/chart";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { COVERAGE, usd, usdShort } from "@/lib/format";
import type { BenefitsResult, Plan, PlanCost } from "@/lib/types";

import { Callout, Notes, SectionCard, Swatch } from "./parts";
import type { Dashboard } from "./use-dashboard";

const SERIES = {
  low_use_year: { label: "Low-use year", color: "var(--chart-1)" },
  high_use_year: { label: "High-use year", color: "var(--chart-2)" },
} satisfies ChartConfig;

const BASIS_TEXT: Record<string, string> = {
  rarely: "Lowest cost if you rarely see a doctor",
  a_few_times: "Lowest cost in a low-use year",
  often: "Lowest cost if you see a doctor often",
};

type TooltipProps = { active?: boolean; payload?: { payload?: PlanCost }[] };
type TipLabelProps = { x?: number | string; y?: number | string; width?: number | string; height?: number | string; value?: unknown };

/** The value at the bar's tip. A bar at or below zero has no tip to the right, so the label starts at the baseline. */
function TipLabel({ x, y, width, height, value }: TipLabelProps) {
  const left = Number(x);
  const tip = Math.max(left, left + Number(width));
  return (
    <text x={tip + 6} y={Number(y) + Number(height) / 2} dominantBaseline="central" fontSize={11} className="fill-foreground">
      {usd(Number(value))}
    </text>
  );
}

function PlanTooltip({ active, payload }: TooltipProps) {
  const plan = payload?.[0]?.payload;
  if (!active || !plan) return null;
  return (
    <div className="space-y-1 rounded-xl bg-card px-3 py-2 text-xs shadow-raised">
      <p className="font-medium">{plan.name}</p>
      {(Object.keys(SERIES) as (keyof typeof SERIES)[]).map((key) => (
        <p key={key} className="flex items-center gap-2">
          <Swatch color={SERIES[key].color} />
          <span className="text-muted-foreground">{SERIES[key].label}</span>
          <span className="ml-auto pl-4 font-medium tabular-nums">{usd(plan[key])}</span>
        </p>
      ))}
    </div>
  );
}

function CostChart({ result }: { result: BenefitsResult }) {
  // A cost just under zero is too small to draw, so the axis starts at 0 unless one is clearly negative.
  const lowest = Math.min(...result.plans.map((p) => p.low_use_year));
  const highest = Math.max(...result.plans.map((p) => p.high_use_year));
  const axisStart = lowest < -0.05 * highest ? "auto" : 0;
  return (
    <ChartContainer config={SERIES} className="aspect-auto w-full" style={{ height: 64 + result.plans.length * 56 }}>
      <BarChart data={result.plans} layout="vertical" margin={{ left: 0, right: 72 }} barGap={2} barCategoryGap="24%">
        <CartesianGrid horizontal={false} stroke="var(--chart-grid)" />
        <XAxis
          type="number"
          domain={[axisStart, "auto"]}
          allowDataOverflow
          tickFormatter={(value: number) => usdShort(value)}
          tickLine={false}
          axisLine={false}
        />
        <YAxis type="category" dataKey="name" tickLine={false} axisLine={false} width={128} />
        <ReferenceLine x={0} stroke="var(--chart-axis)" />
        <ChartTooltip cursor={{ fill: "var(--muted)" }} content={<PlanTooltip />} />
        <ChartLegend itemSorter={null} content={<ChartLegendContent />} />
        {(Object.keys(SERIES) as (keyof typeof SERIES)[]).map((key) => (
          <Bar key={key} dataKey={key} fill={`var(--color-${key})`} radius={[0, 4, 4, 0]} barSize={14}>
            <LabelList dataKey={key} content={<TipLabel />} />
          </Bar>
        ))}
      </BarChart>
    </ChartContainer>
  );
}

export function HealthPlansCard({ plan, dashboard, className }: { plan: Plan; dashboard: Dashboard; className?: string }) {
  const section = plan.sections.benefits;
  const highlight = section.status === "ok" ? section.highlight : undefined;
  const coverage = plan.profile.coverage ? COVERAGE[plan.profile.coverage]?.toLowerCase() : null;
  return (
    <SectionCard
      id="health"
      title="Health plans"
      description={`Yearly cost${coverage ? `, ${coverage}` : ""}: premiums plus care, minus company HSA money`}
      section={section}
      className={className}
    >
      {(result) => (
        <>
          {highlight && (
            <p className="text-sm">
              {BASIS_TEXT[highlight.doctor_visits]}: <strong>{highlight.plan}</strong>
            </p>
          )}

          <CostChart result={result} />

          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Plan</TableHead>
                <TableHead className="text-right">Premiums a year</TableHead>
                <TableHead className="text-right">Low-use year</TableHead>
                <TableHead className="text-right">High-use year</TableHead>
                <TableHead className="text-right">Your plan</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {result.plans.map((p) => (
                <TableRow key={p.name}>
                  <TableCell className="font-medium">
                    <span className="flex flex-wrap items-center gap-1.5">
                      {p.name}
                      {p.name === result.cheapest_low_use && <Badge variant="secondary">Lowest low-use</Badge>}
                      {p.name === result.cheapest_high_use && <Badge variant="secondary">Lowest high-use</Badge>}
                    </span>
                  </TableCell>
                  <TableCell className="text-right tabular-nums">{usd(p.premiums_per_year)}</TableCell>
                  <TableCell className="text-right tabular-nums">{usd(p.low_use_year)}</TableCell>
                  <TableCell className="text-right tabular-nums">{usd(p.high_use_year)}</TableCell>
                  <TableCell className="text-right">
                    {p.name === plan.controls.health_plan ? (
                      <Badge>Selected</Badge>
                    ) : (
                      <Button size="xs" variant="outline" onClick={() => dashboard.commit({ health_plan: p.name })}>
                        Select
                      </Button>
                    )}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>

          {result.hsa && (
            <Callout>
              <strong>HSA:</strong> add up to {usd(result.hsa.own_room_per_year)} a year ({usd(result.hsa.own_room_per_check)} a
              check) and save about {usd(result.hsa.tax_savings_at_max)} in tax. Set your amount under Take-home.
            </Callout>
          )}
          <Notes notes={result.notes} />
        </>
      )}
    </SectionCard>
  );
}
