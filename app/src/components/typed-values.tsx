"use client";

// Typing in what no document gave: health plans, the 401(k) match, the stock purchase plan's
// terms, a stock grant (RSUs), more bonuses and the enrollment deadline. A typed value counts as confirmed and is used ahead of the documents;
// clearing it goes back to them. Saved in the profile's `typed` block (api/profile.py).

import { PlusIcon, Trash2Icon } from "lucide-react";
import { useEffect, useState, type ReactNode } from "react";
import { toast } from "sonner";

import { Accordion, AccordionContent, AccordionItem, AccordionTrigger } from "@/components/ui/accordion";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { saveProfile } from "@/lib/api";
import { BONUS_PAID, longDate, matchFormula, usd } from "@/lib/format";
import { refreshAll } from "@/lib/hooks";
import type { BonusPaid, Field, FieldValue, MatchTier, Profile, Typed, TypedBonus, TypedEspp, TypedPlan, TypedRsu } from "@/lib/types";

/** What the documents say for a field, so a form starts from it instead of from nothing. */
type Found = (name: string) => FieldValue | undefined;
const numberText = (value: FieldValue | undefined) => (typeof value === "number" ? String(value) : "");

/** Said under a form that was started from the documents and not saved yet. */
function FromDocuments() {
  return <p className="basis-full text-xs text-muted-foreground">Started from your documents. Add what is missing, then save.</p>;
}

const PLAN_TYPES: Record<TypedPlan["plan_type"], string> = { hdhp: "HDHP (with HSA)", ppo: "PPO", hmo: "HMO", epo: "EPO" };
// How a match is capped: by a percent of pay, by the IRS limit, by a share of the IRS limit,
// or by the most dollars the company adds in a year.
const BY_PAY = "pay";
const IRS_LIMIT = "irs_limit";
const IRS_SHARE = "irs_share";
const DOLLARS = "dollars";
const CAP_BOX: Record<string, string> = {
  [BY_PAY]: "Percent of pay (%)",
  [IRS_SHARE]: "Percent of the IRS limit (%)",
  [DOLLARS]: "Most the company adds a year ($)",
};

const filled = (...values: string[]) => values.every((value) => value !== "" && Number(value) >= 0);
const optional = (value: string) => (value === "" ? null : Number(value));

function Box({
  id,
  label,
  value,
  onChange,
  width = "w-32",
  disabled,
  type = "number",
}: {
  id: string;
  label: string;
  value: string;
  onChange: (value: string) => void;
  width?: string;
  disabled?: boolean;
  type?: "number" | "text" | "date";
}) {
  return (
    <div className="space-y-1.5">
      <Label htmlFor={id}>{label}</Label>
      <Input
        id={id}
        type={type}
        min={type === "number" ? 0 : undefined}
        step={type === "number" ? "any" : undefined}
        inputMode={type === "number" ? "decimal" : undefined}
        className={width}
        value={value}
        disabled={disabled}
        onChange={(event) => onChange(event.target.value)}
      />
    </div>
  );
}

function Chip({ children }: { children: ReactNode }) {
  return <span className="rounded-full bg-accent px-2 py-0.5 text-xs font-medium text-accent-foreground">{children}</span>;
}

function HealthPlans({ typed, save, disabled }: { typed: Typed; save: (next: Typed) => void; disabled: boolean }) {
  const blank = { name: "", plan_type: "ppo" as TypedPlan["plan_type"], premium: "", deductible: "", max: "", hsa: "" };
  const [draft, setDraft] = useState(blank);
  const set = (change: Partial<typeof blank>) => setDraft((current) => ({ ...current, ...change }));
  const ready = draft.name.trim() !== "" && filled(draft.premium, draft.deductible, draft.max);

  return (
    <div className="space-y-3">
      {typed.health_plans.length > 0 && (
        <ul className="divide-y rounded-xl border border-input">
          {typed.health_plans.map((plan) => (
            <li key={plan.name} className="flex items-center gap-3 px-3 py-2 text-sm">
              <span className="font-medium">{plan.name}</span>
              <span className="text-muted-foreground">
                {PLAN_TYPES[plan.plan_type]} · {usd(plan.premium_per_check)} a check
              </span>
              <Button
                className="ml-auto"
                variant="ghost"
                size="icon-xs"
                disabled={disabled}
                aria-label={`Remove ${plan.name}`}
                onClick={() => save({ ...typed, health_plans: typed.health_plans.filter((p) => p.name !== plan.name) })}
              >
                <Trash2Icon aria-hidden />
              </Button>
            </li>
          ))}
        </ul>
      )}
      <div className="flex flex-wrap items-end gap-3">
        <Box id="plan-name" label="Plan name" type="text" width="w-44" value={draft.name} disabled={disabled} onChange={(name) => set({ name })} />
        <div className="space-y-1.5">
          <Label>Type</Label>
          <Select value={draft.plan_type} onValueChange={(type) => set({ plan_type: type as TypedPlan["plan_type"] })} disabled={disabled}>
            <SelectTrigger className="w-40" aria-label="Plan type">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {Object.entries(PLAN_TYPES).map(([value, label]) => (
                <SelectItem key={value} value={value}>
                  {label}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
        <Box id="plan-premium" label="Premium per check ($)" width="w-40" value={draft.premium} disabled={disabled} onChange={(premium) => set({ premium })} />
        <Box id="plan-deductible" label="Deductible ($ a year)" width="w-40" value={draft.deductible} disabled={disabled} onChange={(deductible) => set({ deductible })} />
        <Box id="plan-max" label="Out-of-pocket max ($ a year)" width="w-44" value={draft.max} disabled={disabled} onChange={(max) => set({ max })} />
        {draft.plan_type === "hdhp" && (
          <Box id="plan-hsa" label="Company HSA money ($ a year)" width="w-44" value={draft.hsa} disabled={disabled} onChange={(hsa) => set({ hsa })} />
        )}
        <Button
          disabled={disabled || !ready}
          onClick={() => {
            const plan: TypedPlan = {
              name: draft.name.trim(),
              plan_type: draft.plan_type,
              premium_per_check: Number(draft.premium),
              deductible: Number(draft.deductible),
              out_of_pocket_max: Number(draft.max),
              employer_hsa_annual: draft.plan_type === "hdhp" ? Number(draft.hsa || 0) : 0,
            };
            save({ ...typed, health_plans: [...typed.health_plans.filter((p) => p.name !== plan.name), plan] });
            setDraft(blank);
          }}
        >
          <PlusIcon aria-hidden />
          Add plan
        </Button>
      </div>
    </div>
  );
}

function Match({ typed, save, disabled, found }: { typed: Typed; save: (next: Typed) => void; disabled: boolean; found: Found }) {
  const read = found("retirement.match_tiers");
  const now = typed.match ?? (Array.isArray(read) && read.length === 1 ? read[0] : null);
  const [percent, setPercent] = useState(now ? String(now.match_percent) : "");
  const [cap, setCap] = useState(() => {
    if (!now || now.up_to_percent_of_pay != null) return BY_PAY;
    if (now.up_to_percent_of_irs_limit != null) return IRS_SHARE;
    return now.max_match_per_year != null ? DOLLARS : IRS_LIMIT;
  });
  const [upTo, setUpTo] = useState(
    String(now?.up_to_percent_of_pay ?? now?.up_to_percent_of_irs_limit ?? now?.max_match_per_year ?? ""),
  );
  const amount = Number(upTo);
  const ready =
    filled(percent) && (cap === IRS_LIMIT || (filled(upTo) && amount > 0 && (cap === DOLLARS || amount <= 100)));
  const match = (): MatchTier => ({
    match_percent: Number(percent),
    up_to_percent_of_pay: cap === BY_PAY ? amount : null,
    up_to_percent_of_irs_limit: cap === IRS_SHARE ? amount : null,
    max_match_per_year: cap === DOLLARS ? amount : null,
  });
  return (
    <div className="flex flex-wrap items-end gap-3">
      <Box id="match-percent" label="Company matches (%)" width="w-40" value={percent} disabled={disabled} onChange={setPercent} />
      <div className="space-y-1.5">
        <Label>Of what you put in, up to</Label>
        <Select value={cap} onValueChange={setCap} disabled={disabled}>
          <SelectTrigger className="w-56" aria-label="Match limit">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value={BY_PAY}>A percent of pay</SelectItem>
            <SelectItem value={IRS_LIMIT}>The IRS limit</SelectItem>
            <SelectItem value={IRS_SHARE}>A percent of the IRS limit</SelectItem>
            <SelectItem value={DOLLARS}>A dollar amount of match</SelectItem>
          </SelectContent>
        </Select>
      </div>
      {cap !== IRS_LIMIT && (
        <Box
          id="match-up-to"
          label={CAP_BOX[cap]}
          width="w-56"
          value={upTo}
          disabled={disabled}
          onChange={setUpTo}
        />
      )}
      <Button disabled={disabled || !ready} onClick={() => save({ ...typed, match: match() })}>
        Save
      </Button>
      {typed.match && (
        <Button variant="ghost" disabled={disabled} onClick={() => save({ ...typed, match: null })}>
          Clear
        </Button>
      )}
    </div>
  );
}

function StockPlan({ typed, save, disabled, found }: { typed: Typed; save: (next: Typed) => void; disabled: boolean; found: Found }) {
  const now = typed.espp;
  // Nothing typed yet: begin with the terms the documents do state, so only the missing ones need typing.
  const read = {
    discount: numberText(found("espp.discount_percent")),
    period: numberText(found("espp.offering_period_months")),
    holding: numberText(found("espp.holding_period_months")),
    max: numberText(found("espp.max_contribution_percent")),
    lookback: found("espp.lookback") === true,
  };
  const fromDocuments = !now && (read.discount !== "" || read.period !== "" || read.holding !== "" || read.max !== "" || read.lookback);
  const [draft, setDraft] = useState({
    discount: now ? String(now.discount_percent) : read.discount,
    period: now ? String(now.offering_period_months) : read.period,
    holding: now ? (now.holding_period_months != null ? String(now.holding_period_months) : "") : read.holding,
    max: now ? (now.max_contribution_percent != null ? String(now.max_contribution_percent) : "") : read.max,
    lookback: now ? now.lookback : read.lookback,
  });
  const set = (change: Partial<typeof draft>) => setDraft((current) => ({ ...current, ...change }));
  const ready = filled(draft.discount, draft.period) && Number(draft.discount) < 100 && Number(draft.period) > 0;
  return (
    <div className="flex flex-wrap items-end gap-3">
      <Box id="espp-discount" label="Discount (%)" value={draft.discount} disabled={disabled} onChange={(discount) => set({ discount })} />
      <Box id="espp-period" label="Offering period (months)" width="w-44" value={draft.period} disabled={disabled} onChange={(period) => set({ period })} />
      <Box id="espp-holding" label="Holding period (months)" width="w-44" value={draft.holding} disabled={disabled} onChange={(holding) => set({ holding })} />
      <Box id="espp-max" label="Most you can put in (%)" width="w-44" value={draft.max} disabled={disabled} onChange={(max) => set({ max })} />
      <label className="flex h-8 items-center gap-2 text-sm">
        <Checkbox checked={draft.lookback} disabled={disabled} onCheckedChange={(checked) => set({ lookback: checked === true })} />
        Lookback
      </label>
      {fromDocuments && <FromDocuments />}
      <Button
        disabled={disabled || !ready}
        onClick={() => {
          const espp: TypedEspp = {
            discount_percent: Number(draft.discount),
            offering_period_months: Number(draft.period),
            lookback: draft.lookback,
            holding_period_months: optional(draft.holding),
            max_contribution_percent: optional(draft.max),
          };
          save({ ...typed, espp });
        }}
      >
        Save
      </Button>
      {now && (
        <Button variant="ghost" disabled={disabled} onClick={() => save({ ...typed, espp: null })}>
          Clear
        </Button>
      )}
    </div>
  );
}

function StockGrant({ typed, save, disabled, found }: { typed: Typed; save: (next: Typed) => void; disabled: boolean; found: Found }) {
  const read = found("rsu.grant");
  const now = typed.rsu ?? (read && typeof read === "object" && !Array.isArray(read) ? (read as TypedRsu) : null);
  const [value, setValue] = useState(now ? String(now.grant_value) : "");
  const [years, setYears] = useState(now ? String(now.vesting_years) : "4");
  const [perYear, setPerYear] = useState(now ? String(now.vests_per_year) : "4");
  const [first, setFirst] = useState(now?.first_vest_months != null ? String(now.first_vest_months) : "");
  // Left empty, the first date is one interval in: 3 months for quarterly, 12 for yearly.
  const ready = filled(value, years) && Number(years) > 0 && (first === "" || (Number(first) > 0 && Number(first) <= 12 * Number(years)));
  return (
    <div className="flex flex-wrap items-end gap-3">
      <Box id="rsu-value" label="Grant value ($)" width="w-40" value={value} disabled={disabled} onChange={setValue} />
      <Box id="rsu-years" label="Vests over (years)" width="w-36" value={years} disabled={disabled} onChange={setYears} />
      <div className="space-y-1.5">
        <Label>Vesting dates</Label>
        <Select value={perYear} onValueChange={setPerYear} disabled={disabled}>
          <SelectTrigger className="w-40" aria-label="Vesting dates">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="1">Once a year</SelectItem>
            <SelectItem value="2">Twice a year</SelectItem>
            <SelectItem value="4">Every quarter</SelectItem>
            <SelectItem value="12">Every month</SelectItem>
          </SelectContent>
        </Select>
      </div>
      <Box id="rsu-first" label="First date after (months)" width="w-44" value={first} disabled={disabled} onChange={setFirst} />
      <Button
        disabled={disabled || !ready}
        onClick={() =>
          save({
            ...typed,
            rsu: {
              grant_value: Number(value),
              vesting_years: Number(years),
              vests_per_year: Number(perYear),
              first_vest_months: optional(first),
            },
          })
        }
      >
        Save
      </Button>
      {now && (
        <Button variant="ghost" disabled={disabled} onClick={() => save({ ...typed, rsu: null })}>
          Clear
        </Button>
      )}
    </div>
  );
}

/** A bonus saved before "paid" existed says only whether it was one time. */
const paidOf = (bonus: TypedBonus): BonusPaid => bonus.paid ?? (bonus.once ? "once" : "yearly");
const bonusText = (bonus: TypedBonus) => {
  const size = bonus.percent != null ? `${bonus.percent}% of salary` : usd(bonus.amount ?? 0);
  const paid = paidOf(bonus);
  return paid === "once" ? `${size} · one time` : `${size} a year · paid ${BONUS_PAID[paid].toLowerCase()}`;
};

/** Bonuses beyond the Pay card's yearly one: a second yearly bonus, a signing or relocation payment. */
function Bonuses({ typed, save, disabled }: { typed: Typed; save: (next: Typed) => void; disabled: boolean }) {
  const blank = { name: "", size: "", unit: "percent", when: "yearly" as BonusPaid };
  const [draft, setDraft] = useState(blank);
  const set = (change: Partial<typeof blank>) => setDraft((current) => ({ ...current, ...change }));
  const taken = typed.bonuses.some((bonus) => bonus.name === draft.name.trim());
  const ready = draft.name.trim() !== "" && !taken && filled(draft.size) && Number(draft.size) > 0;

  return (
    <div className="space-y-3">
      {typed.bonuses.length > 0 && (
        <ul className="divide-y rounded-xl border border-input">
          {typed.bonuses.map((bonus) => (
            <li key={bonus.name} className="flex items-center gap-3 px-3 py-2 text-sm">
              <span className="font-medium">{bonus.name}</span>
              <span className="text-muted-foreground">{bonusText(bonus)}</span>
              <Button
                className="ml-auto"
                variant="ghost"
                size="icon-xs"
                disabled={disabled}
                aria-label={`Remove ${bonus.name}`}
                onClick={() => save({ ...typed, bonuses: typed.bonuses.filter((b) => b.name !== bonus.name) })}
              >
                <Trash2Icon aria-hidden />
              </Button>
            </li>
          ))}
        </ul>
      )}
      <div className="flex flex-wrap items-end gap-3">
        <Box id="bonus-name" label="Name" type="text" width="w-44" value={draft.name} disabled={disabled} onChange={(name) => set({ name })} />
        <Box id="bonus-size" label="A year" width="w-32" value={draft.size} disabled={disabled} onChange={(size) => set({ size })} />
        <div className="space-y-1.5">
          <Label>In</Label>
          <Select value={draft.unit} onValueChange={(unit) => set({ unit })} disabled={disabled}>
            <SelectTrigger className="w-36" aria-label="Bonus unit">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="percent">% of salary</SelectItem>
              <SelectItem value="dollars">Dollars</SelectItem>
            </SelectContent>
          </Select>
        </div>
        <div className="space-y-1.5">
          <Label>Paid</Label>
          <Select value={draft.when} onValueChange={(when) => set({ when: when as BonusPaid })} disabled={disabled}>
            <SelectTrigger className="w-40" aria-label="Bonus timing">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {Object.entries(BONUS_PAID).map(([value, label]) => (
                <SelectItem key={value} value={value}>
                  {label}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
        <Button
          disabled={disabled || !ready}
          onClick={() => {
            const size = Number(draft.size);
            const bonus: TypedBonus = {
              name: draft.name.trim(),
              percent: draft.unit === "percent" ? size : null,
              amount: draft.unit === "percent" ? null : size,
              paid: draft.when,
            };
            save({ ...typed, bonuses: [...typed.bonuses, bonus] });
          }}
        >
          <PlusIcon aria-hidden />
          Add
        </Button>
      </div>
    </div>
  );
}

function Deadline({ typed, save, disabled, found }: { typed: Typed; save: (next: Typed) => void; disabled: boolean; found: Found }) {
  const read = found("enrollment.deadline");
  const [date, setDate] = useState(typed.enrollment_deadline ?? (typeof read === "string" ? read : ""));
  return (
    <div className="flex flex-wrap items-end gap-3">
      <Box id="deadline" label="Enrollment deadline" type="date" width="w-44" value={date} disabled={disabled} onChange={setDate} />
      <Button disabled={disabled || date === ""} onClick={() => save({ ...typed, enrollment_deadline: date })}>
        Save
      </Button>
      {typed.enrollment_deadline && (
        <Button variant="ghost" disabled={disabled} onClick={() => save({ ...typed, enrollment_deadline: null })}>
          Clear
        </Button>
      )}
    </div>
  );
}

/** The four things that can be typed in, folded until opened. A chip shows what is set. */
const SECTIONS = ["health", "match", "stock", "rsu", "bonuses", "deadline"];
/** The section a link such as /documents#typed-stock asks for, or null. */
const asked = () => {
  const id = typeof window === "undefined" ? "" : window.location.hash.replace("#typed-", "");
  return SECTIONS.includes(id) ? id : null;
};

export function TypedValues({ profile, fields, readOnly }: { profile: Profile; fields: Field[]; readOnly: boolean }) {
  const [busy, setBusy] = useState(false);
  // A link from a waiting card opens the form that holds what it waits on. (This renders only in
  // the browser, after the profile has loaded, so reading the address here is safe.)
  const [open, setOpen] = useState<string[]>(() => (asked() ? [asked()!] : []));
  useEffect(() => {
    const follow = () => {
      const id = asked();
      if (!id) return;
      setOpen((now) => (now.includes(id) ? now : [...now, id]));
      document.getElementById(`typed-${id}`)?.scrollIntoView();
    };
    window.addEventListener("hashchange", follow);
    return () => window.removeEventListener("hashchange", follow);
  }, []);
  // A confirmed value first, so a form starts from what you have already checked.
  const found: Found = (name) =>
    (fields.find((f) => f.name === name && f.status === "confirmed") ?? fields.find((f) => f.name === name))?.value;
  // An API started before bonuses were added sends none.
  const typed: Typed = { ...profile.typed, bonuses: profile.typed.bonuses ?? [] };

  async function save(next: Typed) {
    setBusy(true);
    try {
      await saveProfile({ typed: next });
      await refreshAll();
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Could not save that.");
    }
    setBusy(false);
  }

  const disabled = readOnly || busy;
  // The forms start from what is saved; the key remounts them when that changes.
  const version = JSON.stringify(typed);
  const sections: { id: string; title: string; chip: ReactNode; form: ReactNode }[] = [
    {
      id: "health",
      title: "Health plans",
      chip: typed.health_plans.length > 0 && <Chip>{typed.health_plans.length}</Chip>,
      form: <HealthPlans typed={typed} save={save} disabled={disabled} />,
    },
    {
      id: "match",
      title: "401(k) match",
      chip: typed.match && <Chip>{matchFormula([typed.match])}</Chip>,
      form: <Match typed={typed} save={save} disabled={disabled} found={found} />,
    },
    {
      id: "stock",
      title: "Stock purchase plan (ESPP)",
      chip: typed.espp && <Chip>{typed.espp.discount_percent}% discount</Chip>,
      form: <StockPlan typed={typed} save={save} disabled={disabled} found={found} />,
    },
    {
      id: "rsu",
      title: "Stock grant (RSUs)",
      chip: typed.rsu && <Chip>{usd(typed.rsu.grant_value)}</Chip>,
      form: <StockGrant typed={typed} save={save} disabled={disabled} found={found} />,
    },
    {
      id: "bonuses",
      title: "More bonuses",
      chip: typed.bonuses.length > 0 && <Chip>{typed.bonuses.length}</Chip>,
      form: <Bonuses typed={typed} save={save} disabled={disabled} />,
    },
    {
      id: "deadline",
      title: "Enrollment deadline",
      chip: typed.enrollment_deadline && <Chip>{longDate(typed.enrollment_deadline)}</Chip>,
      form: <Deadline typed={typed} save={save} disabled={disabled} found={found} />,
    },
  ];

  return (
    <section id="typed" className="animate-rise scroll-mt-32 rounded-2xl bg-card shadow-card">
      <header className="px-6 pt-6">
        <h2 className="text-[1.05rem] font-semibold">Not in your documents?</h2>
      </header>
      <Accordion type="multiple" value={open} onValueChange={setOpen} className="px-3 pt-2 pb-3">
        {sections.map((section) => (
          <AccordionItem key={section.id} id={`typed-${section.id}`} value={section.id} className="scroll-mt-32 border-b-0">
            <AccordionTrigger className="rounded-xl px-3 py-2.5 hover:bg-muted/70 hover:no-underline">
              <span className="flex flex-wrap items-center gap-2 text-sm font-semibold">
                {section.title}
                {section.chip}
              </span>
            </AccordionTrigger>
            <AccordionContent key={version} className="px-3 pt-1 pb-3">
              {section.form}
            </AccordionContent>
          </AccordionItem>
        ))}
      </Accordion>
    </section>
  );
}
