"use client";

// Step 2: the six profile questions, one at a time, then a review. Answers are saved on the
// server and feed the calculators; nothing is kept in the browser.

import { ArrowLeftIcon, ArrowRightIcon, CheckIcon, PlusIcon, Trash2Icon } from "lucide-react";
import { useRouter } from "next/navigation";
import { useEffect, useState, type ReactNode } from "react";
import { toast } from "sonner";

import { PageHeader } from "@/components/page-header";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { saveProfile } from "@/lib/api";
import { COVERAGE, DOCTOR_VISITS, FILING_STATUS, usdShort } from "@/lib/format";
import { refreshAll, useApiStatus, useProfile, useQuizOptions } from "@/lib/hooks";
import type { Profile, QuizOptions, StudentLoan } from "@/lib/types";
import { cn } from "@/lib/utils";

// The profile value for a Colorado city with no local wage tax (as in eval/profiles/tyler.json).
const NO_LOCAL_TAX = "colorado_no_local_tax";
const EMERGENCY_FUND: [string, string][] = [
  ["0", "Nothing yet"],
  ["1", "1 month"],
  ["2", "2 months"],
  ["3", "3 to 5 months"],
  ["6", "6 months or more"],
];
const YES_NO: [string, string][] = [
  ["no", "No"],
  ["yes", "Yes"],
];

type LoanDraft = { balance: string; rate_percent: string; term_years: string; type: StudentLoan["type"] };
type Answers = { filing: string; city: string; coverage: string; visits: string; fund: string; hasLoans: string; loans: LoanDraft[] };
type Choice = { key: keyof Omit<Answers, "loans">; title: string; hint?: string; options: [string, string][] };

const NEW_LOAN: LoanDraft = { balance: "", rate_percent: "", term_years: "10", type: "federal" };

function loansValid(a: Answers) {
  if (a.hasLoans === "no") return true;
  return (
    a.hasLoans === "yes" &&
    a.loans.length > 0 &&
    a.loans.every((l) => Number(l.balance) > 0 && l.rate_percent !== "" && Number(l.rate_percent) >= 0 && Number(l.term_years) > 0)
  );
}

/** Big tappable choices. Real radio inputs underneath, so arrow keys and screen readers work. */
function Options({
  name,
  value,
  options,
  onChange,
  onPick,
}: {
  name: string;
  value: string;
  options: [string, string][];
  onChange: (value: string) => void;
  onPick?: () => void;
}) {
  return (
    <div role="radiogroup" className="grid gap-2.5 sm:grid-cols-2">
      {options.map(([key, label]) => {
        const selected = value === key;
        return (
          <label
            key={key}
            // A tap or click moves on by itself; choosing with the keyboard waits for Next.
            onPointerUp={onPick}
            className={cn(
              "flex cursor-pointer items-center gap-3 rounded-xl border bg-card px-4 py-3.5 text-sm font-medium shadow-[0_1px_2px_rgb(11_31_58/0.05)] transition-all hover:-translate-y-px hover:border-primary/50 has-[:focus-visible]:ring-3 has-[:focus-visible]:ring-ring/40",
              selected ? "border-primary bg-accent text-accent-foreground" : "border-input",
            )}
          >
            <input
              type="radio"
              name={name}
              id={`${name}-${key}`}
              value={key}
              checked={selected}
              onChange={() => onChange(key)}
              className="sr-only"
            />
            <span
              aria-hidden
              className={cn(
                "grid size-5 shrink-0 place-items-center rounded-full border transition-colors",
                selected ? "border-primary bg-primary text-primary-foreground" : "border-input bg-card",
              )}
            >
              {selected && <CheckIcon className="size-3" />}
            </span>
            {label}
          </label>
        );
      })}
    </div>
  );
}

function Loans({ answers, set }: { answers: Answers; set: (change: Partial<Answers>) => void }) {
  const setLoan = (i: number, change: Partial<LoanDraft>) =>
    set({ loans: answers.loans.map((loan, n) => (n === i ? { ...loan, ...change } : loan)) });
  return (
    <div className="space-y-4">
      <Options
        name="loans"
        value={answers.hasLoans}
        options={YES_NO}
        onChange={(value) =>
          set({ hasLoans: value, loans: value === "yes" && answers.loans.length === 0 ? [NEW_LOAN] : answers.loans })
        }
      />
      {answers.hasLoans === "yes" && (
        <div className="animate-rise space-y-3">
          {answers.loans.map((loan, i) => (
            <div key={i} className="flex flex-wrap items-end gap-3 rounded-xl border border-input bg-card p-4">
              <div className="space-y-1.5">
                <Label htmlFor={`balance-${i}`}>Balance ($)</Label>
                <Input id={`balance-${i}`} type="number" min={0} inputMode="decimal" className="w-32" value={loan.balance}
                  onChange={(e) => setLoan(i, { balance: e.target.value })} />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor={`rate-${i}`}>Interest rate (%)</Label>
                <Input id={`rate-${i}`} type="number" min={0} step="0.01" inputMode="decimal" className="w-28" value={loan.rate_percent}
                  onChange={(e) => setLoan(i, { rate_percent: e.target.value })} />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor={`term-${i}`}>Years left</Label>
                <Input id={`term-${i}`} type="number" min={1} inputMode="numeric" className="w-24" value={loan.term_years}
                  onChange={(e) => setLoan(i, { term_years: e.target.value })} />
              </div>
              <div className="space-y-1.5">
                <Label>Type</Label>
                <Select value={loan.type} onValueChange={(type) => setLoan(i, { type: type as StudentLoan["type"] })}>
                  <SelectTrigger className="w-32" aria-label="Loan type">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="federal">Federal</SelectItem>
                    <SelectItem value="private">Private</SelectItem>
                  </SelectContent>
                </Select>
              </div>
              {answers.loans.length > 1 && (
                <Button variant="ghost" size="icon" aria-label="Remove this loan"
                  onClick={() => set({ loans: answers.loans.filter((_, n) => n !== i) })}>
                  <Trash2Icon aria-hidden />
                </Button>
              )}
            </div>
          ))}
          <Button variant="outline" size="sm" onClick={() => set({ loans: [...answers.loans, NEW_LOAN] })}>
            <PlusIcon aria-hidden />
            Add a loan
          </Button>
        </div>
      )}
    </div>
  );
}

function Wizard({ profile, options, readOnly }: { profile: Profile; options: QuizOptions; readOnly: boolean }) {
  const router = useRouter();
  const [answers, setAnswers] = useState<Answers>({
    filing: profile.filing_status ?? "",
    city: profile.city == null ? "" : options.cities_with_local_tax.includes(profile.city) ? profile.city : NO_LOCAL_TAX,
    coverage: profile.coverage ?? "",
    visits: profile.doctor_visits ?? "",
    fund: profile.emergency_fund_months == null ? "" : String(profile.emergency_fund_months >= 6 ? 6 : profile.emergency_fund_months),
    hasLoans: profile.student_loans == null ? "" : profile.student_loans.length ? "yes" : "no",
    loans: (profile.student_loans ?? []).map((loan) => ({
      balance: String(loan.balance),
      rate_percent: String(loan.rate_percent),
      term_years: String(loan.term_years),
      type: loan.type,
    })),
  });
  const set = (change: Partial<Answers>) => setAnswers((current) => ({ ...current, ...change }));

  const choices: Choice[] = [
    { key: "filing", title: "How will you file your taxes?", hint: "Form W-4, Step 1(c)", options: Object.entries(FILING_STATUS) },
    {
      key: "city",
      title: "Which city do you work in?",
      hint: "Colorado only, for now",
      options: [...options.cities_with_local_tax.map((name): [string, string] => [name, name]), [NO_LOCAL_TAX, "Somewhere else in Colorado"]],
    },
    { key: "coverage", title: "Who will your health plan cover?", options: Object.entries(COVERAGE) },
    { key: "visits", title: "How often will you see a doctor this year?", hint: "Not counting free checkups", options: Object.entries(DOCTOR_VISITS) },
    { key: "fund", title: "How much have you saved for emergencies?", hint: "In months of living costs", options: EMERGENCY_FUND },
  ];
  const TOTAL = choices.length + 1; // the loans question is last
  const answered = (i: number) => (i < choices.length ? answers[choices[i].key] !== "" : loansValid(answers));
  const complete = Array.from({ length: TOTAL }, (_, i) => i).every(answered);

  // Someone coming back to change an answer lands on the review; a first visit starts at question 1.
  const [step, setStep] = useState(complete ? TOTAL : 0);
  const [saving, setSaving] = useState(false);
  const onReview = step === TOTAL;
  const next = () => setStep((s) => Math.min(s + 1, TOTAL));

  // Enter moves on once the question is answered.
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement;
      if (event.key !== "Enter" || onReview || !answered(step) || target.closest("button, [role=combobox]")) return;
      event.preventDefault();
      next();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });

  async function save() {
    setSaving(true);
    try {
      await saveProfile({
        filing_status: answers.filing,
        city: answers.city,
        coverage: answers.coverage,
        doctor_visits: answers.visits as Profile["doctor_visits"],
        emergency_fund_months: Number(answers.fund),
        student_loans:
          answers.hasLoans === "yes"
            ? answers.loans.map((l) => ({
                balance: Number(l.balance),
                rate_percent: Number(l.rate_percent),
                term_years: Number(l.term_years),
                type: l.type,
              }))
            : [],
      });
      await refreshAll();
      router.push("/dashboard");
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Could not save your answers.");
      setSaving(false);
    }
  }

  const labelOf = (choice: Choice) => choice.options.find(([key]) => key === answers[choice.key])?.[1] ?? "Not answered";
  const loansSummary =
    answers.hasLoans === "yes"
      ? answers.loans.map((l) => `${usdShort(Number(l.balance))} at ${l.rate_percent}%`).join(", ")
      : answers.hasLoans === "no" ? "No" : "Not answered";

  let body: ReactNode;
  if (onReview) {
    body = (
      <>
        <h2 className="text-2xl font-semibold">Check your answers</h2>
        <dl className="divide-y overflow-hidden rounded-xl border border-input bg-card">
          {[...choices.map((choice, i) => ({ i, title: choice.title, value: labelOf(choice) })),
            { i: choices.length, title: "Do you have student loans?", value: loansSummary }].map((row) => (
            <div key={row.i} className="flex items-center gap-4 px-4 py-3">
              <div className="min-w-0 flex-1">
                <dt className="text-xs text-muted-foreground">{row.title}</dt>
                <dd className="truncate text-sm font-medium">{row.value}</dd>
              </div>
              <Button size="xs" variant="ghost" onClick={() => setStep(row.i)}>
                Change
              </Button>
            </div>
          ))}
        </dl>
      </>
    );
  } else if (step < choices.length) {
    const choice = choices[step];
    body = (
      <>
        <div className="space-y-1.5">
          <h2 className="text-2xl font-semibold">{choice.title}</h2>
          {choice.hint && <p className="text-muted-foreground">{choice.hint}</p>}
        </div>
        <Options
          name={choice.key}
          value={answers[choice.key]}
          options={choice.options}
          onChange={(value) => set({ [choice.key]: value })}
          onPick={() => setTimeout(next, 220)}
        />
      </>
    );
  } else {
    body = (
      <>
        <h2 className="text-2xl font-semibold">Do you have student loans?</h2>
        <Loans answers={answers} set={set} />
      </>
    );
  }

  return (
    <div className="mx-auto max-w-2xl space-y-6">
      <div className="space-y-2">
        <p className="text-sm font-medium text-muted-foreground tabular-nums">
          {onReview ? "Review" : `${step + 1} of ${TOTAL}`}
        </p>
        <div className="flex gap-1.5" role="list" aria-label="Questions">
          {Array.from({ length: TOTAL }, (_, i) => (
            <button
              key={i}
              type="button"
              role="listitem"
              aria-label={`Question ${i + 1}${answered(i) ? ", answered" : ""}`}
              aria-current={i === step ? "step" : undefined}
              onClick={() => setStep(i)}
              className={cn(
                "h-1.5 flex-1 rounded-full transition-colors",
                i === step ? "bg-primary" : answered(i) ? "bg-primary/40 hover:bg-primary/60" : "bg-border hover:bg-input",
              )}
            />
          ))}
        </div>
      </div>

      <div key={step} className="animate-rise space-y-6 rounded-2xl bg-card p-6 shadow-card sm:p-8">
        {body}
      </div>

      {!onReview && step === TOTAL - 1 && answers.hasLoans === "yes" && !loansValid(answers) && (
        <p className="text-right text-sm text-muted-foreground">Fill in each loan&apos;s balance, rate and years left, or choose No.</p>
      )}
      <div className="flex items-center justify-between gap-3">
        <Button variant="ghost" disabled={step === 0} onClick={() => setStep((s) => s - 1)}>
          <ArrowLeftIcon aria-hidden />
          Back
        </Button>
        {onReview ? (
          <div className="flex items-center gap-3">
            {readOnly && <p className="text-sm text-muted-foreground">Start the API to save</p>}
            <Button size="lg" className="group" disabled={!complete || saving || readOnly} onClick={save}>
              See my plan
              <ArrowRightIcon className="transition-transform group-hover:translate-x-0.5" aria-hidden />
            </Button>
          </div>
        ) : (
          <Button disabled={!answered(step)} onClick={next}>
            {step === TOTAL - 1 ? "Review" : "Next"}
            <ArrowRightIcon aria-hidden />
          </Button>
        )}
      </div>
    </div>
  );
}

export default function QuizPage() {
  const profile = useProfile();
  const options = useQuizOptions();
  const readOnly = useApiStatus() === "stub";
  return (
    <>
      <PageHeader title="Quiz" />
      {profile.data && options.data ? (
        <Wizard profile={profile.data} options={options.data} readOnly={readOnly} />
      ) : (
        <Skeleton className="mx-auto h-80 w-full max-w-2xl rounded-2xl" />
      )}
    </>
  );
}
