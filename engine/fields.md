# Engine inputs

Every input each calculator needs, with its unit and where it comes from. **Doc** fields use the
ids in `docs/fields.schema.json` (`<doc>:<name>[:<plan>][:<coverage_tier>]`); the agent passes a
doc field only once its `status` is `confirmed`, and asks the user otherwise. **Quiz** fields come
from the app's profile quiz (names match `eval/profiles/default.json`). **Config** values come
from `config/tax_2026.json` through `engine/config.py`; calculators never take them as arguments.

Units: `usd_per_year`, `usd_per_paycheck`, `percent` (0–100, so 6 means 6%), `months`, `enum`,
`boolean`, `match_tiers`, `count`.

## For Documents and retrieval: fields not in the schema yet

| Field | Unit | Where | Used by |
|---|---|---|---|
| `health.coinsurance_percent` | percent | Benefits guide, per plan (synthetic guide p. 4: 20 / 20 / 10) | `benefits_cost`, only for an expected-claims year |
| `espp.months_until_eligible` | months | Benefits guide (Tyler summary p. 6: six months of service) | `espp` |
| `health.premium` for dental and vision | usd_per_paycheck | Benefits guide (synthetic p. 6) | `paycheck` (Section 125 lines) |
| `benefits.employer_credit` | usd_per_year | Offer letter or benefits guide (benefits fund / flex credits) | `benefits_cost` |
| `benefits.credit_leftover_to` | enum: forfeit, 401k, cash | Same place as the credit | `benefits_cost` |
| `retirement.employer_nonmatch` | usd_per_year | Offer letter or benefits guide (profit sharing, fixed employer contribution) | `contribution_order` |

## `paycheck`: take-home pay per check (Example 1)

| Input | Unit | Source | Notes |
|---|---|---|---|
| `annual_salary` | usd_per_year | Doc `offer_letter.pdf:offer.annual_salary`; quiz if no offer letter | Required. Ask if unconfirmed. |
| `pay_frequency` | enum: weekly, biweekly, semimonthly, monthly | Doc `offer.pay_frequency` | Required. Cross-check: `paystub.gross_pay` ≈ salary ÷ periods. |
| `filing_status` | enum: single, married_filing_jointly, married_filing_separately, head_of_household | Quiz (W-4 Step 1(c)) | Required. |
| `retirement_401k_percent` | percent | Quiz (401(k) slider) | Default 0. Guide's auto-enroll rate is 3%. |
| `retirement_401k_per_year` | usd_per_year | App (the 401(k) control) | The same choice in dollars, spread over the checks. Used instead of the percent when given. Output `retirement_401k` gives it per check, per year and as % of pay. |
| `retirement_401k_type` | enum: traditional, roth | Quiz | Default traditional. |
| `pretax_deductions` | {name: usd_per_paycheck} | Doc `health.premium:<plan>:<tier>` for the chosen plan and tier (quiz `health_plan`, `coverage`); dental/vision premiums; payroll HSA | Section 125: lowers every tax. |
| `after_tax_deductions` | {name: usd_per_paycheck} | `espp` result `per_check` | Lowers net pay only. |
| `other_taxable_earnings` | {name: usd_per_paycheck} | `benefits_cost` result `credit_left_over_per_check` (cash), stipends | Taxed as regular wages; 401(k) % applies to base only. |
| `state` | enum: CO | Quiz | Only Colorado is supported. |
| `city` | string | Quiz | Matched to `local` in the config (Denver today). |
| `w4` | {step2_checked: boolean, step3_credits, step4a_other_income, step4b_deductions: usd_per_year, step4c_extra: usd_per_paycheck} | Quiz (W-4 answers) | Defaults: unchecked, all 0. |
| `co_dr0004_allowance` | usd_per_year | Quiz (DR 0004 line 2) | Omit if no DR 0004: config default by filing status. |
| `co_dr0004_extra` | usd_per_paycheck | Quiz (DR 0004 line 3) | Default 0. |
| `include_monthly_local_tax` | boolean | App (first check of the month) | Default true. Output also gives net without it. |
| `ytd_fica_wages`, `ytd_401k` | usd_per_year | Pay stub year-to-date, or 0 | For the wage base, Additional Medicare and 401(k) limit. |

Config: `pay_periods`, `federal.withholding.*` (Pub 15-T line 1g and schedules), `federal.social_security.*`,
`federal.medicare.*`, `colorado.withholding.*` (DR 1098), `colorado.famli.*`, `local`, `retirement.deferral_limit_401k`.

## `benefits_cost`: yearly cost of each health plan (Example 2)

| Input | Unit | Source | Notes |
|---|---|---|---|
| `plans[].name` | string | Doc `health.plan_type:<plan>` (the `plan` key) | One entry per plan. |
| `plans[].premium_per_check` | usd_per_paycheck | Doc `health.premium:<plan>:<tier>` | Tier from quiz `coverage`. |
| `plans[].deductible` | usd_per_year | Doc `health.deductible:<plan>:<tier>` | |
| `plans[].out_of_pocket_max` | usd_per_year | Doc `health.out_of_pocket_max:<plan>:<tier>` | High-use year. |
| `plans[].hsa_eligible` | boolean | Doc `health.plan_type` = `hdhp` | |
| `plans[].employer_hsa_annual` | usd_per_year | Doc `health.employer_hsa_contribution:<plan>:<tier>` | Ignored on non-HSA plans. |
| `plans[].coinsurance_percent` | percent | Doc `health.coinsurance_percent` (new, see above) | Only with `expected_claims`. |
| `pay_frequency` | enum | Doc `offer.pay_frequency` | |
| `coverage` | enum: employee_only, employee_spouse, employee_children, family | Quiz | Picks the HSA limit. |
| `annual_salary` | usd_per_year | Doc `offer.annual_salary` | For the HSA tax saving's federal bracket. |
| `filing_status` | enum | Quiz | |
| `federal_marginal_rate` | fraction (0.22) | `paycheck` result `federal_marginal_rate` | Optional override of the bracket. |
| `expected_claims` | usd_per_year | Quiz ("expect surgery" / doctor visits) | Optional middle scenario. |
| `age` | count (years) | Quiz | HSA catch-up at 55+. |
| `employer_credit_annual` | usd_per_year | Doc `benefits.employer_credit` (new) | Benefits fund toward premiums. Default 0. |
| `leftover_credit_to` | enum: forfeit, 401k, cash | Doc `benefits.credit_leftover_to` (new) | Cash is valued after tax and needs `annual_salary`. |

Config: `pay_periods`, `hsa.*`, `colorado.withholding.rate`, `colorado.famli.*`, `federal.social_security.*`,
`federal.medicare.employee_rate`, `federal.withholding.*`.

## `contribution_order`: where saved dollars go first (Examples 3 and 5)

| Input | Unit | Source | Notes |
|---|---|---|---|
| `annual_salary` | usd_per_year | Doc `offer.annual_salary` | |
| `pay_frequency` | enum | Doc `offer.pay_frequency` | |
| `match_tiers` | match_tiers | Doc `benefits_guide.pdf:retirement.match_tiers`, or typed in | Cumulative: `up_to_percent_of_pay` is the top of each tier. `null` means the IRS deferral limit caps the match instead: the whole limit, or the share of it in `up_to_percent_of_irs_limit` ("up to 50% of the IRS limit"). `max_match_per_year` caps the match itself in dollars ("up to $6,000 a year"). `full_match_contribution()` and `employer_match_per_year()` answer in dollars for every kind. |
| `savings_goal_per_check` | usd_per_paycheck | Quiz | |
| `emergency_fund_months` | months | Quiz | Under the config target (3): emergency fund comes right after the match. |
| `hsa_eligible_plan` | boolean | Quiz `health_plan` + doc `health.plan_type` | |
| `employer_hsa_annual` | usd_per_year | Doc `health.employer_hsa_contribution:<plan>:<tier>` | |
| `coverage` | enum | Quiz | HSA limit tier. |
| `filing_status` | enum | Quiz | Roth IRA phase-out range. |
| `modified_agi` | usd_per_year | Quiz (optional) | Defaults to `annual_salary`. |
| `age` | count (years) | Quiz | 401(k) and IRA catch-up at 50+, HSA at 55+. |
| `employer_nonmatch_annual` | usd_per_year | Doc `retirement.employer_nonmatch` (new); plus leftover credit when it goes to the 401(k) | Shares the 415(c) limit with your contributions. |

Config: `pay_periods`, `retirement.*`, `hsa.*`, `planning.emergency_fund_target_months`.

## `espp`: money in, built-in gain, cautions (Example 4)

| Input | Unit | Source | Notes |
|---|---|---|---|
| `annual_salary` | usd_per_year | Doc `offer.annual_salary` | |
| `pay_frequency` | enum | Doc `offer.pay_frequency` | |
| `contribution_percent` | percent | Quiz `espp_percent` | Must not exceed `max_contribution_percent`. |
| `discount_percent` | percent | Doc `espp.discount_percent` | |
| `offering_period_months` | months | Doc `espp.offering_period_months` | |
| `lookback` | boolean | Doc `espp.lookback` | |
| `holding_period_months` | months, or null | Doc `espp.holding_period_months` | **null when the document doesn't say**; never assume 0. |
| `max_contribution_percent` | percent | Doc `espp.max_contribution_percent` | |
| `emergency_fund_months` | months | Quiz | Hard-case trigger. |
| `months_until_eligible` | months | Doc `espp.months_until_eligible` (new) | Default 0. |
| `start_price`, `end_price` | usd per share | User or illustration | Optional worked example. |

Config: `pay_periods`, `espp.section_423_annual_limit`, `planning.*`.

Output `hard_case_triggers` lists `holding_period`, `holding_period_not_stated` and
`no_emergency_fund` when they apply; any trigger means the answer must not say "always buy".

## `loan_vs_invest`: pay student loans faster, or invest? (Example 5)

| Input | Unit | Source | Notes |
|---|---|---|---|
| `student_loans` | [{balance: usd, rate_percent: percent, term_years: count, type}] | Quiz `student_loans` | `[]` means no loans. |
| `pay_frequency` | enum | Doc `offer.pay_frequency` | Turns each monthly minimum into a per-check one. |
| `match_tiers` | list | Doc `retirement.match_tiers` | The first tier's `match_percent` is the match's instant return. |
| `emergency_fund_months` | months, or null | Quiz | Null: no emergency-fund check is made. |

Config: `pay_periods`, `planning.assumed_stock_return_percent` (illustration, not guaranteed),
`planning.emergency_fund_target_months`, `federal.student_loan_interest_deduction_max`.

Output: each loan's minimum a month and a check, the totals, `match_return_percent`, each loan's
rate against the assumed return, `emergency_fund_ok`, the `order` money goes in, and a
`deduction_note`. The dollar amounts of the savings steps come from `contribution_order`, so a
loan question uses both calculators.

## `paycheck_split`: net pay into debt, savings, investing and bills (the app's split view)

| Input | Unit | Source | Notes |
|---|---|---|---|
| `net_pay` | usd_per_paycheck | `paycheck` result `net_pay` | Required. The buckets add up to this. |
| `pay_frequency` | enum | Doc `offer.pay_frequency` | Turns a monthly loan payment into a per-check one. |
| `contribution_steps` | list | `contribution_order` result `steps` | Only `emergency_fund` (savings) and `roth_ira` (investing) come out of net pay. |
| `student_loans` | [{balance: usd, rate_percent: percent, term_years: count}] | Quiz `student_loans` | Debt bucket: each loan's minimum payment. `term_years` is required (the quiz defaults it to 10). |
| `payroll_lines` | list | `paycheck` result `lines` | Optional. Lists the 401(k), HSA and ESPP money taken before net pay. |

Config: `pay_periods`. Added by User-facing app for the split view; `loan_payment_per_month` is the
level-amortization payment `loan_vs_invest` will also need.

## `bonus`: a yearly bonus and the withholding on it (typed in on the app's Pay card)

| Input | Unit | Source | Notes |
|---|---|---|---|
| `annual_salary` | usd_per_year | Doc `offer.annual_salary`, or typed in | Required. |
| `bonus_percent` | percent | Typed in (`bonus_percent`) | 10 means 10% of salary. Give this or `bonus_amount`. |
| `bonus_amount` | usd | Typed in | A dollar amount instead of a percent. |
| `ytd_fica_wages` | usd_per_year | Pay stub year-to-date | Optional. Defaults to the full salary (a year-end bonus). |

Config: `federal.withholding.supplemental_rate` and `supplemental_rate_limit` (new, IRS Pub 15 section 7),
`federal.social_security.*`, `federal.medicare.*`, `colorado.withholding.rate`, `colorado.famli.*`.
Added by User-facing app. Output `total_pay_per_year` (salary + bonus) is what the app passes to
`contribution_order` as `modified_agi`. Not modeled: 401(k) on a bonus (plan-specific), and one-time
payments with repayment terms such as relocation.

## `rsu`: a stock grant, split across its vesting dates (read from a stock award or typed in)

| Input | Unit | Source | Notes |
|---|---|---|---|
| `annual_salary` | usd_per_year | Doc `offer.annual_salary`, or typed in | For the wage bases in the withholding. |
| `grant_value` | usd | Doc `rsu.grant` (one record holding all four values), or typed in (`typed.rsu`) | The value the award states. |
| `vesting_years` | count (years) | Typed in | Until all of it has vested; 3.5 is fine. |
| `vests_per_year` | count | Typed in | 4 for quarterly. |
| `first_vest_months` | months | Typed in, optional | Months until the first vesting date; one interval when left out. The grant is split evenly across the dates from there to `vesting_years`. |
| `ytd_fica_wages` | usd | The app: salary plus the year's bonuses | Other pay that uses up the wage bases first. |

Vesting stock is withheld like a cash bonus of the same value, so this calls `bonus`. Added by
User-facing app. `income.yearly_pay(annual_salary, bonus=, stock_vesting=)` adds the year's pay up for
`contribution_order`'s `modified_agi`. Not modeled: the share price moving, grants that vest in uneven
parts, and stock options.

`bonuses(annual_salary, items)` (engine/bonus.py) takes every bonus typed in, each
`{"name", "percent" or "amount", "once", "payments_per_year"}`, and returns each one's withholding and the
totals. The percent or amount is for the whole year; `payments_per_year` (4 for quarterly) says how many
payments it arrives in, and each item comes back with `per_payment` and `net_per_payment`. They are
taken in order, so the wage bases are used up once across them.

## `hsa_election`: your own HSA money through payroll (engine/benefits_cost.py)

| Input | Unit | Source | Notes |
|---|---|---|---|
| `wanted_per_year` | usd_per_year | The app's HSA control (profile `hsa_per_year`) | What the person chooses to put in. |
| `pay_frequency` | enum | As for `paycheck` | For the per-check amount. |
| `coverage` | enum | Quiz | Self-only or family limit. |
| `employer_hsa_annual` | usd_per_year | Doc `health.employer_hsa_contribution` for the chosen plan, or typed in | Counts toward the limit. |
| `age` | count | Profile, optional | 55 or older raises the limit. |

Holds the choice to the room the limit leaves after the company's money, and gives the per-check amount.
The app passes that to `paycheck` as `pretax_deductions["hsa"]`, so it comes out before income tax,
Social Security and Medicare. Used only while the chosen plan is HSA-eligible. Added by User-facing app.

## `timeline`: when money arrives (engine/timeline.py)

| Input | Unit | Source | Notes |
|---|---|---|---|
| `start_date` | date | Doc `offer.start_date`, or typed in on the Pay card | The first day of work. |
| `pay_frequency` | enum | As for `paycheck` | Sets the paydays. |
| `net_pay` | usd_per_paycheck | `paycheck`'s `net_pay` | Passed in unchanged. |
| `bonuses` | list | `bonuses`'s `items` | Each is paid every 12 / `payments_per_year` months; a one-time one with the first paycheck. |
| `stock` | object | `rsu`'s result | Vests `vest_months` after the start date. |
| `months` | count | The app passes 48 | How far ahead to look. |

Returns every payment with its date, and each calendar month with running totals (`so_far`) so a screen can
show a one, two or four year window without adding anything up. Dates are estimates: the employer's pay
calendar and bonus dates decide the real ones. Added by User-facing app.

## Quiz fields the engine needs (for the User-facing app)

`filing_status`, `city`, `coverage`, `health_plan`, `emergency_fund_months`, `savings_goal_per_check`,
`retirement_401k_percent`, `retirement_401k_type`, `espp_percent`, `age`, and the W-4 / DR 0004
answers. `annual_salary` and `pay_frequency` only when there is no offer letter. Optional:
`expected_claims`, `modified_agi`.
