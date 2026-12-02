"use client";

// Step 1: upload documents, then confirm every value read from them. Each value links to the
// redacted page it came from; no calculator runs on a value until it is confirmed here.

import {
  ArrowRightIcon,
  CheckIcon,
  FileTextIcon,
  Loader2Icon,
  PencilIcon,
  ShieldCheckIcon,
  Trash2Icon,
  TriangleAlertIcon,
  UploadCloudIcon,
  XIcon,
} from "lucide-react";
import Link from "next/link";
import { useEffect, useRef, useState, type DragEvent } from "react";
import { mutate } from "swr";
import { toast } from "sonner";

import { PageHeader } from "@/components/page-header";
import { PageLink } from "@/components/page-link";
import { TypedValues } from "@/components/typed-values";
import { Accordion, AccordionContent, AccordionItem, AccordionTrigger } from "@/components/ui/accordion";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogClose,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Progress } from "@/components/ui/progress";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { confirmFields, get, loadSamples, removeDocument, saveProfile, startOver, uploadDocument } from "@/lib/api";
import { BONUS_PAID, PAY_FREQUENCY, enumLabel, fieldLabel, fieldValue, tierLabel, typedSection } from "@/lib/format";
import { refreshAll, useApiStatus, useDocuments, useFields, useProfile, useQuizOptions } from "@/lib/hooks";
import type { BonusPaid, DocumentInfo, Field, FieldValue, Profile } from "@/lib/types";
import { cn } from "@/lib/utils";

const REDACTION_LABELS: Record<string, [string, string]> = {
  NAME: ["name", "names"],
  ADDRESS: ["address line", "address lines"],
  SSN: ["Social Security number", "Social Security numbers"],
  EMPLOYEE_ID: ["employee ID", "employee IDs"],
  ACCOUNT: ["account number", "account numbers"],
  DOB: ["birth date", "birth dates"],
  PHONE: ["phone number", "phone numbers"],
  EMAIL: ["email address", "email addresses"],
};

/** What was removed, for the tooltip on a document's "Redacted" mark; "" when nothing was. */
function redactionSummary(counts: Record<string, number>) {
  return Object.entries(counts)
    .filter(([, n]) => n > 0)
    .map(([label, n]) => `${n} ${(REDACTION_LABELS[label] ?? [label, label])[n === 1 ? 0 : 1]}`)
    .join(", ");
}

/** Rows are grouped by plan for the health fields and by topic for the rest. */
function groupOf(field: Field) {
  if (field.plan) return field.plan;
  const topic = field.name.split(".")[0];
  return (
    { offer: "Your offer", paystub: "Pay stub", retirement: "401(k)", espp: "Stock purchase plan",
      enrollment: "Enrollment", benefits: "Benefits credit", health: "Health plans", rsu: "Stock grant" }[topic] ?? topic
  );
}

/**
 * Has this person typed anything in: pay, a quiz answer, or a value under "Not in your documents?".
 * Start over is offered then as well, not only when a document is uploaded.
 */
function typedAnything(profile: Profile) {
  const answers = [profile.annual_salary, profile.pay_frequency, profile.bonus_percent, profile.extra_pay_per_check,
    profile.start_date, profile.filing_status, profile.city, profile.coverage, profile.doctor_visits,
    profile.emergency_fund_months, profile.student_loans];
  const typed = profile.typed;
  return (
    answers.some((answer) => answer != null) ||
    typed.health_plans.length > 0 || (typed.bonuses ?? []).length > 0 ||
    [typed.match, typed.espp, typed.rsu, typed.enrollment_deadline].some((value) => value != null)
  );
}

/** The other documents that contradict a value; none when the API does not say. */
const differsFrom = (field: Field) => field.differs_from ?? [];

const fail = (error: unknown) => toast.error(error instanceof Error ? error.message : "Something went wrong.");

/** Mark values confirmed at once on screen, then save; the screen goes back if saving fails. */
async function confirm(items: { id: string; value?: FieldValue }[]) {
  const changed = new Map(items.map((item) => [item.id, item]));
  try {
    await mutate<Field[]>(
      "/fields",
      async () => {
        await confirmFields(items);
        return get<Field[]>("/fields");
      },
      {
        optimisticData: (current) =>
          (current ?? []).map((field) => {
            const item = changed.get(field.id);
            return item ? { ...field, status: "confirmed" as const, value: item.value ?? field.value } : field;
          }),
        rollbackOnError: true,
        revalidate: false,
      },
    );
    mutate("/plan");
  } catch (error) {
    fail(error);
  }
}

/** The choices a value of this field can be corrected to. The API holds the same list (api/main.py, CHOICES). */
const CHOICES: Record<string, string[]> = {
  "offer.pay_frequency": ["weekly", "biweekly", "semimonthly", "monthly"],
  "health.plan_type": ["hdhp", "ppo", "hmo", "epo"],
  "benefits.credit_leftover_to": ["forfeit", "401k", "cash"],
};

/**
 * How a value is corrected: a number or a date is typed, a choice is picked, and a value made of
 * several parts (a match formula, a stock grant) is typed in under "Not in your documents?".
 */
function correctionOf(field: Field): "number" | "date" | "choice" | "parts" {
  if (typeof field.value === "number") return "number";
  if (field.unit === "date") return "date";
  if (field.unit === "boolean" || CHOICES[field.name]) return "choice";
  return "parts";
}

function FieldRow({ field, readOnly }: { field: Field; readOnly: boolean }) {
  const kind = correctionOf(field);
  const editable = kind !== "parts";
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState(String(field.value));
  const confirmed = field.status === "confirmed";
  const label = fieldLabel(field.name);
  const valid = kind === "number" ? draft !== "" && Number(draft) >= 0 : draft !== "";

  const save = (value: FieldValue = kind === "number" ? Number(draft) : draft) => {
    setEditing(false);
    confirm([{ id: field.id, value }]);
  };
  const choices: [string, string][] =
    field.unit === "boolean"
      ? [["true", "Yes"], ["false", "No"]]
      : (CHOICES[field.name] ?? []).map((choice) => [choice, enumLabel(choice)]);

  return (
    <li className="group/row grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-4 gap-y-1 rounded-xl px-3 py-2 transition-colors hover:bg-muted/70 sm:grid-cols-[minmax(0,1.3fr)_minmax(0,1fr)_auto_10.5rem]">
      <span className="text-sm">
        {fieldLabel(field.name)}
        {field.coverage_tier && <span className="text-muted-foreground">, {tierLabel(field.coverage_tier)}</span>}
        {differsFrom(field).length > 0 && (
          <span className="ml-2 inline-flex items-center gap-1 rounded-full bg-amber-100 px-2 py-0.5 text-xs font-medium text-amber-900">
            <TriangleAlertIcon className="size-3" aria-hidden />
            Differs from {differsFrom(field).join(", ")}
          </span>
        )}
      </span>
      <span className="text-sm font-medium tabular-nums max-sm:col-start-1 max-sm:row-start-2">
        {editing ? (
          kind === "choice" ? (
            // Picking a choice saves it: there is nothing more to type.
            <Select
              defaultOpen
              value={String(field.value)}
              onValueChange={(value) => save(field.unit === "boolean" ? value === "true" : value)}
              onOpenChange={(open) => !open && setEditing(false)}
            >
              <SelectTrigger className="h-8 w-56" aria-label={`Corrected value for ${label}`}>
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                {choices.map(([value, text]) => (
                  <SelectItem key={value} value={value}>
                    {text}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          ) : (
            <Input
              autoFocus
              type={kind}
              min={kind === "number" ? 0 : undefined}
              step={kind === "number" ? "any" : undefined}
              value={draft}
              onChange={(event) => setDraft(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === "Enter" && valid) save();
                if (event.key === "Escape") setEditing(false);
              }}
              className="h-8 w-40"
              aria-label={`Corrected value for ${label}`}
            />
          )
        ) : (
          fieldValue(field.value, field.unit)
        )}
      </span>
      <span className="max-sm:hidden">
        <PageLink doc={field.doc} page={field.page} quote={field.source_text}>
          p{field.page}
        </PageLink>
      </span>
      <span className="flex items-center justify-end gap-1 max-sm:row-span-2 max-sm:row-start-1 max-sm:col-start-2">
        {editing ? (
          <>
            {kind !== "choice" && (
              <Button size="xs" disabled={!valid} onClick={() => save()}>
                Save
              </Button>
            )}
            <Button size="xs" variant="ghost" onClick={() => setEditing(false)}>
              Cancel
            </Button>
          </>
        ) : (
          <>
            {editable && !readOnly && (
              <Button
                size="icon-xs"
                variant="ghost"
                className={cn(confirmed && differsFrom(field).length === 0 && "opacity-0 group-hover/row:opacity-100 focus-visible:opacity-100")}
                aria-label={`Correct ${label}`}
                onClick={() => setEditing(true)}
              >
                <PencilIcon aria-hidden />
              </Button>
            )}
            {!editable && !readOnly && (
              <Button asChild size="xs" variant="ghost" className="text-muted-foreground">
                <a href={`#${typedSection(field.name)}`}>Wrong? Type it in</a>
              </Button>
            )}
            {confirmed ? (
              <span className="flex items-center gap-1.5 pr-1 text-xs font-medium text-success">
                <CheckIcon className="size-3.5" aria-hidden />
                Confirmed
              </span>
            ) : (
              <Button size="xs" variant="outline" disabled={readOnly} onClick={() => confirm([{ id: field.id }])}>
                Confirm
              </Button>
            )}
          </>
        )}
      </span>
    </li>
  );
}

function DocumentCard({ info, fields, readOnly }: { info: DocumentInfo; fields: Field[]; readOnly: boolean }) {
  const open = fields.filter((f) => f.status !== "confirmed");
  const redacted = redactionSummary(info.redactions);
  const groups = new Map<string, Field[]>();
  for (const field of fields) groups.set(groupOf(field), [...(groups.get(groupOf(field)) ?? []), field]);
  // A group is open while it has something to look at (a value to confirm, or one another
  // document contradicts) and folds itself when it is done, unless you opened or closed it yourself.
  const needsALook = (f: Field) => f.status !== "confirmed" || differsFrom(f).length > 0;
  const [chosen, setChosen] = useState<Record<string, boolean>>({});
  const isOpen = (name: string) => chosen[name] ?? groups.get(name)!.some(needsALook);
  const expanded = [...groups.keys()].filter(isOpen);
  const setExpanded = (next: string[]) =>
    setChosen((current) => {
      const updated = { ...current };
      for (const name of groups.keys()) {
        if (next.includes(name) !== isOpen(name)) updated[name] = next.includes(name);
      }
      return updated;
    });

  return (
    <section className="animate-rise overflow-hidden rounded-2xl bg-card shadow-card">
      <header className="flex flex-wrap items-center gap-4 px-6 pt-6 pb-4">
        <span className="grid size-11 shrink-0 place-items-center rounded-xl bg-accent text-accent-foreground">
          <FileTextIcon className="size-5" aria-hidden />
        </span>
        <div className="min-w-0 flex-1">
          <h2 className="truncate text-[1.05rem] font-semibold">{info.doc}</h2>
          <p className="flex flex-wrap items-center gap-x-2 text-xs text-muted-foreground">
            {info.n_pages} {info.n_pages === 1 ? "page" : "pages"}
            {redacted && (
              <span className="flex items-center gap-1" title={`Removed before saving: ${redacted}`}>
                <ShieldCheckIcon className="size-3.5 text-success" aria-hidden />
                Redacted
              </span>
            )}
          </p>
        </div>
        <RemoveDocument doc={info.doc} disabled={readOnly} />
        {open.length > 0 ? (
          <Button disabled={readOnly} onClick={() => confirm(open.map((f) => ({ id: f.id })))}>
            Confirm all {open.length}
          </Button>
        ) : (
          fields.length > 0 && (
            <span className="flex items-center gap-1.5 rounded-full bg-success/10 px-3 py-1.5 text-sm font-medium text-success">
              <CheckIcon className="size-4" aria-hidden />
              All confirmed
            </span>
          )
        )}
      </header>

      {fields.length > 0 && (
        <div className="flex items-center gap-3 px-6 pb-2">
          <Progress value={(100 * (fields.length - open.length)) / fields.length} className="h-1.5" />
          <span className="shrink-0 text-xs font-medium text-muted-foreground tabular-nums">
            {fields.length - open.length} of {fields.length}
          </span>
        </div>
      )}

      {/* Why values are missing, and where to type them in (api/reading.py). */}
      {fields.length > 0 &&
        (info.notes ?? []).map((note) => (
          <p key={note} className="px-6 pb-2 text-sm text-muted-foreground">
            {note}
          </p>
        ))}

      {fields.length === 0 ? (
        <p className="px-6 pb-6 text-sm text-muted-foreground">
          {info.text_pages === 0
            ? "No text to read: this PDF is a scan. Upload one with selectable text, or type its values in above."
            : `${(info.notes ?? []).join(" ") || "No values found."} You can still ask about it.`}
        </p>
      ) : (
        <Accordion type="multiple" value={expanded} onValueChange={setExpanded} className="px-3 pb-3">
          {[...groups.entries()].map(([group, rows]) => {
            const left = rows.filter((f) => f.status !== "confirmed").length;
            const differs = rows.some((f) => differsFrom(f).length > 0);
            return (
              <AccordionItem key={group} value={group} className="border-b-0">
                <AccordionTrigger className="rounded-xl px-3 py-2.5 hover:bg-muted/70 hover:no-underline">
                  <span className="flex items-center gap-2 text-sm font-semibold">
                    {group}
                    <span
                      className={cn(
                        "rounded-full px-2 py-0.5 text-xs font-medium",
                        left ? "bg-accent text-accent-foreground" : differs ? "bg-amber-100 text-amber-900" : "bg-success/10 text-success",
                      )}
                    >
                      {left ? `${left} to check` : differs ? "Differs" : "Done"}
                    </span>
                  </span>
                </AccordionTrigger>
                <AccordionContent className="pb-2">
                  <ul>
                    {rows.map((field) => (
                      <FieldRow key={field.id} field={field} readOnly={readOnly} />
                    ))}
                  </ul>
                </AccordionContent>
              </AccordionItem>
            );
          })}
        </Accordion>
      )}
    </section>
  );
}

function Uploader({ readOnly, hasSomething }: { readOnly: boolean; hasSomething: boolean }) {
  const picker = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState(false);
  const [over, setOver] = useState(false);
  // Files that did not go in, with the reason. They stay listed until dismissed or the next upload.
  const [skipped, setSkipped] = useState<{ name: string; why: string }[]>([]);

  async function upload(files: File[]) {
    if (files.length === 0) return;
    setBusy(true);
    const notAdded: { name: string; why: string }[] = [];
    let added = 0;
    for (const file of files) {
      if (!file.name.toLowerCase().endsWith(".pdf")) {
        notAdded.push({ name: file.name, why: "Not a PDF" });
        continue;
      }
      try {
        await uploadDocument(file);
        added += 1;
      } catch (error) {
        notAdded.push({ name: file.name, why: error instanceof Error ? error.message : "Upload failed" });
      }
    }
    await refreshAll();
    setSkipped(notAdded);
    if (added > 0) toast.success(`Added ${added} ${added === 1 ? "document" : "documents"}`);
    setBusy(false);
  }

  async function samples() {
    setBusy(true);
    try {
      await loadSamples();
      await refreshAll();
    } catch (error) {
      fail(error);
    }
    setBusy(false);
  }

  const drop = (event: DragEvent) => {
    event.preventDefault();
    setOver(false);
    if (!readOnly && !busy) upload([...event.dataTransfer.files]);
  };

  return (
    <div
      onDragOver={(event) => {
        event.preventDefault();
        setOver(true);
      }}
      onDragLeave={() => setOver(false)}
      onDrop={drop}
      className={cn(
        "flex flex-col items-center gap-3 rounded-2xl border-2 border-dashed bg-card/70 px-6 py-10 text-center transition-colors",
        over ? "border-primary bg-accent" : "border-input",
      )}
    >
      <input
        ref={picker}
        type="file"
        accept="application/pdf,.pdf"
        multiple
        hidden
        onChange={(event) => {
          upload([...(event.target.files ?? [])]);
          event.target.value = "";
        }}
      />
      <span className="grid size-12 place-items-center rounded-2xl bg-accent text-accent-foreground">
        {busy ? <Loader2Icon className="size-5 animate-spin" aria-hidden /> : <UploadCloudIcon className="size-5" aria-hidden />}
      </span>
      <p className="text-[1.05rem] font-semibold">{busy ? "Reading…" : "Drop PDFs here"}</p>
      <div className="flex flex-wrap justify-center gap-2">
        <Button disabled={readOnly || busy} onClick={() => picker.current?.click()}>
          Choose files
        </Button>
        <Button variant="outline" disabled={readOnly || busy} onClick={samples}>
          Use samples
        </Button>
        {hasSomething && <StartOver disabled={readOnly || busy} />}
      </div>
      <p className="flex items-center gap-1.5 text-xs text-muted-foreground">
        <ShieldCheckIcon className="size-3.5 text-success" aria-hidden />
        Personal details are removed before saving
      </p>
      {skipped.length > 0 && (
        <ul role="alert" className="w-full max-w-xl space-y-1 rounded-xl border border-amber-200 bg-amber-50 p-3 text-left text-sm text-amber-950">
          {skipped.map((file) => (
            <li key={file.name} className="flex items-start gap-2">
              <TriangleAlertIcon className="mt-0.5 size-4 shrink-0" aria-hidden />
              <span className="min-w-0 flex-1">
                <span className="font-medium">{file.name}</span> was not added. {file.why}
              </span>
            </li>
          ))}
          <li className="flex justify-end">
            <Button size="xs" variant="ghost" onClick={() => setSkipped([])}>
              <XIcon aria-hidden />
              Dismiss
            </Button>
          </li>
        </ul>
      )}
    </div>
  );
}

function RemoveDocument({ doc, disabled }: { doc: string; disabled: boolean }) {
  return (
    <Dialog>
      <DialogTrigger asChild>
        <Button variant="ghost" size="icon" disabled={disabled} aria-label={`Remove ${doc}`}>
          <Trash2Icon aria-hidden />
        </Button>
      </DialogTrigger>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Remove {doc}?</DialogTitle>
          <DialogDescription>Its values go too, confirmed or not.</DialogDescription>
        </DialogHeader>
        <DialogFooter>
          <DialogClose asChild>
            <Button variant="outline">Cancel</Button>
          </DialogClose>
          <DialogClose asChild>
            <Button
              variant="destructive"
              onClick={async () => {
                try {
                  await removeDocument(doc);
                  await refreshAll();
                } catch (error) {
                  fail(error);
                }
              }}
            >
              Remove
            </Button>
          </DialogClose>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

const text = (value: number | null) => (value == null ? "" : String(value));
const number = (value: string) => (value === "" ? null : Number(value));

/**
 * The part of your pay you type in. Salary and pay frequency are asked for when no document
 * states them (no offer letter); a typed value is used ahead of the documents. A yearly
 * bonus and pay that comes with every check are things the documents here never give.
 * Emptying a box and saving goes back to the documents, or to no bonus.
 */
function Pay({
  profile,
  frequencies,
  fields,
  readOnly,
  hasDocuments,
}: {
  profile: Profile;
  frequencies: string[];
  fields: Field[];
  readOnly: boolean;
  hasDocuments: boolean;
}) {
  const saved = {
    salary: text(profile.annual_salary),
    frequency: profile.pay_frequency ?? "",
    bonus: text(profile.bonus_percent),
    paid: profile.bonus_paid ?? "yearly",
    extra: text(profile.extra_pay_per_check),
    start: profile.start_date ?? "",
  };
  const [draft, setDraft] = useState(saved);
  const [busy, setBusy] = useState(false);
  const set = (change: Partial<typeof saved>) => setDraft((current) => ({ ...current, ...change }));
  const stated = (name: string) => fields.some((f) => f.name === name);
  const changed = (Object.keys(saved) as (keyof typeof saved)[]).some((key) => draft[key] !== saved[key]);
  const valid = [draft.salary, draft.bonus, draft.extra].every((value) => value === "" || Number(value) >= 0);

  async function save() {
    setBusy(true);
    try {
      // Only what changed is sent, so one box never rewrites another.
      const all: Partial<Profile> = {
        ...(draft.salary !== saved.salary && { annual_salary: number(draft.salary) }),
        ...(draft.frequency !== saved.frequency && { pay_frequency: draft.frequency || null }),
        ...(draft.bonus !== saved.bonus && { bonus_percent: number(draft.bonus) }),
        ...(draft.paid !== saved.paid && { bonus_paid: draft.paid as BonusPaid }),
        ...(draft.start !== saved.start && { start_date: draft.start || null }),
        ...(draft.extra !== saved.extra && { extra_pay_per_check: number(draft.extra) }),
      };
      await saveProfile(all);
      await refreshAll();
    } catch (error) {
      fail(error);
    }
    setBusy(false);
  }

  // The plan cannot start without these two. Say so when the uploads leave them out and nothing is typed yet.
  const needed = hasDocuments
    ? [
        !stated("offer.annual_salary") && profile.annual_salary == null && "your salary",
        !stated("offer.pay_frequency") && profile.pay_frequency == null && "how often you are paid",
      ].filter((what): what is string => !!what)
    : [];
  // Two documents that state it differently settle nothing; what you set here does.
  const disagree = (name: string) => fields.some((f) => f.name === name && (f.differs_from ?? []).length > 0);
  const disputed = [
    disagree("offer.annual_salary") && profile.annual_salary == null && "your salary",
    disagree("offer.pay_frequency") && profile.pay_frequency == null && "how often you are paid",
    disagree("offer.start_date") && !profile.start_date && "your start date",
  ].filter((what): what is string => !!what);
  const fromDocuments = (name: string) => (disagree(name) ? "Documents disagree" : stated(name) ? "From documents" : undefined);

  const amount = (id: string, label: string, key: "salary" | "bonus" | "extra", placeholder?: string) => (
    <div className="space-y-1.5">
      <Label htmlFor={id}>{label}</Label>
      <Input id={id} type="number" min={0} step="any" inputMode="decimal" className="w-40" placeholder={placeholder}
        value={draft[key]} disabled={readOnly} onChange={(event) => set({ [key]: event.target.value })} />
    </div>
  );

  return (
    <section id="pay" className="animate-rise scroll-mt-32 space-y-4 rounded-2xl bg-card p-6 shadow-card">
      <h2 className="text-[1.05rem] font-semibold">Pay</h2>
      {needed.length > 0 && (
        <p className="flex items-center gap-2 text-sm font-medium text-amber-800">
          <TriangleAlertIcon className="size-4 shrink-0" aria-hidden />
          Your documents do not say {needed.join(" or ")}. Set {needed.length > 1 ? "them" : "it"} here.
        </p>
      )}
      {disputed.length > 0 && (
        <p className="flex items-center gap-2 text-sm font-medium text-amber-800">
          <TriangleAlertIcon className="size-4 shrink-0" aria-hidden />
          Your documents disagree on {disputed.join(" and ")}. Set {disputed.length > 1 ? "them" : "it"} here, or correct one of them below.
        </p>
      )}
      <div className="flex flex-wrap items-end gap-3">
        {amount("pay-salary", "Annual salary ($)", "salary", fromDocuments("offer.annual_salary"))}
        <div className="space-y-1.5">
          <Label>Paid</Label>
          <Select value={draft.frequency} onValueChange={(frequency) => set({ frequency })} disabled={readOnly}>
            <SelectTrigger className="w-44" aria-label="Paid">
              <SelectValue placeholder={fromDocuments("offer.pay_frequency") ?? "Choose"} />
            </SelectTrigger>
            <SelectContent>
              {frequencies.map((name) => (
                <SelectItem key={name} value={name} className="capitalize">
                  {PAY_FREQUENCY[name] ?? name}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
        <div className="space-y-1.5">
          <Label htmlFor="pay-start">Start date</Label>
          <Input id="pay-start" type="date" className="w-44" value={draft.start} disabled={readOnly}
            onChange={(event) => set({ start: event.target.value })} />
        </div>
        {amount("pay-bonus", "Yearly bonus (% of salary)", "bonus")}
        <div className="space-y-1.5">
          <Label>Bonus paid</Label>
          <Select value={draft.paid} onValueChange={(paid) => set({ paid: paid as BonusPaid })} disabled={readOnly}>
            <SelectTrigger className="w-40" aria-label="Bonus paid">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {(["yearly", "twice_a_year", "quarterly", "monthly"] as const).map((name) => (
                <SelectItem key={name} value={name}>
                  {BONUS_PAID[name]}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
        {amount("pay-extra", "Extra pay per check ($)", "extra")}
        <Button disabled={readOnly || busy || !changed || !valid} onClick={save}>
          Save
        </Button>
      </div>
    </section>
  );
}

function StartOver({ disabled }: { disabled: boolean }) {
  return (
    <Dialog>
      <DialogTrigger asChild>
        <Button variant="ghost" disabled={disabled}>
          Start over
        </Button>
      </DialogTrigger>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Start over?</DialogTitle>
          <DialogDescription>Deletes your documents, confirmed values and quiz answers.</DialogDescription>
        </DialogHeader>
        <DialogFooter>
          <DialogClose asChild>
            <Button variant="outline">Cancel</Button>
          </DialogClose>
          <DialogClose asChild>
            <Button
              variant="destructive"
              onClick={async () => {
                try {
                  await startOver();
                  await refreshAll();
                  toast.success("Everything was deleted.");
                } catch (error) {
                  fail(error);
                }
              }}
            >
              Delete
            </Button>
          </DialogClose>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

export default function DocumentsPage() {
  const documents = useDocuments();
  const fields = useFields();
  const profile = useProfile();
  const options = useQuizOptions();
  const readOnly = useApiStatus() === "stub";
  const all = fields.data ?? [];
  const left = all.filter((f) => f.status !== "confirmed").length;
  const loaded = !!(profile.data && options.data && fields.data);

  // A link to #pay or #typed arrives before those cards exist; go to it once they do.
  useEffect(() => {
    if (loaded && window.location.hash) document.getElementById(window.location.hash.slice(1))?.scrollIntoView();
  }, [loaded]);

  return (
    <>
      <PageHeader title="Documents">Check each value against its page, then confirm it.</PageHeader>

      <Uploader readOnly={readOnly} hasSomething={(documents.data?.length ?? 0) > 0 || (!!profile.data && typedAnything(profile.data))} />

      {/* What you type in yourself: your pay, and anything the documents did not give. */}
      {profile.data && options.data && fields.data && (
        <>
          <Pay
            key={[profile.data.annual_salary, profile.data.pay_frequency, profile.data.bonus_percent, profile.data.bonus_paid, profile.data.start_date, profile.data.extra_pay_per_check].join("|")}
            profile={profile.data}
            hasDocuments={(documents.data?.length ?? 0) > 0}
            frequencies={options.data.pay_frequencies}
            fields={all}
            readOnly={readOnly}
          />
          <TypedValues profile={profile.data} fields={fields.data} readOnly={readOnly} />
        </>
      )}

      {documents.data && fields.data ? (
        documents.data.map((info) => (
          <DocumentCard key={info.doc} info={info} fields={all.filter((f) => f.doc === info.doc)} readOnly={readOnly} />
        ))
      ) : (
        <Skeleton className="h-56 w-full rounded-2xl" />
      )}

      {all.length > 0 && (
        <div className="sticky bottom-4 z-10 flex flex-wrap items-center justify-between gap-3 rounded-2xl bg-card/95 px-5 py-3 shadow-raised backdrop-blur">
          <p className="flex items-center gap-2 text-sm">
            {left === 0 ? (
              <>
                <CheckIcon className="size-4 text-success" aria-hidden />
                <span className="font-medium">All confirmed</span>
              </>
            ) : (
              <span className="font-medium tabular-nums">{left} left to confirm</span>
            )}
          </p>
          <Button asChild variant={left === 0 ? "default" : "outline"} className="group">
            <Link href="/quiz">
              Next
              <ArrowRightIcon className="transition-transform group-hover:translate-x-0.5" aria-hidden />
            </Link>
          </Button>
        </div>
      )}
    </>
  );
}
