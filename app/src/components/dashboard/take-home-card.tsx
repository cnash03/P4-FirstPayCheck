"use client";

// Take-home pay: the net figure, every deduction on its own line, and the 401(k) slider.

import { Table, TableBody, TableCell, TableRow } from "@/components/ui/table";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { STUB_STEP_401K } from "@/lib/api";
import { PAY_FREQUENCY, usd, usdShort } from "@/lib/format";
import { useApiStatus } from "@/lib/hooks";
import type { PaycheckLine, PaycheckResult, Plan } from "@/lib/types";

import { Control, Figure, Notes, SectionCard, Swatch, Warnings } from "./parts";
import type { Dashboard } from "./use-dashboard";

// One colour per kind of line, in the chart palette's fixed order.
const KINDS = {
  net: { label: "Take-home", color: "var(--chart-1)" },
  tax: { label: "Taxes", color: "var(--chart-2)" },
  pretax: { label: "Pre-tax deductions", color: "var(--chart-3)" },
  after_tax: { label: "After-tax deductions", color: "var(--chart-4)" },
} as const;

/** Gross pay as one thin bar: take-home, then each deduction, sized by its amount. */
function WhereItGoes({ result }: { result: PaycheckResult }) {
  const parts: { id: string; label: string; amount: number; kind: keyof typeof KINDS }[] = [
    { id: "net", label: "Take-home pay", amount: result.net_pay, kind: "net" },
    ...result.lines.map((line: PaycheckLine) => ({ ...line, kind: line.kind })),
  ];
  const kinds = (Object.keys(KINDS) as (keyof typeof KINDS)[]).filter((kind) => parts.some((p) => p.kind === kind));
  return (
    <div className="space-y-2">
      <div
        className="flex h-2.5 gap-0.5 overflow-hidden rounded-full"
        role="img"
        aria-label={`Gross pay ${usd(result.gross_pay)}: ${parts.map((p) => `${p.label} ${usd(p.amount)}`).join(", ")}`}
      >
        {parts
          .filter((part) => part.amount > 0)
          .map((part) => (
            <Tooltip key={part.id}>
              <TooltipTrigger asChild>
                <div className="h-full min-w-0.5" style={{ flexGrow: part.amount, flexBasis: 0, background: KINDS[part.kind].color }} />
              </TooltipTrigger>
              <TooltipContent>
                {part.label}: {usd(part.amount)}
              </TooltipContent>
            </Tooltip>
          ))}
      </div>
      <ul className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted-foreground">
        {kinds.map((kind) => (
          <li key={kind} className="flex items-center gap-1.5">
            <Swatch color={KINDS[kind].color} />
            {KINDS[kind].label}
          </li>
        ))}
      </ul>
    </div>
  );
}

export function TakeHomeCard({ plan, dashboard, className }: { plan: Plan; dashboard: Dashboard; className?: string }) {
  const k401 = plan.controls.retirement_401k;
  const hsa = plan.controls.hsa;
  // With the API off, only the saved stops exist, so every step is one of them.
  const stub = useApiStatus() === "stub";
  const steps = stub ? { step: STUB_STEP_401K, coarse: STUB_STEP_401K, fine: STUB_STEP_401K } : { step: 100, coarse: 1000, fine: 10 };
  return (
    <SectionCard
      id="take-home"
      title="Take-home pay"
      section={plan.sections.paycheck}
      className={className}
    >
      {(result) => (
        <>
          <div>
            <p className="text-6xl font-semibold tracking-tight">
              <Figure name="net-pay" value={usd(result.net_pay)} />
            </p>
            <p className="mt-1 text-sm text-muted-foreground">
              per check, {PAY_FREQUENCY[result.pay_frequency] ?? result.pay_frequency}
            </p>
          </div>

          <WhereItGoes result={result} />

          <Table className="[&_td:first-child]:whitespace-normal">
            <TableBody>
              {Object.keys(result.other_taxable_earnings).length > 0 && (
                <>
                  <TableRow>
                    <TableCell>Base pay</TableCell>
                    <TableCell className="text-right tabular-nums">{usd(result.base_pay)}</TableCell>
                  </TableRow>
                  {Object.entries(result.other_taxable_earnings).map(([name, amount]) => (
                    <TableRow key={name}>
                      <TableCell>{name === "extra_pay" ? "Extra pay" : name}</TableCell>
                      <TableCell className="text-right tabular-nums">{usd(amount)}</TableCell>
                    </TableRow>
                  ))}
                </>
              )}
              <TableRow>
                <TableCell className="font-medium">Gross pay</TableCell>
                <TableCell className="text-right font-medium tabular-nums">{usd(result.gross_pay)}</TableCell>
              </TableRow>
              {result.lines.map((line) => (
                <TableRow key={line.id}>
                  <TableCell>
                    <span className="flex items-center gap-2">
                      <Swatch color={KINDS[line.kind].color} />
                      {line.label}
                    </span>
                  </TableCell>
                  <TableCell className="text-right tabular-nums">{usd(-line.amount)}</TableCell>
                </TableRow>
              ))}
              <TableRow>
                <TableCell className="font-semibold">
                  <span className="flex items-center gap-2">
                    <Swatch color={KINDS.net.color} />
                    Take-home pay
                  </span>
                </TableCell>
                <TableCell className="text-right font-semibold tabular-nums">{usd(result.net_pay)}</TableCell>
              </TableRow>
            </TableBody>
          </Table>

          {k401.per_year != null && k401.limit_per_year != null && (
            <Control
              id="k401"
              label="401(k)"
              value={k401.per_year}
              max={k401.limit_per_year}
              {...steps}
              exact={!stub}
              prefix="$"
              suffix="a year"
              marks={
                // When the match runs to the limit, the two are the same stop.
                k401.full_match_per_year === k401.limit_per_year
                  ? [{ value: k401.limit_per_year, label: `Full match and max ${usdShort(k401.limit_per_year)}` }]
                  : [
                      ...(k401.full_match_per_year ? [{ value: k401.full_match_per_year, label: `Full match ${usdShort(k401.full_match_per_year)}` }] : []),
                      { value: k401.limit_per_year, label: `Max ${usdShort(k401.limit_per_year)}` },
                    ]
              }
              detail={
                <>
                  {usd(k401.per_check ?? 0)} a check · {k401.percent_of_pay}% of pay
                  {k401.match_per_year != null && ` · company adds ${usd(k401.match_per_year)} a year`}
                </>
              }
              onPreview={(value) => dashboard.preview({ retirement_401k_per_year: value })}
              onCommit={(value) => dashboard.commit({ retirement_401k_per_year: value })}
            />
          )}
          {hsa?.eligible && hsa.room_per_year != null && (
            // Your own HSA money: it leaves the check before every tax, so take-home falls by less than you put in.
            <Control
              id="hsa"
              label="HSA"
              value={hsa.per_year ?? 0}
              max={hsa.room_per_year}
              step={100}
              coarse={500}
              fine={10}
              prefix="$"
              suffix="a year"
              disabled={stub}
              marks={[{ value: hsa.room_per_year, label: `Max ${usdShort(hsa.room_per_year)}` }]}
              detail={
                <>
                  {usd(hsa.per_check ?? 0)} a check
                  {!!hsa.employer_per_year && ` · company adds ${usd(hsa.employer_per_year)} a year`}
                </>
              }
              onPreview={(value) => dashboard.preview({ hsa_per_year: value })}
              onCommit={(value) => dashboard.commit({ hsa_per_year: value })}
            />
          )}
          <div className="flex flex-wrap items-center gap-3">
            <Tabs
              value={k401.type}
              onValueChange={(type) => dashboard.commit({ retirement_401k_type: type as "traditional" | "roth" })}
            >
              <TabsList>
                <TabsTrigger value="traditional">Traditional</TabsTrigger>
                <TabsTrigger value="roth">Roth</TabsTrigger>
              </TabsList>
            </Tabs>
          </div>

          <Warnings warnings={result.warnings} />
          <Notes notes={result.notes} />
        </>
      )}
    </SectionCard>
  );
}
