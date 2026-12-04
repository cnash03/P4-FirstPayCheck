"""Restricted stock units (RSUs): stock the company grants you, which becomes yours on a schedule.

Nothing is bought and nothing is exercised. On each vesting date some of the shares turn into
income at that day's price, and that income is taxed and withheld like a cash bonus of the same
value (engine/bonus.py). The figures here hold the price at its value on the grant date; the
real amounts move with the stock.
"""
from .bonus import bonus
from .config import resolve
from .money import cents, require_non_negative


def rsu(annual_salary, grant_value, vesting_years, vests_per_year, *, first_vest_months=None,
        ytd_fica_wages=None, config=None):
    """What a grant is worth each vesting date and each year, before and after withholding.

    grant_value: usd, the value the offer states. vesting_years: years until all of it has
    vested (3.5 is fine). vests_per_year: vesting dates a year (4 for quarterly).
    first_vest_months: months until the first vesting date; defaults to one interval. The
    dates then follow at the regular interval until vesting_years, and the grant is split
    evenly across them: 3.5 years, yearly, first after 6 months is four dates, at 6, 18, 30
    and 42 months. ytd_fica_wages: other pay in the year (salary and bonuses), for the wage
    bases in the withholding; defaults to the salary.
    """
    config = resolve(config)
    require_non_negative(annual_salary=annual_salary, grant_value=grant_value)
    if vesting_years is None or vesting_years <= 0:
        raise ValueError(f"vesting_years must be more than 0, got {vesting_years!r}")
    if vests_per_year is None or vests_per_year <= 0:
        raise ValueError(f"vests_per_year must be more than 0, got {vests_per_year!r}")
    between = 12 / vests_per_year                                   # months from one vesting date to the next
    first = between if first_vest_months is None else first_vest_months
    span = vesting_years * 12
    if first <= 0 or first > span:
        raise ValueError(f"first_vest_months must be over 0 and within the {span:g} months of vesting, got {first!r}")
    vests = int((span - first) // between) + 1
    months = [first + n * between for n in range(vests)]
    exact = grant_value / vests

    per_year = cents(exact * min(vests, vests_per_year))
    withholding = bonus(annual_salary, bonus_amount=per_year, ytd_fica_wages=ytd_fica_wages, config=config)
    share = config.get("planning.max_employer_stock_percent")
    return {
        "tax_year": config.tax_year,
        "grant_value": cents(grant_value),
        "vesting_years": vesting_years,
        "vests_per_year": vests_per_year,
        "vests": vests,
        "first_vest_months": first,
        "vest_months": months,
        "per_vest": cents(exact),
        "per_year": per_year,
        "first_year": cents(exact * sum(month <= 12 for month in months)),
        "lines": withholding["lines"],
        "withheld_per_year": withholding["withheld"],
        "net_per_year": withholding["net"],
        "net_per_vest": cents(withholding["net"] / min(vests, vests_per_year)),
        "total_pay_per_year": cents(annual_salary + per_year),
        "cautions": [
            {"id": "price_moves",
             "message": "These figures hold the share price at its grant value. What you get is the price on each vesting date."},
            {"id": "leave_and_lose", "message": "Shares that have not vested are lost if you leave."},
            {"id": "withholding_may_fall_short",
             "message": "Vesting stock is withheld at the flat bonus rate, which can be less than the tax you owe on it."},
            {"id": "employer_concentration", "message": "Your paycheck and these shares both depend on one company."},
        ],
        "rule_of_thumb": (
            "Treat each vesting date like a cash bonus: keep the shares only if you would buy them with that cash. "
            f"Keep employer stock to about {share:g}% or less of your investments."
        ),
        "notes": [
            "Split evenly across the vesting dates. A grant that vests in uneven parts is not modeled.",
            "Withholding, not the final tax: vesting stock is ordinary income on your return, and the "
            "difference is refunded or owed then.",
            "Withheld like a cash bonus of the same value (engine/bonus.py), Colorado's regular rate included.",
        ],
        "sources": withholding["sources"] + [config.source("planning.max_employer_stock_percent")],
    }
