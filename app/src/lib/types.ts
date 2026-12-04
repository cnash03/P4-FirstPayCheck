// The shapes the API returns (api/main.py). Calculator results are the engine's own dicts.

export type Unit =
  | "usd_per_year"
  | "usd_per_paycheck"
  | "percent"
  | "months"
  | "date"
  | "boolean"
  | "enum"
  | "match_tiers"
  | "stock_grant";

/**
 * up_to_percent_of_pay null: the match is capped by the IRS limit instead of by pay, the whole
 * limit or, with up_to_percent_of_irs_limit, that share of it. max_match_per_year is the most
 * the company adds in a year, in dollars.
 */
export type MatchTier = {
  match_percent: number;
  up_to_percent_of_pay: number | null;
  up_to_percent_of_irs_limit?: number | null;
  max_match_per_year?: number | null;
};
export type FieldValue = number | string | boolean | MatchTier[] | TypedRsu;

export type Field = {
  id: string;
  name: string;
  value: FieldValue;
  unit: Unit;
  plan?: string;
  coverage_tier?: string;
  doc: string;
  page: number;
  source_text?: string;
  status: "unconfirmed" | "confirmed";
  cite: string;
  /** Other documents that state this same field with a different value. Absent from an API started before this was added. */
  differs_from?: string[];
};

export type DocumentInfo = {
  doc: string;
  n_pages: number;
  /** Pages with readable text. 0 means the PDF is a scan. Absent from an API started before this was added. */
  text_pages?: number;
  /** Why it gave fewer values than expected, and where to type them in. Absent from an older API. */
  notes?: string[];
  redactions: Record<string, number>;
  ingested_at: string;
};

export type IngestSummary = {
  doc: string;
  pages: number;
  fields: number;
  redactions: Record<string, number>;
  skipped: boolean;
};

export type PageText = { doc: string; page: number; cite: string; text: string };

export type StudentLoan = {
  balance: number;
  rate_percent: number;
  term_years: number;
  type: "federal" | "private";
};

export type Profile = {
  filing_status: string | null;
  city: string | null;
  coverage: string | null;
  doctor_visits: "rarely" | "a_few_times" | "often" | null;
  emergency_fund_months: number | null;
  student_loans: StudentLoan[] | null;
  health_plan: string | null;
  /** The 401(k) choice in dollars a year (the app's control). */
  retirement_401k_per_year: number | null;
  retirement_401k_percent: number | null;
  retirement_401k_type: "traditional" | "roth";
  espp_percent: number;
  /** Your own HSA money through payroll, dollars a year. Used only while the chosen plan has an HSA. */
  hsa_per_year?: number | null;
  savings_goal_per_check: number;
  age: number | null;
  annual_salary: number | null;
  pay_frequency: string | null;
  /** Expected yearly bonus, percent of salary. Typed in on the Pay card. */
  bonus_percent: number | null;
  /** How often that bonus is paid. Absent from an API started before this was added. */
  bonus_paid?: BonusPaid;
  /** First day of work, typed in when no document states it. */
  start_date?: string | null;
  /** Other taxable pay on every check. Typed in on the Pay card. */
  extra_pay_per_check: number | null;
  /** Values typed in because no document gave them. */
  typed: Typed;
  checklist_done: string[];
};

export type TypedPlan = {
  name: string;
  plan_type: "hdhp" | "ppo" | "hmo" | "epo";
  premium_per_check: number;
  deductible: number;
  out_of_pocket_max: number;
  employer_hsa_annual: number;
};
export type TypedEspp = {
  discount_percent: number;
  offering_period_months: number;
  lookback: boolean;
  holding_period_months: number | null;
  max_contribution_percent: number | null;
};
export type TypedRsu = {
  grant_value: number;
  vesting_years: number;
  vests_per_year: number;
  /** Months until the first vesting date. Null: one regular interval in. */
  first_vest_months?: number | null;
};
/** How often a bonus is paid. "once" is a one-time payment (signing, relocation). */
export type BonusPaid = "yearly" | "twice_a_year" | "quarterly" | "monthly" | "once";
/** A bonus beyond the Pay card's yearly one: a percent of salary or an amount for the year, and how often it is paid. */
export type TypedBonus = { name: string; percent: number | null; amount: number | null; paid: BonusPaid; once?: boolean };
export type Typed = {
  health_plans: TypedPlan[];
  match: MatchTier | null;
  espp: TypedEspp | null;
  rsu: TypedRsu | null;
  bonuses: TypedBonus[];
  enrollment_deadline: string | null;
};

export type QuizOptions = {
  tax_year: number;
  cities_with_local_tax: string[];
  pay_frequencies: string[];
};

// ---- the plan ----

/** A confirmed field a calculator read, for the page link under a figure. */
export type InputSource = {
  field_id?: string;
  name: string;
  plan?: string | null;
  coverage_tier?: string | null;
  value: FieldValue;
  unit?: Unit;
  doc?: string;
  page?: number;
  cite?: string;
  /** Set when the value was typed in rather than read from a document. */
  source?: "quiz" | "typed";
};

export type Missing = {
  reason: "unconfirmed" | "not_found" | "quiz" | "conflict";
  /** For a conflict: the confirmed values that disagree. */
  documents?: { field_id: string; doc: string; page: number; value: FieldValue }[];
  name: string;
  plan?: string | null;
  coverage_tier?: string | null;
  field_id?: string;
  doc?: string;
  page?: number;
};

export type Section<Result> =
  | { status: "ok"; calculator: string; result: Result; inputs: InputSource[]; args: Record<string, unknown> }
  | { status: "blocked"; calculator: string; missing: Missing[]; inputs: InputSource[]; waiting_on?: string }
  | { status: "error"; calculator: string; message: string; inputs: InputSource[] };

export type SourceNote = { source: string; tax_year: number };

export type PaycheckLine = { id: string; label: string; amount: number; kind: "pretax" | "tax" | "after_tax" };

export type PaycheckResult = {
  tax_year: number;
  pay_frequency: string;
  periods_per_year: number;
  base_pay: number;
  /** Pay on top of base pay, by name: {"extra_pay": 200}. */
  other_taxable_earnings: Record<string, number>;
  gross_pay: number;
  lines: PaycheckLine[];
  deductions: Record<string, number>;
  net_pay: number;
  net_pay_without_monthly_local_tax: number;
  federal_marginal_rate: number;
  notes: string[];
  warnings: string[];
  sources: SourceNote[];
};

export type PlanCost = {
  name: string;
  hsa_eligible: boolean;
  premiums_per_year: number;
  employer_hsa_per_year: number;
  employer_hsa_per_check: number;
  low_use_year: number;
  high_use_year: number;
};

export type BenefitsResult = {
  tax_year: number;
  coverage: string;
  periods_per_year: number;
  plans: PlanCost[];
  cheapest_low_use: string;
  cheapest_high_use: string;
  notes: string[];
  sources: SourceNote[];
  hsa?: {
    plan: string;
    annual_limit: number;
    own_room_per_year: number;
    own_room_per_check: number;
    tax_savings_at_max: number;
  };
};

export type ContributionStep = {
  step: number;
  id: string;
  label: string;
  per_check: number;
  per_year: number;
  note?: string;
};

export type ContributionResult = {
  tax_year: number;
  gross_pay: number;
  full_match_contribution_percent: number;
  full_match_contribution_per_year: number;
  full_match_at_irs_limit: boolean;
  match_percent_of_pay: number;
  match_per_check: number;
  match_per_year: number;
  steps: ContributionStep[];
  left_over_per_check: number;
  warnings: string[];
  sources: SourceNote[];
};

export type EsppResult = {
  tax_year: number;
  contribution_percent: number;
  per_check: number;
  per_offering_period: number;
  offering_period_months: number;
  built_in_gain_per_period: number;
  built_in_return_percent: number;
  lookback: boolean;
  holding_period_months: number | null;
  months_until_eligible: number;
  cautions: { id: string; message: string }[];
  hard_case_triggers: string[];
  rule_of_thumb: string;
  sources: SourceNote[];
};

export type BonusItem = {
  name: string;
  once: boolean;
  percent: number | null;
  amount: number;
  lines: PaycheckLine[];
  withheld: number;
  net: number;
  /** How many payments the year's amount arrives in, and what one of them is before and after withholding. */
  payments_per_year: number;
  per_payment: number;
  net_per_payment: number;
};

/** Every bonus typed in (engine/bonus.py, bonuses): each one, and the totals. */
export type BonusResult = {
  tax_year: number;
  items: BonusItem[];
  amount: number;
  /** The part that comes back each year, and the part paid one time. */
  yearly: number;
  one_time: number;
  lines: PaycheckLine[];
  withheld: number;
  net: number;
  total_pay_per_year: number;
  notes: string[];
  sources: SourceNote[];
};

export type RsuResult = {
  tax_year: number;
  grant_value: number;
  vesting_years: number;
  vests_per_year: number;
  /** How many vesting dates the grant is split across, and months until the first. */
  vests: number;
  first_vest_months: number;
  per_year: number;
  per_vest: number;
  /** What vests in the first 12 months. */
  first_year: number;
  lines: PaycheckLine[];
  withheld_per_year: number;
  net_per_year: number;
  cautions: { id: string; message: string }[];
  rule_of_thumb: string;
  notes: string[];
  sources: SourceNote[];
};

export type TimelineEvent = {
  date: string;
  kind: "paycheck" | "bonus" | "stock";
  name: string;
  /** Before withholding; null for a paycheck. */
  amount: number | null;
  net: number;
};
export type TimelineSums = { paychecks: number; bonuses: number; stock: number; total: number };
export type TimelineMonth = TimelineSums & { month: string; checks: number; so_far: TimelineSums };

/** When money arrives (engine/timeline.py): every payment, and each calendar month with running totals. */
export type TimelineResult = {
  start_date: string;
  end_date: string;
  months: number;
  first_paycheck: string | null;
  events: TimelineEvent[];
  by_month: TimelineMonth[];
  notes: string[];
};

export type SplitItem = { id: string; label: string; per_check: number; per_month?: number };
export type SplitBucket = {
  id: "debt" | "savings" | "investing" | "bills";
  label: string;
  per_check: number;
  percent_of_net_pay: number;
  items: SplitItem[];
};

export type SplitResult = {
  pay_frequency: string;
  net_pay: number;
  buckets: SplitBucket[];
  total: number;
  saved_before_net_pay: { id: string; label: string; per_check: number }[];
  loans: { balance: number; rate_percent: number; payment_per_month: number; payment_per_check: number }[];
  notes: string[];
  warnings: string[];
};

/** The 401(k) choice every way the control shows it. Null until take-home can be worked out. */
export type Choice401k = {
  per_year: number | null;
  per_check: number | null;
  percent_of_pay: number | null;
  limit_per_year: number | null;
  full_match_per_year: number | null;
  full_match_at_irs_limit: boolean;
  /** What the company adds in a year at this amount. */
  match_per_year: number | null;
  type: "traditional" | "roth";
};

/** Your own HSA money through payroll. Only `eligible` while the chosen plan has no HSA. */
export type ChoiceHsa = {
  eligible: boolean;
  per_year?: number;
  per_check?: number;
  /** The IRS limit less the company's money: the most you can add. */
  room_per_year?: number;
  limit_per_year?: number;
  employer_per_year?: number;
};

export type Controls = {
  health_plan: string | null;
  health_plans: string[];
  retirement_401k: Choice401k;
  /** Absent from an API started before this was added. */
  hsa?: ChoiceHsa;
  espp_percent: number;
  espp_max_percent: number | null;
  espp_offered: boolean;
  savings_goal_per_check: number;
};

export type DatedField = InputSource & { status: "unconfirmed" | "confirmed" };

export type ChecklistItem = {
  id: string;
  auto: boolean;
  done: boolean;
  label: string;
  cite?: string | null;
  plan?: string | null;
  full_match_per_year?: number | null;
};

export type Plan = {
  profile: Profile;
  controls: Controls;
  ready: { documents: number; fields_total: number; fields_confirmed: number; quiz: boolean };
  sections: {
    paycheck: Section<PaycheckResult>;
    benefits: Section<BenefitsResult> & {
      highlight?: { doctor_visits: string; basis: "low_use" | "high_use"; plan: string };
    };
    contribution_order: Section<ContributionResult>;
    espp: Section<EsppResult> & { example?: EsppResult };
    split: Section<SplitResult>;
    /** Present only when a bonus was typed in. */
    bonus?: Section<BonusResult>;
    /** Present only when a stock grant was read from a document or typed in. */
    rsu?: Section<RsuResult>;
    /** Absent from an API started before this was added. */
    timeline?: Section<TimelineResult>;
  };
  checklist: { deadline: DatedField | null; start_date: DatedField | null; items: ChecklistItem[] };
};

/** The profile keys the dashboard's controls change. */
export type WhatIf = Partial<
  Pick<
    Profile,
    "health_plan" | "retirement_401k_per_year" | "retirement_401k_type" | "espp_percent" | "savings_goal_per_check" | "hsa_per_year"
  >
>;

export type Disclaimer = { plan_screen: string; estimate_note: string; chat_footer: string };

export type GlossaryTerm = { term: string; aliases: string[]; definition: string; see_also: string[] };

// ---- chat (the contract in api/chat.py) ----

export type ToolCall = { name: string; args: Record<string, unknown>; result: unknown };

/** One earlier message, sent with a new question so a follow-up makes sense. Memory only. */
export type ChatTurn = { role: "user" | "assistant"; content: string };

export type ChatEvent =
  | { type: "tool_call"; id: string; name: string; args: Record<string, unknown> }
  | { type: "tool_result"; id: string; name: string; result: unknown }
  | { type: "text"; text: string }
  | {
      type: "done";
      agent: string;
      answer: string;
      tool_calls: ToolCall[];
      citations: { doc: string; page: number }[];
      usage: unknown[];
    }
  | { type: "error"; message: string };
