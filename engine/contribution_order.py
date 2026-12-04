"""Where each saved dollar goes first, in dollars per check (Appendix A, Example 3).

Order (the proposal's rule of thumb):
  1. 401(k) up to the full employer match.
  2. Emergency fund, if the profile has less than the target months saved. Stops here.
  3. HSA, only on an HSA-eligible plan, up to the limit minus company money.
  4. Roth IRA, up to the limit (reduced in the income phase-out, zero above it).
  5. Extra 401(k), up to the deferral limit.
Anything still left is reported as left over.

Match tiers are cumulative: [{"match_percent": 100, "up_to_percent_of_pay": 3},
{"match_percent": 50, "up_to_percent_of_pay": 5}] means 100% on the first 3% of pay and
50% on the next 2%. A tier with "up_to_percent_of_pay": None is capped by the IRS deferral
limit instead of by pay: every contribution is matched up to the limit ("50% of what you put
in, up to the IRS limit"), or up to a share of it when the tier also has
"up_to_percent_of_irs_limit" ("... up to 50% of the IRS limit"). "max_match_per_year" caps
the match itself in dollars ("50% of what you put in, up to $6,000 a year").
"""
import math

from .benefits_cost import hsa_limit
from .config import periods_per_year, resolve
from .money import cents, require_non_negative


def _top(tier, annual_salary=None, config=None):
    """Where a tier ends, as % of pay.

    A tier capped by pay ends at its percent. One capped by a share of the IRS limit, or by the
    most the company adds in a year, ends at a number of dollars, which is a percent of pay
    only once the salary is known. One with no cap covers all of pay, and the deferral limit
    does the capping.
    """
    if tier["up_to_percent_of_pay"] is not None:
        return tier["up_to_percent_of_pay"]
    share, most = tier.get("up_to_percent_of_irs_limit"), tier.get("max_match_per_year")
    if (share is None and most is None) or not annual_salary:
        return 100
    limit = resolve(config).get("retirement.deferral_limit_401k")
    matched = limit if share is None else share * limit / 100        # your own dollars that get matched
    if most is not None and tier["match_percent"]:
        matched = min(matched, most * 100 / tier["match_percent"])   # a 50% match of $6,000 takes $12,000 from you
    return min(100, 100 * matched / annual_salary)


def _sorted_tiers(match_tiers, annual_salary=None, config=None):
    tiers = sorted(match_tiers or [], key=lambda tier: _top(tier, annual_salary, config))
    for tier in tiers:
        require_non_negative(match_percent=tier["match_percent"], up_to_percent_of_pay=_top(tier, annual_salary, config))
        share = tier.get("up_to_percent_of_irs_limit")
        if share is not None and not 0 < share <= 100:
            raise ValueError(f"up_to_percent_of_irs_limit must be over 0 and at most 100, got {share!r}")
        if tier.get("max_match_per_year") is not None:
            require_non_negative(max_match_per_year=tier["max_match_per_year"])
    return tiers


def match_percent_of_pay(contribution_percent, match_tiers, annual_salary=None, config=None):
    """Employer match, as % of pay, for a contribution of `contribution_percent` of pay.

    annual_salary is needed when a tier is capped by a share of the IRS limit."""
    matched, floor = 0.0, 0.0
    for tier in _sorted_tiers(match_tiers, annual_salary, config):
        top = _top(tier, annual_salary, config)
        band = max(0.0, min(contribution_percent, top) - floor)
        matched += band * tier["match_percent"] / 100
        floor = top
    return matched


def full_match_percent(match_tiers):
    """The contribution, as % of pay, needed to get the whole match; None when the match has no
    percent cap. full_match_contribution answers for every kind of match, in dollars too."""
    tiers = _sorted_tiers(match_tiers)
    return tiers[-1]["up_to_percent_of_pay"] if tiers else 0


def full_match_contribution(annual_salary, match_tiers, config=None):
    """What to put in over a year to get the whole match.

    A match on a percent of pay ("50% of the first 6%") is full at that percent. A match on
    every contribution ("50% of what you put in, up to the IRS limit") is full only at the
    deferral limit, or at the stated share of it, and the limit caps the first kind as well.
    Returns {"per_year": usd, "percent_of_pay": percent, "at_irs_limit": bool, "in_dollars": bool};
    in_dollars says the plan states the cap against the IRS limit rather than as a percent of pay.
    """
    config = resolve(config)
    require_non_negative(annual_salary=annual_salary)
    tiers = _sorted_tiers(match_tiers, annual_salary, config)
    if not tiers or not annual_salary:
        return {"per_year": 0.0, "percent_of_pay": 0, "at_irs_limit": False, "in_dollars": False}
    limit = config.get("retirement.deferral_limit_401k")
    top = _top(tiers[-1], annual_salary, config)
    by_percent = annual_salary * top / 100
    at_limit = by_percent >= limit
    return {"per_year": cents(min(by_percent, limit)),
            "percent_of_pay": 100 * limit / annual_salary if at_limit else top,
            "at_irs_limit": at_limit,
            "in_dollars": tiers[-1]["up_to_percent_of_pay"] is None}


def employer_match_per_year(annual_salary, contribution_per_year, match_tiers, config=None):
    """The match earned in a year by putting in contribution_per_year (usd)."""
    require_non_negative(annual_salary=annual_salary, contribution_per_year=contribution_per_year)
    if not annual_salary:
        return 0.0
    percent = match_percent_of_pay(100 * contribution_per_year / annual_salary, match_tiers, annual_salary, config)
    return cents(annual_salary * percent / 100)



def roth_ira_limit(modified_agi, filing_status, age=None, config=None):
    """The Roth IRA limit after the income phase-out (IRS Pub 590-A worksheet)."""
    config = resolve(config)
    limit = config.get("retirement.ira_limit")
    if age is not None and age >= config.get("retirement.catch_up_age_ira"):
        limit += config.get("retirement.ira_catch_up")
    start, end = config.get("retirement.roth_ira_phaseout")[filing_status]
    if modified_agi <= start:
        return limit
    if modified_agi >= end:
        return 0
    reduced = limit - limit * (modified_agi - start) / (end - start)
    step = config.get("retirement.roth_ira_phaseout_round_up_to")
    reduced = math.ceil(reduced / step) * step
    return max(reduced, config.get("retirement.roth_ira_phaseout_minimum"))


def contribution_order(annual_salary, pay_frequency, match_tiers, savings_goal_per_check, *,
                       emergency_fund_months, hsa_eligible_plan=False, employer_hsa_annual=0,
                       coverage="employee_only", filing_status="single", modified_agi=None,
                       age=None, employer_nonmatch_annual=0, config=None):
    """Split a per-check savings goal across the accounts, in order.

    annual_salary: usd_per_year. match_tiers: from retirement.match_tiers.
    savings_goal_per_check: usd_per_paycheck the new hire wants to save (quiz).
    emergency_fund_months: months of expenses already saved (quiz).
    modified_agi: for the Roth IRA phase-out; defaults to annual_salary (errs toward
      reducing the Roth limit, never toward allowing too much).
    employer_nonmatch_annual: employer 401(k) money that doesn't depend on yours (profit
      sharing, a fixed contribution, unspent benefit credit swept in), usd_per_year. It is
      not take-home pay and doesn't use your deferral limit, but it shares the 415(c) limit.
    """
    config = resolve(config)
    require_non_negative(annual_salary=annual_salary, savings_goal_per_check=savings_goal_per_check,
                         emergency_fund_months=emergency_fund_months, employer_hsa_annual=employer_hsa_annual,
                         employer_nonmatch_annual=employer_nonmatch_annual)
    periods = periods_per_year(pay_frequency, config)
    gross = cents(annual_salary / periods)
    remaining = cents(savings_goal_per_check)
    steps, warnings = [], []
    roth_income = None

    def add(step_id, label, amount, note=None):
        nonlocal remaining
        exact = max(0, min(amount, remaining))
        amount = cents(exact)
        remaining = cents(remaining - amount)
        # The year's figure comes from the unrounded amount, so a limit reads 24,500.00, not 26 x 942.31.
        steps.append({"step": len(steps) + 1, "id": step_id, "label": label, "per_check": amount,
                      "per_year": cents(exact * periods), **({"note": note} if note else {})})
        return amount

    # Your own 401(k) room: the deferral limit, and also what the total-additions (415(c)) limit
    # leaves after employer money (full match + non-match). Catch-up sits outside 415(c).
    full = full_match_contribution(annual_salary, match_tiers, config)
    full_pct = full["percent_of_pay"]
    employer_annual_at_full_match = annual_salary * match_percent_of_pay(full_pct, match_tiers, annual_salary, config) / 100 \
        + employer_nonmatch_annual
    total_limit = config.get("retirement.total_additions_limit_415c")
    regular_room = max(0, min(config.get("retirement.deferral_limit_401k"), total_limit - employer_annual_at_full_match))
    if employer_annual_at_full_match >= total_limit:
        warnings.append(f"Employer 401(k) money (${employer_annual_at_full_match:,.2f}) reaches the ${total_limit:,} "
                        "total limit, so there is no room for your own regular contributions.")
    catch_up = (config.get("retirement.catch_up_401k")
                if age is not None and age >= config.get("retirement.catch_up_age_401k") else 0)
    max_401k_per_check = (regular_room + catch_up) / periods

    # 1. 401(k) to the full match. Worked from the year's amounts, so a year reads 12,250.00
    # rather than 26 times a rounded check.
    per_check_for_match = min(annual_salary * full_pct / 100 / periods, max_401k_per_check)
    wanted = cents(annual_salary * full_pct / 100 / periods)
    to_match = cents(per_check_for_match)
    if savings_goal_per_check < to_match:
        warnings.append(f"The savings goal is less than the ${to_match:,.2f} a check needed for the full match; "
                        "all of it goes to the 401(k) and part of the match is missed.")
    if not full_pct:
        label = "401(k) for the match"
    elif full["at_irs_limit"]:
        label = "401(k) to the IRS limit for the full match"
    elif full["in_dollars"]:
        label = f"401(k) at ${full['per_year']:,.2f} a year for the full match"
    else:
        label = f"401(k) at {full_pct:g}% of pay for the full match"
    step1 = add("401k_to_match", label, per_check_for_match,
                None if full_pct else "This plan has no match, so this step is $0.")
    # The exact percent when the whole step fits; otherwise what the dollars actually come to.
    contributed_pct = full_pct if step1 == to_match == wanted else (step1 / gross * 100 if gross else 0)
    match_pct = match_percent_of_pay(contributed_pct, match_tiers, annual_salary, config)
    match_per_check = cents(gross * match_pct / 100)

    # 2. Emergency fund first if there isn't one.
    target = config.get("planning.emergency_fund_target_months")
    if emergency_fund_months < target:
        add("emergency_fund", "Emergency fund", remaining,
            f"Less than {target:g} months saved: build the fund before the HSA, Roth IRA or extra 401(k).")
    else:
        # 3. HSA, only on an HSA-eligible plan; kept as a $0 step otherwise so the order reads the same.
        if hsa_eligible_plan:
            room = max(0, hsa_limit(coverage, age, config) - employer_hsa_annual)
            add("hsa", "HSA (your own money, through payroll)", room / periods)
        else:
            add("hsa", "HSA (your own money, through payroll)", 0,
                "Skipped: only the high-deductible plan has an HSA.")

        # 4. Roth IRA.
        magi = annual_salary if modified_agi is None else modified_agi
        roth_limit = roth_ira_limit(magi, filing_status, age, config)
        start, end = config.get("retirement.roth_ira_phaseout")[filing_status]
        roth_income = {"modified_agi": magi, "filing_status": filing_status, "phaseout_start": start,
                       "phaseout_end": end, "limit_per_year": roth_limit, "under_phaseout": magi <= start}
        if roth_limit == 0:
            warnings.append("Income is over the Roth IRA limit; a backdoor Roth or Roth 401(k) is the usual alternative.")
        add("roth_ira", "Roth IRA (opened outside work)", roth_limit / periods,
            "Not a payroll deduction: set this aside each payday.")

        # 5. Extra 401(k), up to the deferral limit.
        add("extra_401k", "Extra 401(k)", max_401k_per_check - step1)

    return {
        "tax_year": config.tax_year,
        "periods_per_year": periods,
        "gross_pay": gross,
        "full_match_contribution_percent": cents(full_pct),
        "full_match_contribution_per_year": full["per_year"],
        "full_match_at_irs_limit": full["at_irs_limit"],
        "match_percent_of_pay": match_pct,
        "match_per_check": match_per_check,
        "match_per_year": cents(annual_salary * match_pct / 100),
        "employer_nonmatch_per_check": cents(employer_nonmatch_annual / periods),
        "employer_nonmatch_per_year": cents(employer_nonmatch_annual),
        "employer_401k_total_per_year": cents(annual_salary * match_pct / 100 + employer_nonmatch_annual),
        "your_401k_room_per_year": cents(regular_room + catch_up),
        "steps": steps,
        # The Roth IRA income check (None while the emergency fund comes first).
        "roth_ira_income": roth_income,
        "left_over_per_check": remaining,
        "warnings": warnings,
        "sources": [config.source("retirement.deferral_limit_401k"), config.source("retirement.ira_limit"),
                    config.source("hsa.limit")],
    }
