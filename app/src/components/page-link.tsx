"use client";

// A citation as a link: opens the redacted text of the page a value came from.

import { FileTextIcon, PencilIcon } from "lucide-react";
import { Fragment, useState, type ReactNode } from "react";
import useSWR from "swr";

import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Skeleton } from "@/components/ui/skeleton";
import { get, pagePath } from "@/lib/api";
import type { InputSource, PageText } from "@/lib/types";

// The citation format of docs/cite.py: [benefits_guide.pdf p4]
const CITATION = /\[([^\[\]]+?\.pdf) p(\d+)\]/g;

export function parseCite(cite: string) {
  const match = [...cite.matchAll(CITATION)][0];
  return match ? { doc: match[1], page: Number(match[2]) } : null;
}

/** The page text with the quoted line marked, matched loosely because pages wrap lines. */
function Highlighted({ text, quote }: { text: string; quote?: string }) {
  if (!quote) return <>{text}</>;
  const pattern = quote
    .trim()
    .split(/\s+/)
    .map((word) => word.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"))
    .join("\\s+");
  const match = new RegExp(pattern).exec(text);
  if (!match) return <>{text}</>;
  return (
    <>
      {text.slice(0, match.index)}
      <mark className="rounded bg-primary/15 px-0.5 text-foreground ring-2 ring-primary/25">{match[0]}</mark>
      {text.slice(match.index + match[0].length)}
    </>
  );
}

export function PageLink({
  doc,
  page,
  quote,
  children,
}: {
  doc: string;
  page: number;
  quote?: string;
  children?: ReactNode;
}) {
  const [open, setOpen] = useState(false);
  const { data, error } = useSWR<PageText>(open ? pagePath(doc, page) : null, get, { revalidateOnFocus: false });
  return (
    <>
      <button
        type="button"
        onClick={() => setOpen(true)}
        className="inline-flex items-center gap-1 rounded-full border border-input bg-card px-2 py-0.5 align-baseline text-xs font-medium text-muted-foreground transition-colors hover:border-primary/50 hover:bg-accent hover:text-accent-foreground"
        title={`Open ${doc}, page ${page}`}
      >
        <FileTextIcon className="size-3" aria-hidden />
        {children ?? `${doc} p${page}`}
      </button>
      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent className="sm:max-w-3xl">
          <DialogHeader>
            <DialogTitle>
              {doc}, page {page}
            </DialogTitle>
            <DialogDescription>Redacted text, as stored.</DialogDescription>
          </DialogHeader>
          <div className="max-h-[60vh] overflow-auto rounded-xl border border-input bg-muted/50 p-4">
            {error ? (
              <p className="text-sm text-destructive">{error.message}</p>
            ) : data ? (
              <pre className="font-mono text-xs leading-relaxed whitespace-pre-wrap">
                <Highlighted text={data.text} quote={quote} />
              </pre>
            ) : (
              <Skeleton className="h-40 w-full" />
            )}
          </div>
        </DialogContent>
      </Dialog>
    </>
  );
}

/** One link per page a calculator read, under its figures. */
export function Sources({ inputs }: { inputs: InputSource[] }) {
  const pages = new Map<string, { doc: string; page: number }>();
  for (const input of inputs) {
    if (input.doc && input.page) pages.set(`${input.doc}:${input.page}`, { doc: input.doc, page: input.page });
  }
  const typed = inputs.some((input) => input.source);
  if (pages.size === 0 && !typed) return null;
  return (
    <p className="flex flex-wrap items-center gap-1.5" aria-label="Sources">
      {[...pages.values()].map((p) => (
        <PageLink key={`${p.doc}:${p.page}`} doc={p.doc} page={p.page} />
      ))}
      {typed && (
        <span className="inline-flex items-center gap-1 rounded-full border border-dashed border-input px-2 py-0.5 text-xs font-medium text-muted-foreground">
          <PencilIcon className="size-3" aria-hidden />
          Typed by you
        </span>
      )}
    </p>
  );
}

/** Text with every [doc pN] turned into a page link (chat answers). */
export function CitedText({ text }: { text: string }) {
  const parts: ReactNode[] = [];
  let last = 0;
  for (const match of text.matchAll(CITATION)) {
    parts.push(<Fragment key={last}>{text.slice(last, match.index)}</Fragment>);
    parts.push(
      <PageLink key={`${match.index}-cite`} doc={match[1]} page={Number(match[2])}>
        {match[1]} p{match[2]}
      </PageLink>,
    );
    last = match.index + match[0].length;
  }
  parts.push(<Fragment key={last}>{text.slice(last)}</Fragment>);
  return <>{parts}</>;
}
