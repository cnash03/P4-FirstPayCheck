"use client";

// Small pieces the dashboard cards share.

import { ChevronRightIcon } from "lucide-react";
import Link from "next/link";
import { useEffect, useRef, useState, type KeyboardEvent as ReactKeyboardEvent, type ReactNode } from "react";

import { Blocked, CalculatorError } from "@/components/blocked";
import { Sources } from "@/components/page-link";
import { Button } from "@/components/ui/button";
import { Slider } from "@/components/ui/slider";
import type { Section } from "@/lib/types";
import { cn } from "@/lib/utils";

/** A dashboard card: the numbers when its calculator ran, what is missing when it did not. */
export function SectionCard<Result>({
  id,
  title,
  description,
  section,
  className,
  repair,
  children,
}: {
  id: string;
  title: string;
  /** Only where the title does not say what the numbers are. */
  description?: ReactNode;
  section: Section<Result>;
  className?: string;
  /** Shown under the message when the calculator refuses an input: the control or link that changes it. */
  repair?: ReactNode;
  children: (result: Result) => ReactNode;
}) {
  return (
    <section id={id} aria-labelledby={`${id}-title`} className={cn("scroll-mt-40 rounded-2xl bg-card shadow-card lg:scroll-mt-32", className)}>
      <header className="space-y-0.5 px-6 pt-6">
        <h2 id={`${id}-title`} className="text-[1.1rem] leading-snug font-semibold">
          {title}
        </h2>
        {description && <p className="text-sm text-muted-foreground">{description}</p>}
      </header>
      <div className="space-y-5 px-6 pt-5 pb-6">
        {section.status === "blocked" && <Blocked missing={section.missing} />}
        {section.status === "error" && (
          <>
            <CalculatorError message={section.message} />
            {repair}
          </>
        )}
        {section.status === "ok" && (
          <>
            {children(section.result)}
            <Sources inputs={section.inputs} />
          </>
        )}
      </div>
    </section>
  );
}

/** Where to change the input a calculator refused, when it is not on the card itself. */
export function RepairLink({ href, children }: { href: string; children: ReactNode }) {
  return (
    <Button asChild size="sm" variant="outline">
      <Link href={href}>{children}</Link>
    </Button>
  );
}

export type Mark = { value: number; label: string };

/**
 * A what-if control: a slider with a box to type the exact number.
 *
 * Dragging previews (`onPreview`), letting go saves (`onCommit`). The slider moves in `step`s;
 * holding Shift moves in `coarse` ones and Ctrl (or Cmd/Alt) in `fine` ones. Arrow keys do the
 * same from the keyboard. `marks` are amounts worth jumping straight to.
 */
export function Control({
  id,
  label,
  value,
  min = 0,
  max,
  step,
  coarse,
  fine,
  prefix,
  suffix,
  marks = [],
  detail,
  exact = true,
  disabled,
  onPreview,
  onCommit,
}: {
  id: string;
  label: string;
  value: number;
  min?: number;
  max: number;
  step: number;
  coarse: number;
  fine: number;
  /** Shown before the box ("$"). */
  prefix?: string;
  /** Shown after the box ("a year", "% of pay"). */
  suffix?: string;
  marks?: Mark[];
  /** What the amount works out to, under the slider. */
  detail?: ReactNode;
  /** False when only the `fine` stops exist (sample data): a typed amount then lands on one. */
  exact?: boolean;
  disabled?: boolean;
  onPreview: (value: number) => void;
  onCommit: (value: number) => void;
}) {
  const held = useRef({ shift: false, ctrl: false });
  const [typing, setTyping] = useState<string | null>(null);
  // The amount just chosen, shown at once while the plan catches up behind it. Without this the
  // thumb would wait for the server, and a quick drag would end before any answer came back.
  const [chosen, setChosen] = useState<number | null>(null);
  const [dragging, setDragging] = useState(false);
  const shown = chosen ?? value;

  // Once the hand is off, hold the chosen amount a moment, then show what was actually saved.
  useEffect(() => {
    if (chosen === null || dragging) return;
    const timer = setTimeout(() => setChosen(null), 1500);
    return () => clearTimeout(timer);
  }, [chosen, dragging]);

  const preview = (next: number) => {
    setChosen(next);
    onPreview(next);
  };
  const commit = (next: number) => {
    setChosen(next);
    onCommit(next);
  };

  // Which modifier is held, from the keyboard and from the pointer itself.
  useEffect(() => {
    const read = (event: KeyboardEvent) => {
      held.current = { shift: event.shiftKey, ctrl: event.ctrlKey || event.metaKey || event.altKey };
    };
    window.addEventListener("keydown", read, true);
    window.addEventListener("keyup", read, true);
    return () => {
      window.removeEventListener("keydown", read, true);
      window.removeEventListener("keyup", read, true);
    };
  }, []);

  const size = () => (held.current.shift ? coarse : held.current.ctrl ? fine : step);
  const clamp = (next: number) => Math.min(max, Math.max(min, next));
  const places = String(fine).split(".")[1]?.length ?? 0;
  /** The nearest stop of the current size; the two ends are always reachable. */
  const snap = (raw: number) => {
    if (raw >= max - fine / 2) return max;
    if (raw <= min + fine / 2) return min;
    return clamp(Number((Math.round(raw / size()) * size()).toFixed(places)));
  };

  /** The next stop of a given size above or below: 5,400 goes up to 5,500, or with Shift to 6,000. */
  const lock = (by: number, up: boolean) => {
    const stop = up ? Math.floor(shown / by + 1e-9) + 1 : Math.ceil(shown / by - 1e-9) - 1;
    return clamp(Number((stop * by).toFixed(places)));
  };

  function onKey(event: ReactKeyboardEvent<HTMLDivElement>) {
    held.current = { shift: event.shiftKey, ctrl: event.ctrlKey || event.metaKey || event.altKey };
    const up = ["ArrowRight", "ArrowUp", "PageUp"].includes(event.key);
    const down = ["ArrowLeft", "ArrowDown", "PageDown"].includes(event.key);
    const by = event.key.startsWith("Page") ? coarse : size();
    const next = event.key === "Home" ? min : event.key === "End" ? max : up || down ? lock(by, up) : null;
    if (next === null) return;
    event.preventDefault();
    event.stopPropagation();
    if (next !== shown) commit(next);
  }

  function commitTyped() {
    if (typing === null) return;
    const asked = typing.trim() === "" ? shown : clamp(Number(typing));
    const next = exact || asked === max ? asked : clamp(Math.floor(asked / fine) * fine);
    setTyping(null);
    if (Number.isFinite(next) && next !== shown) commit(next);
  }

  const words = (n: number) => `${prefix ?? ""}${n.toLocaleString("en-US")}${prefix ? "" : (suffix ?? "").startsWith("%") ? "%" : ""}`;

  return (
    <div className="space-y-3 rounded-xl bg-muted/60 p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <label id={`${id}-label`} htmlFor={`${id}-box`} className="text-sm font-medium">
          {label}
        </label>
        <span className="flex items-center gap-1.5 text-sm">
          {prefix && <span className="text-muted-foreground">{prefix}</span>}
          <input
            id={`${id}-box`}
            type="number"
            inputMode="decimal"
            min={min}
            max={max}
            step={fine}
            disabled={disabled}
            value={typing ?? String(shown)}
            onChange={(event) => setTyping(event.target.value)}
            onBlur={commitTyped}
            onKeyDown={(event) => {
              if (event.key === "Enter") event.currentTarget.blur();
              if (event.key === "Escape") setTyping(null);
            }}
            className="h-8 w-24 rounded-lg border border-input bg-card px-2 text-right font-semibold tabular-nums outline-none focus:border-primary focus:ring-3 focus:ring-ring/25 disabled:opacity-60"
          />
          {suffix && <span className="text-muted-foreground">{suffix}</span>}
        </span>
      </div>

      <div
        onKeyDownCapture={onKey}
        onPointerDownCapture={(event) => {
          held.current = { shift: event.shiftKey, ctrl: event.ctrlKey || event.metaKey || event.altKey };
          setDragging(true);
        }}
        onPointerUpCapture={() => setDragging(false)}
        onPointerCancelCapture={() => setDragging(false)}
      >
        <Slider
          aria-labelledby={`${id}-label`}
          value={[shown]}
          min={min}
          max={max}
          step={fine}
          disabled={disabled}
          onValueChange={([raw]) => {
            const next = snap(raw);
            if (next !== shown) preview(next);
          }}
          onValueCommit={([raw]) => commit(snap(raw))}
        />
      </div>

      <div className="flex flex-wrap items-center gap-1.5 text-xs text-muted-foreground">
        {marks.map((mark) => (
          <button
            key={mark.label}
            type="button"
            disabled={disabled}
            onClick={() => commit(clamp(mark.value))}
            className={cn(
              "rounded-full border px-2 py-0.5 font-medium transition-colors hover:border-primary/50 hover:bg-accent hover:text-accent-foreground",
              mark.value === shown ? "border-primary bg-accent text-accent-foreground" : "border-input bg-card",
            )}
          >
            {mark.label}
          </button>
        ))}
        {!disabled && coarse !== step && (
          <span className="ml-auto" title="Hold while dragging or pressing the arrow keys">
            Shift {words(coarse)} · Ctrl {words(fine)}
          </span>
        )}
      </div>
      {detail && <p className="text-xs text-muted-foreground">{detail}</p>}
    </div>
  );
}

/** A figure that settles into place when it changes. The key restarts the animation; no in-between number is shown. */
export function Figure({ value, className, name }: { value: string; className?: string; name?: string }) {
  return (
    <span key={value} data-figure={name} className={cn("inline-block animate-value tabular-nums", className)}>
      {value}
    </span>
  );
}

/** A square of series colour beside a name: identity never rides on coloured text. */
export function Swatch({ color }: { color: string }) {
  return <span aria-hidden className="inline-block size-2.5 shrink-0 rounded-[3px]" style={{ background: color }} />;
}

/** A headline figure with its label (stat tile). */
export function Stat({ label, value, note }: { label: string; value: string; note?: string }) {
  return (
    <div className="rounded-xl border border-border bg-card p-3.5">
      <p className="text-xs text-muted-foreground">{label}</p>
      <p className="mt-0.5 text-xl font-semibold tracking-tight">
        <Figure value={value} />
      </p>
      {note && <p className="text-xs text-muted-foreground">{note}</p>}
    </div>
  );
}

/** The calculator's footnotes, folded away until asked for. */
export function Notes({ notes }: { notes: string[] }) {
  if (notes.length === 0) return null;
  return (
    <details className="group text-xs text-muted-foreground">
      <summary className="flex w-fit cursor-pointer list-none items-center gap-1 font-medium hover:text-foreground">
        <ChevronRightIcon className="size-3.5 transition-transform group-open:rotate-90" aria-hidden />
        Notes
      </summary>
      <ul className="mt-2 list-disc space-y-1 pl-5 leading-relaxed marker:text-border">
        {notes.map((note) => (
          <li key={note}>{note}</li>
        ))}
      </ul>
    </details>
  );
}

export function Warnings({ warnings }: { warnings: string[] }) {
  if (warnings.length === 0) return null;
  return (
    <ul className="space-y-1 rounded-xl border border-amber-200 bg-amber-50 p-3.5 text-sm text-amber-950">
      {warnings.map((warning) => (
        <li key={warning}>{warning}</li>
      ))}
    </ul>
  );
}

/** A soft callout for one fact worth pulling out of a card. */
export function Callout({ children }: { children: ReactNode }) {
  return <p className="rounded-xl bg-accent/70 p-3.5 text-sm leading-relaxed">{children}</p>;
}
