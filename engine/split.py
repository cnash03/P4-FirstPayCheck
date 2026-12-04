"""How one check's net pay divides between debt, savings, investing and bills (the app's split view).

Net pay is what reaches the bank account, so anything payroll takes out first (401(k), HSA,
ESPP, premiums) is already gone: it is listed under `saved_before_net_pay`, never as a bucket.
From net pay, in this order:
  1. Debt: the minimum payment on each student loan.
  2. Savings: the emergency-fund step of `contribution_order`.
  3. Investing: the Roth IRA step of `contribution_order` (set aside each payday, not payroll).
  4. Bills and everything else: what is left.
Each bucket takes at most what remains, so the four always add up to net pay; a warning says
what did not fit.
"""
from .config import periods_per_year, resolve
from .money import cents, require_non_negative

# contribution_order steps that come out of the bank account, and the bucket each belongs to.
# Its other steps (401(k), HSA) are payroll deductions, already out of net pay.
STEP_BUCKETS = {"emergency_fund": "savings", "roth_ira": "investing"}
# paycheck lines that are savings or investing taken out before net pay.
PAYROLL_SAVINGS = ("401k_traditional", "401k_roth", "hsa", "espp")
BUCKETS = (("debt", "Debt"), ("savings", "Savings"), ("investing", "Investing"),
           ("bills", "Bills and everything else"))


def loan_payment_per_month(balance, rate_percent, term_years):
    """The fixed monthly payment that clears a loan in term_years (level amortization).

    balance: usd. rate_percent: yearly interest, 0-100 (4.5 means 4.5%). term_years: years left.
    """
    require_non_negative(balance=balance, rate_percent=rate_percent)
    if term_years is None or term_years <= 0:
        raise ValueError(f"term_years must be more than 0, got {term_years!r}")
    months = term_years * 12
    monthly_rate = rate_percent / 100 / 12
    if monthly_rate == 0:
        return cents(balance / months)
    return cents(balance * monthly_rate / (1 - (1 + monthly_rate) ** -months))


def paycheck_split(net_pay, pay_frequency, *, contribution_steps=None, student_loans=None,
                   payroll_lines=None, config=None):
    """Divide one check's net pay into debt, savings, investing and bills.

    net_pay: usd_per_paycheck, the `paycheck` result's net_pay.
    contribution_steps: the `contribution_order` result's steps. Only the emergency fund
      (savings) and the Roth IRA (investing) come out of net pay.
    student_loans: [{"balance", "rate_percent", "term_years"}] from the quiz. The debt bucket
      is their minimum payments, monthly payment x 12 / checks a year.
    payroll_lines: the `paycheck` result's lines, to list what was saved before net pay.
    """
    config = resolve(config)
    require_non_negative(net_pay=net_pay)
    periods = periods_per_year(pay_frequency, config)
    remaining = cents(net_pay)
    items = {bucket: [] for bucket, _ in BUCKETS}
    warnings = []

    def take(bucket, item_id, label, wanted, **extra):
        nonlocal remaining
        wanted = cents(wanted)
        amount = min(wanted, remaining)
        remaining = cents(remaining - amount)
        if amount < wanted:
            warnings.append(f"{label}: ${wanted:,.2f} a check does not fit in net pay; "
                            f"only ${amount:,.2f} is left for it.")
        items[bucket].append({"id": item_id, "label": label, "per_check": amount, **extra})

    loans = []
    for n, loan in enumerate(student_loans or [], start=1):
        per_month = loan_payment_per_month(loan["balance"], loan["rate_percent"], loan["term_years"])
        per_check = cents(per_month * 12 / periods)
        loans.append({"balance": loan["balance"], "rate_percent": loan["rate_percent"],
                      "term_years": loan["term_years"], "payment_per_month": per_month,
                      "payment_per_check": per_check})
        take("debt", f"student_loan_{n}", f"Student loan minimum payment ({loan['rate_percent']:g}%)",
             per_check, per_month=per_month)

    for bucket in ("savings", "investing"):
        for step in contribution_steps or []:
            if STEP_BUCKETS.get(step["id"]) == bucket and step["per_check"] > 0:
                take(bucket, step["id"], step["label"], step["per_check"])

    items["bills"].append({"id": "bills", "label": "Bills and everything else", "per_check": remaining})

    buckets = []
    for bucket, label in BUCKETS:
        amount = cents(sum(item["per_check"] for item in items[bucket]))
        buckets.append({"id": bucket, "label": label, "per_check": amount,
                        "percent_of_net_pay": round(100 * amount / net_pay, 1) if net_pay else 0.0,
                        "items": items[bucket]})

    return {
        "pay_frequency": pay_frequency,
        "periods_per_year": periods,
        "net_pay": cents(net_pay),
        "buckets": buckets,
        "total": cents(sum(b["per_check"] for b in buckets)),
        "saved_before_net_pay": [{"id": line["id"], "label": line["label"], "per_check": line["amount"]}
                                 for line in payroll_lines or [] if line["id"] in PAYROLL_SAVINGS],
        "loans": loans,
        "notes": [
            "Bills and everything else is what is left after the minimum loan payments and the savings "
            "steps; it is not a budget.",
            "401(k), HSA and ESPP money leaves before net pay, so it is listed apart from the split.",
        ],
        "warnings": warnings,
    }
