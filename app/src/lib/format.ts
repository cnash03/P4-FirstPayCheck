// How values are written on screen. Formatting only: no figure is computed here.

import type { FieldValue, MatchTier, Missing, TypedRsu, Unit } from "./types";

const dollars = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" });
const wholeDollars = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD", maximumFractionDigits: 0 });

/** A calculator figure, always to the cent: $2,417.36, -$32.00. */
export const usd = (amount: number) => dollars.format(amount);

/** An amount read from a document: cents only when it has them ($90,000, $4.50). */
export const usdShort = (amount: number) =>
  Number.isInteger(amount) ? wholeDollars.format(amount) : dollars.format(amount);

export const percent = (value: number) => `${value}%`;

/** "2027-02-03" as "February 3, 2027", read as a calendar date, not a UTC instant. */
export function longDate(iso: string) {
  const [year, month, day] = iso.split("-").map(Number);
  return new Date(year, month - 1, day).toLocaleDateString("en-US", { year: "numeric", month: "long", day: "numeric" });
}

/** "Jan 18, 2027" */
export function shortDate(iso: string) {
  const [year, month, day] = iso.split("-").map(Number);
  return new Date(year, month - 1, day).toLocaleDateString("en-US", { year: "numeric", month: "short", day: "numeric" });
}

/** "2027-01" as "Jan", or "Jan 2027" with the year. */
export function monthName(month: string, withYear = false) {
  const [year, index] = month.split("-").map(Number);
  return new Date(year, index - 1, 1).toLocaleDateString("en-US", withYear ? { month: "short", year: "numeric" } : { month: "short" });
}

/** How often a bonus is paid, as the forms and cards say it. */
export const BONUS_PAID: Record<string, string> = {
  yearly: "Once a year",
  twice_a_year: "Twice a year",
  quarterly: "Every quarter",
  monthly: "Every month",
  once: "One time",
};

/** Whole days from today to a date; negative once it has passed. */
export function daysUntil(iso: string) {
  const [year, month, day] = iso.split("-").map(Number);
  const now = new Date();
  const today = new Date(now.getFullYear(), now.getMonth(), now.getDate());
  return Math.round((new Date(year, month - 1, day).getTime() - today.getTime()) / 86_400_000);
}

export const PAY_FREQUENCY: Record<string, string> = {
  weekly: "weekly",
  biweekly: "every two weeks",
  semimonthly: "twice a month",
  monthly: "monthly",
};

export const COVERAGE: Record<string, string> = {
  employee_only: "Just me",
  employee_spouse: "Me and my spouse",
  employee_children: "Me and my children",
  family: "My whole family",
};

export const FILING_STATUS: Record<string, string> = {
  single: "Single",
  married_filing_jointly: "Married filing jointly",
  married_filing_separately: "Married filing separately",
  head_of_household: "Head of household",
};

export const DOCTOR_VISITS: Record<string, string> = {
  rarely: "Rarely",
  a_few_times: "A few times a year",
  often: "Often",
};

const ENUMS: Record<string, string> = {
  hdhp: "High-deductible (HDHP)",
  ppo: "PPO",
  hmo: "HMO",
  epo: "EPO",
  biweekly: "Every two weeks (biweekly)",
  semimonthly: "Twice a month (semimonthly)",
  weekly: "Weekly",
  monthly: "Monthly",
  forfeit: "Lost if unused",
  "401k": "Your 401(k)",
  cash: "Paid to you as taxable cash",
};

/** A choice as the screens say it: "biweekly" is "Every two weeks (biweekly)". */
export const enumLabel = (value: string) => ENUMS[value] ?? value;

const FIELD_LABELS: Record<string, string> = {
  "offer.annual_salary": "Annual salary",
  "offer.pay_frequency": "Pay frequency",
  "offer.start_date": "Start date",
  start_date: "Start date",
  "health.plan_type": "Plan type",
  "health.premium": "Premium per check",
  "health.deductible": "Deductible",
  "health.out_of_pocket_max": "Out-of-pocket maximum",
  "health.employer_hsa_contribution": "Company HSA money",
  "health.coinsurance_percent": "Your share after the deductible",
  "benefits.employer_credit": "Benefits credit",
  "benefits.credit_leftover_to": "Unused credit goes to",
  "retirement.match_tiers": "401(k) match",
  "retirement.employer_nonmatch": "Other company 401(k) money",
  "espp.discount_percent": "Stock plan discount",
  "espp.lookback": "Lookback",
  "espp.offering_period_months": "Offering period",
  "espp.holding_period_months": "Holding period",
  "espp.max_contribution_percent": "Most you can put in",
  "espp.months_until_eligible": "Wait before you can join",
  "enrollment.deadline": "Enrollment deadline",
  "paystub.gross_pay": "Gross pay",
  "paystub.pay_date": "Pay date",
  "rsu.grant": "Stock grant (RSUs)",
};

const QUIZ_LABELS: Record<string, string> = {
  filing_status: "filing status",
  city: "city",
  coverage: "who is covered",
  doctor_visits: "doctor visits",
  emergency_fund_months: "emergency savings",
  student_loans: "student loans",
};

const TIER_LABELS: Record<string, string> = {
  employee_only: "employee only",
  employee_spouse: "employee + spouse",
  employee_children: "employee + children",
  family: "family",
};

export const fieldLabel = (name: string) => FIELD_LABELS[name] ?? name;

/** Which form under "Not in your documents?" holds a value, as the anchor that opens it. */
export function typedSection(name: string) {
  if (name.startsWith("espp.")) return "typed-stock";
  if (name.startsWith("health.")) return "typed-health";
  if (name === "retirement.match_tiers") return "typed-match";
  if (name.startsWith("rsu.")) return "typed-rsu";
  if (name === "enrollment.deadline") return "typed-deadline";
  return "typed";
}
export const tierLabel = (tier: string) => TIER_LABELS[tier] ?? tier;

/**
 * "50% of the first 6% of pay"; tiers are cumulative, so a second one reads "then 50% up to 5%".
 * A tier capped by the IRS limit reads "50% of what you put in, up to the IRS limit", or
 * "... up to 50% of the IRS limit" when it stops at a share of it, or "... at most $6,000 a year
 * from the company" when the match itself is capped in dollars.
 */
export function matchFormula(tiers: MatchTier[]) {
  if (tiers.length === 0) return "No match";
  const top = (tier: MatchTier) => tier.up_to_percent_of_pay ?? 100;
  return [...tiers]
    .sort((a, b) => top(a) - top(b))
    .map((tier, i) => {
      if (tier.up_to_percent_of_pay == null) {
        if (tier.max_match_per_year != null) {
          return `${tier.match_percent}% of what you put in, at most ${usdShort(tier.max_match_per_year)} a year from the company`;
        }
        const cap = tier.up_to_percent_of_irs_limit == null ? "the IRS limit" : `${tier.up_to_percent_of_irs_limit}% of the IRS limit`;
        return i === 0 ? `${tier.match_percent}% of what you put in, up to ${cap}` : `then ${tier.match_percent}% up to ${cap}`;
      }
      return i === 0
        ? `${tier.match_percent}% of the first ${tier.up_to_percent_of_pay}% of pay`
        : `then ${tier.match_percent}% up to ${tier.up_to_percent_of_pay}%`;
    })
    .join(", ");
}

const VESTS: Record<number, string> = { 1: "once a year", 2: "twice a year", 4: "every quarter", 12: "every month" };

/** "$80,000 over 3.5 years, once a year, first after 6 months". */
export function stockGrant(grant: TypedRsu) {
  const years = `${grant.vesting_years} ${grant.vesting_years === 1 ? "year" : "years"}`;
  const first = grant.first_vest_months;
  return [
    `${usdShort(grant.grant_value)} over ${years}`,
    VESTS[grant.vests_per_year] ?? `${grant.vests_per_year} times a year`,
    first != null && `first after ${first} ${first === 1 ? "month" : "months"}`,
  ]
    .filter(Boolean)
    .join(", ");
}

/** A document value as the confirmation screen shows it. */
export function fieldValue(value: FieldValue, unit: Unit): string {
  if (Array.isArray(value)) return matchFormula(value);
  if (typeof value === "object") return stockGrant(value);
  if (typeof value === "boolean") return value ? "Yes" : "No";
  if (typeof value === "string") return unit === "date" ? longDate(value) : (ENUMS[value] ?? value);
  switch (unit) {
    case "usd_per_year":
      return `${usdShort(value)} a year`;
    case "usd_per_paycheck":
      return `${usd(value)} a check`;
    case "percent":
      return percent(value);
    case "months":
      return value === 1 ? "1 month" : `${value} months`;
    default:
      return String(value);
  }
}

/** One thing a blocked calculator is waiting for, in plain words. */
export function missingText(missing: Missing) {
  if (missing.reason === "quiz") return `Quiz: ${QUIZ_LABELS[missing.name] ?? missing.name}`;
  const what = [fieldLabel(missing.name), missing.plan, missing.coverage_tier && tierLabel(missing.coverage_tier)]
    .filter(Boolean)
    .join(", ");
  if (missing.reason === "conflict") {
    return `Documents disagree: ${what} (${(missing.documents ?? []).map((d) => d.doc).join(", ")})`;
  }
  return missing.reason === "unconfirmed" ? `Confirm: ${what}` : `Not found: ${what}`;
}
