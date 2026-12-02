"use client";

// A stock grant (RSUs): shares the company gives you over time. What vests each year, what is
// withheld from it, and what is left. Shown only when a grant was typed in.

import { Table, TableBody, TableCell, TableRow } from "@/components/ui/table";
import { usd, usdShort } from "@/lib/format";
import type { RsuResult, Section } from "@/lib/types";

import { Callout, Figure, Notes, RepairLink, SectionCard, Stat } from "./parts";

export function RsuCard({ section, className }: { section: Section<RsuResult>; className?: string }) {
  return (
    <SectionCard
      id="rsu"
      title="Stock grant (RSUs)"
      description="Shares the company gives you over time; nothing to buy"
      section={section}
      className={className}
      repair={<RepairLink href="/documents#typed">Change the grant</RepairLink>}
    >
      {(result) => (
        <>
          <div>
            <p className="text-4xl font-semibold tracking-tight">
              <Figure name="rsu-per-year" value={usd(result.per_year)} />
            </p>
            <p className="mt-1 text-sm text-muted-foreground">
              vests a year, if the share price holds. {usdShort(result.grant_value)} in {result.vests}{" "}
              {result.vests === 1 ? "part" : "parts"} over {result.vesting_years} {result.vesting_years === 1 ? "year" : "years"},
              the first after {result.first_vest_months} {result.first_vest_months === 1 ? "month" : "months"}
            </p>
          </div>
          <div className="grid grid-cols-2 gap-2">
            <Stat label="Each vesting date" value={usd(result.per_vest)} />
            <Stat label="A year, after withholding" value={usd(result.net_per_year)} />
          </div>
          <Table className="[&_td:first-child]:whitespace-normal">
            <TableBody>
              <TableRow>
                <TableCell className="font-medium">Vesting in a year</TableCell>
                <TableCell className="text-right font-medium tabular-nums">{usd(result.per_year)}</TableCell>
              </TableRow>
              {result.lines.map((line) => (
                <TableRow key={line.id}>
                  <TableCell>{line.label}</TableCell>
                  <TableCell className="text-right tabular-nums">{usd(-line.amount)}</TableCell>
                </TableRow>
              ))}
              <TableRow>
                <TableCell className="font-semibold">After withholding</TableCell>
                <TableCell className="text-right font-semibold tabular-nums">{usd(result.net_per_year)}</TableCell>
              </TableRow>
            </TableBody>
          </Table>
          <Callout>
            <strong>Rule of thumb:</strong> {result.rule_of_thumb}
          </Callout>
          <Notes notes={[...result.cautions.map((caution) => caution.message), ...result.notes]} />
        </>
      )}
    </SectionCard>
  );
}
