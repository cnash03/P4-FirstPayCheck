"use client";

// The bonuses typed in: each one before tax, what is withheld from them together, and what
// is left. Shown only when a bonus was typed in.

import { Table, TableBody, TableCell, TableRow } from "@/components/ui/table";
import { usd } from "@/lib/format";
import type { BonusItem, BonusResult, Section } from "@/lib/types";

import { Figure, Notes, RepairLink, SectionCard } from "./parts";

const TIMES: Record<number, string> = { 2: "twice a year", 4: "every quarter", 12: "every month" };

/** "10% of salary, every quarter, $2,250.00 each" */
const detail = (item: BonusItem) =>
  [
    item.percent != null && `${item.percent}% of salary`,
    item.once ? "one time" : (TIMES[item.payments_per_year] ?? null),
    item.payments_per_year > 1 && `${usd(item.per_payment)} each`,
  ]
    .filter(Boolean)
    .join(", ");

export function BonusCard({ section, className }: { section: Section<BonusResult>; className?: string }) {
  return (
    <SectionCard
      id="bonus"
      title="Bonuses"
      section={section}
      className={className}
      repair={<RepairLink href="/documents#pay">Change your bonuses</RepairLink>}
    >
      {(result) => (
        <>
          <div>
            <p className="text-4xl font-semibold tracking-tight">
              <Figure name="bonus-net" value={usd(result.net)} />
            </p>
            <p className="mt-1 text-sm text-muted-foreground">
              after withholding{result.one_time > 0 && result.yearly > 0 && `. ${usd(result.yearly)} of the ${usd(result.amount)} comes every year`}
            </p>
          </div>
          <Table className="[&_td:first-child]:whitespace-normal">
            <TableBody>
              {result.items.map((item) => (
                <TableRow key={item.name}>
                  <TableCell className="font-medium">
                    {item.name}
                    {detail(item) && <span className="font-normal text-muted-foreground"> · {detail(item)}</span>}
                  </TableCell>
                  <TableCell className="text-right font-medium tabular-nums">{usd(item.amount)}</TableCell>
                </TableRow>
              ))}
              {result.lines.map((line) => (
                <TableRow key={line.id}>
                  <TableCell>{line.label}</TableCell>
                  <TableCell className="text-right tabular-nums">{usd(-line.amount)}</TableCell>
                </TableRow>
              ))}
              <TableRow>
                <TableCell className="font-semibold">After withholding</TableCell>
                <TableCell className="text-right font-semibold tabular-nums">{usd(result.net)}</TableCell>
              </TableRow>
            </TableBody>
          </Table>
          <Notes notes={result.notes} />
        </>
      )}
    </SectionCard>
  );
}
