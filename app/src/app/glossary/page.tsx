"use client";

// The beginner glossary (docs/glossary.json), searchable by term or alias.

import { SearchIcon } from "lucide-react";
import { useState } from "react";

import { PageHeader } from "@/components/page-header";
import { Skeleton } from "@/components/ui/skeleton";
import { useGlossary } from "@/lib/hooks";

export default function GlossaryPage() {
  const { data } = useGlossary();
  const [query, setQuery] = useState("");
  const q = query.trim().toLowerCase();
  const terms = (data?.terms ?? []).filter(
    (entry) => !q || [entry.term, ...entry.aliases].some((name) => name.toLowerCase().includes(q)),
  );
  return (
    <>
      <PageHeader title="Glossary" />
      <label className="flex max-w-md items-center gap-2.5 rounded-full border border-input bg-card px-4 py-2.5 shadow-[0_1px_2px_rgb(11_31_58/0.05)] transition-shadow focus-within:border-primary focus-within:ring-3 focus-within:ring-ring/25">
        <SearchIcon className="size-4 text-muted-foreground" aria-hidden />
        <input
          autoFocus
          type="search"
          placeholder="Search"
          aria-label="Search the glossary"
          value={query}
          onChange={(event) => setQuery(event.target.value)}
          className="min-w-0 flex-1 bg-transparent text-sm outline-none placeholder:text-muted-foreground"
        />
        {data && <span className="text-xs text-muted-foreground tabular-nums">{terms.length}</span>}
      </label>
      {!data ? (
        <Skeleton className="h-80 w-full rounded-2xl" />
      ) : terms.length === 0 ? (
        <p className="rounded-2xl border border-dashed border-input p-8 text-center text-sm text-muted-foreground">
          No match for “{query}”
        </p>
      ) : (
        <dl className="grid gap-4 sm:grid-cols-2">
          {terms.map((entry) => (
            <div key={entry.term} className="rounded-2xl bg-card p-5 shadow-card">
              <dt className="font-semibold">{entry.term}</dt>
              <dd className="mt-1.5 text-sm leading-relaxed text-muted-foreground">{entry.definition}</dd>
              {entry.see_also.length > 0 && (
                <dd className="mt-3 flex flex-wrap gap-1.5">
                  {entry.see_also.map((name) => (
                    <button
                      key={name}
                      type="button"
                      onClick={() => setQuery(name)}
                      className="rounded-full bg-muted px-2.5 py-1 text-xs font-medium text-muted-foreground transition-colors hover:bg-accent hover:text-accent-foreground"
                    >
                      {name}
                    </button>
                  ))}
                </dd>
              )}
            </div>
          ))}
        </dl>
      )}
    </>
  );
}
