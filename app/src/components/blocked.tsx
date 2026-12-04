"use client";

// What a card shows instead of numbers while its calculator has not run.

import { LockIcon, TriangleAlertIcon } from "lucide-react";
import Link from "next/link";

import { Button } from "@/components/ui/button";
import { missingText, typedSection } from "@/lib/format";
import type { Missing } from "@/lib/types";

/** Values that are typed in on the Documents screen's Pay card; the rest go under "Not in your documents?". */
const ON_THE_PAY_CARD = ["offer.pay_frequency", "offer.annual_salary", "offer.start_date"];

export function Blocked({ missing }: { missing: Missing[] }) {
  const lines = [...new Set(missing.map(missingText))];
  const needsQuiz = missing.some((m) => m.reason === "quiz");
  const needsDocuments = missing.some((m) => m.reason === "unconfirmed" || m.reason === "conflict");
  // What you can settle by stating it yourself: a value no document gives, or one two documents disagree on.
  const yours = missing.filter((m) => m.reason === "not_found" || m.reason === "conflict");
  const needsPay = yours.some((m) => ON_THE_PAY_CARD.includes(m.name));
  const typeIn = yours.find((m) => !ON_THE_PAY_CARD.includes(m.name));     // the first one decides which form the link opens
  const disagree = missing.some((m) => m.reason === "conflict");
  return (
    <div className="space-y-3 rounded-xl border border-dashed border-input bg-muted/40 p-5">
      <p className="flex items-center gap-2 text-sm font-medium">
        <LockIcon className="size-4" aria-hidden />
        Waiting on
      </p>
      <ul className="list-disc space-y-1 pl-5 text-sm text-muted-foreground">
        {lines.slice(0, 5).map((line) => (
          <li key={line}>{line}</li>
        ))}
        {lines.length > 5 && <li>{lines.length - 5} more</li>}
      </ul>
      {disagree && <p className="text-sm text-muted-foreground">Correct one of them, or set it yourself.</p>}
      <div className="flex flex-wrap gap-2">
        {needsDocuments && (
          <Button asChild size="sm" variant="outline">
            <Link href="/documents">Documents</Link>
          </Button>
        )}
        {needsPay && (
          <Button asChild size="sm" variant="outline">
            <Link href="/documents#pay">Set your pay</Link>
          </Button>
        )}
        {typeIn && (
          <Button asChild size="sm" variant="outline">
            <Link href={`/documents#${typedSection(typeIn.name)}`}>Type it in</Link>
          </Button>
        )}
        {needsQuiz && (
          <Button asChild size="sm" variant="outline">
            <Link href="/quiz">Quiz</Link>
          </Button>
        )}
      </div>
    </div>
  );
}

export function CalculatorError({ message }: { message: string }) {
  return (
    <p className="flex items-start gap-2 rounded-xl border border-destructive/30 bg-destructive/5 p-3.5 text-sm">
      <TriangleAlertIcon className="mt-0.5 size-4 shrink-0 text-destructive" aria-hidden />
      {message}
    </p>
  );
}
