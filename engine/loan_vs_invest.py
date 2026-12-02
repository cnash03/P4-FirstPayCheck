"""Student loans: pay them off faster, or invest? (Appendix A Example 5.)

Plain function, no model calls. It does not pick for the person; it lays out the facts the
answer rests on:
  - each loan's minimum payment, a month and a check (always paid; a bill, not savings)
  - the 401(k) match's instant return, which beats any loan rate
  - each loan's rate next to an assumed long-run stock return (config; not guaranteed)
  - the emergency fund check (config target): after the match, before extra loan payments or investing
  - the order the money goes in, and a note on the student loan interest deduction (config cap)

The dollar amounts of the savings steps (401(k) to the match, Roth IRA, what is left over) come
from contribution_order; this calculator gives the order and the loan side.
"""
from .config import periods_per_year, resolve
from .contribution_order import _sorted_tiers
from .money import cents
from .split import loan_payment_per_month

MONTHS_PER_YEAR = 12
RETURN_NOTE = "An assumed long-run stock return, for comparison only. It is not guaranteed."


def loan_vs_invest(student_loans, pay_frequency, match_tiers, *, emergency_fund_months=None, config=None):
    """The facts for "pay the loans faster or invest?".

    student_loans: [{"balance": usd, "rate_percent": percent, "term_years": years, "type": ...}]
      from the quiz. [] means no loans.
    pay_frequency: enum, from the offer letter; turns a monthly payment into a per-check one.
    match_tiers: the 401(k) match, as contribution_order takes it. [] means no match.
    emergency_fund_months: months saved, from the quiz; None when not answered (no check made).
    """
    config = resolve(config)
    periods = periods_per_year(pay_frequency, config)
    assumed = config.get("planning.assumed_stock_return_percent")
    target = config.get("planning.emergency_fund_target_months")
    deduction_max = config.get("federal.student_loan_interest_deduction_max")

    loans = []
    for loan in student_loans or []:
        monthly = loan_payment_per_month(loan["balance"], loan["rate_percent"], loan["term_years"])
        loans.append({**loan,
                      "min_payment_per_month": monthly,
                      "min_payment_per_check": cents(monthly * MONTHS_PER_YEAR / periods),
                      "vs_assumed_return": ("loan_rate_higher" if loan["rate_percent"] >= assumed
                                            else "invest_expected_higher")})
    per_month = cents(sum(loan["min_payment_per_month"] for loan in loans))

    tiers = _sorted_tiers(match_tiers)
    match_return = tiers[0]["match_percent"] if tiers and tiers[0]["match_percent"] else None
    fund_ok = None if emergency_fund_months is None else emergency_fund_months >= target

    # The same order as contribution_order: minimums (a bill) and the full match, then the fund.
    order = []
    if loans:
        order.append("loan_minimums")
    if match_return is not None:
        order.append("401k_to_match")
    if fund_ok is False:
        order.append("emergency_fund")
    if any(loan["vs_assumed_return"] == "loan_rate_higher" for loan in loans):
        order += ["extra_loan_payments", "roth_ira"]
    else:
        order += ["roth_ira", "extra_loan_or_401k" if loans else "extra_401k"]

    deduction_note = None
    if loans:
        deduction_note = (f"Student loan interest may be tax-deductible, up to ${deduction_max:,.0f} a year "
                          "(it phases out at higher incomes), which lowers a loan's effective rate a little.")
    return {
        "loans": loans,
        "min_payment_per_month_total": per_month,
        "min_payment_per_check_total": cents(per_month * MONTHS_PER_YEAR / periods),
        "match_return_percent": match_return,
        "assumed_return_percent": assumed,
        "assumed_return_note": RETURN_NOTE,
        "emergency_fund_ok": fund_ok,
        "emergency_fund_target_months": target,
        "order": order,
        "deduction_note": deduction_note,
        "sources": {key: config.source(key) for key in (
            "planning.assumed_stock_return_percent", "planning.emergency_fund_target_months",
            "federal.student_loan_interest_deduction_max")},
    }
