"""A yearly bonus: how much it is, and roughly what arrives after withholding.

A bonus is "supplemental wages". When it is paid apart from a regular check, payroll withholds
federal income tax at one flat rate instead of using the paycheck tables (IRS Pub 15,
section 7), which is why a bonus looks more heavily taxed than regular pay. Social Security,
Medicare and Colorado FAMLI come out as on any wages. Colorado publishes no separate bonus
rate; its DR 1098 rate is applied to the whole bonus, because regular pay has already used
the yearly allowance.

Withholding is not the tax. The bonus is ordinary income on the return, and the difference
is refunded or owed then.
"""
from .config import resolve
from .money import cents, require_non_negative

NOTES = [
    "Withholding, not the final tax: a bonus is ordinary income on your return, and the difference "
    "is refunded or owed then.",
    "Colorado has no separate bonus rate, so its regular rate is applied to the whole bonus.",
    "No 401(k) is taken out here: whether your percentage applies to a bonus depends on the plan.",
    "An expected bonus is not a promised one; the terms are in your offer.",
]


def _sources(config):
    return [config.source("federal.withholding.supplemental_rate"), config.source("colorado.withholding.rate"),
            config.source("federal.social_security.employee_rate")]


def bonus(annual_salary, *, bonus_percent=None, bonus_amount=None, ytd_fica_wages=None, state="CO", config=None):
    """The bonus before tax, each amount withheld from it, and what is left.

    annual_salary: usd_per_year. Give bonus_percent (0-100 of salary, so 10 means 10%) or
    bonus_amount (usd), not both. ytd_fica_wages: wages already paid in the year when the
    bonus arrives, for the Social Security and FAMLI wage bases and the Additional Medicare
    threshold; defaults to the full salary, as for a bonus paid at year end.
    """
    config = resolve(config)
    if state != "CO":
        raise ValueError(f"only Colorado withholding is supported, got state={state!r}")
    if (bonus_percent is None) == (bonus_amount is None):
        raise ValueError("give bonus_percent or bonus_amount, one of them")
    require_non_negative(annual_salary=annual_salary)
    if bonus_percent is not None:
        require_non_negative(bonus_percent=bonus_percent)
        amount = cents(annual_salary * bonus_percent / 100)
    else:
        require_non_negative(bonus_amount=bonus_amount)
        amount = cents(bonus_amount)
    limit = config.get("federal.withholding.supplemental_rate_limit")
    if amount > limit:
        raise ValueError(f"a bonus over ${limit:,} is withheld at a higher rate that is not modeled")
    ytd = annual_salary if ytd_fica_wages is None else ytd_fica_wages
    require_non_negative(ytd_fica_wages=ytd)

    federal_rate = config.get("federal.withholding.supplemental_rate")
    colorado_rate = config.get("colorado.withholding.rate")
    ss_room = max(0, config.get("federal.social_security.wage_base") - ytd)
    threshold = config.get("federal.medicare.additional_threshold")
    over_threshold = max(0, ytd + amount - max(threshold, ytd))
    famli_room = max(0, config.get("colorado.famli.wage_base") - ytd)

    lines = [
        ("federal_withholding", f"Federal income tax, flat {federal_rate:.0%}", amount * federal_rate),
        ("social_security", "Social Security", min(amount, ss_room) * config.get("federal.social_security.employee_rate")),
        ("medicare", "Medicare", amount * config.get("federal.medicare.employee_rate")
         + over_threshold * config.get("federal.medicare.additional_rate")),
        ("colorado_withholding", f"Colorado income tax, {colorado_rate:.1%}", amount * colorado_rate),
        ("colorado_famli", "Colorado FAMLI", min(amount, famli_room) * config.get("colorado.famli.employee_rate")),
    ]
    lines = [{"id": i, "label": label, "amount": cents(value), "kind": "tax"} for i, label, value in lines]
    withheld = cents(sum(line["amount"] for line in lines))

    return {
        "tax_year": config.tax_year,
        "bonus_percent": bonus_percent,
        "amount": amount,
        "lines": lines,
        "withheld": withheld,
        "net": cents(amount - withheld),
        "total_pay_per_year": cents(annual_salary + amount),
        "federal_rate": federal_rate,
        "notes": list(NOTES),
        "sources": _sources(config),
    }


def bonuses(annual_salary, items, *, state="CO", config=None):
    """Several bonuses in one year: each with its withholding, and the totals.

    items: [{"name": str, "percent": % of salary or None, "amount": usd or None, "once": bool,
    "payments_per_year": count}], each with a percent or an amount for the whole year. "once"
    marks a payment that does not come back next year (a signing or relocation bonus).
    payments_per_year (1 when left out) is how many payments the year's amount arrives in: 4 for
    a bonus paid quarterly. They are taken in the order given, each after the ones before it, so
    the Social Security and FAMLI wage bases and the Additional Medicare threshold are counted
    once across them. per_payment and net_per_payment split a bonus's year evenly; when a wage
    base runs out partway through the year the real payments differ a little from one another.
    """
    config = resolve(config)
    require_non_negative(annual_salary=annual_salary)
    paid, each = annual_salary, []
    for item in items:
        one = bonus(annual_salary, bonus_percent=item.get("percent"), bonus_amount=item.get("amount"),
                    ytd_fica_wages=paid, state=state, config=config)
        paid += one["amount"]
        once = bool(item.get("once"))
        payments = 1 if once else item.get("payments_per_year") or 1
        if payments < 1 or int(payments) != payments:
            raise ValueError(f"payments_per_year must be a whole number of 1 or more, got {payments!r}")
        each.append({"name": item["name"], "once": once, "percent": item.get("percent"),
                     "amount": one["amount"], "lines": one["lines"], "withheld": one["withheld"], "net": one["net"],
                     "payments_per_year": int(payments), "per_payment": cents(one["amount"] / payments),
                     "net_per_payment": cents(one["net"] / payments)})
    lines = {}
    for one in each:
        for line in one["lines"]:
            lines.setdefault(line["id"], {**line, "amount": 0})["amount"] += line["amount"]
    lines = [{**line, "amount": cents(line["amount"])} for line in lines.values()]
    amount = cents(sum(one["amount"] for one in each))
    withheld = cents(sum(line["amount"] for line in lines))
    one_time = cents(sum(one["amount"] for one in each if one["once"]))
    return {
        "tax_year": config.tax_year,
        "items": each,
        "amount": amount,
        "yearly": cents(amount - one_time),
        "one_time": one_time,
        "lines": lines,
        "withheld": withheld,
        "net": cents(amount - withheld),
        "total_pay_per_year": cents(annual_salary + amount),
        "notes": list(NOTES),
        "sources": _sources(config),
    }
