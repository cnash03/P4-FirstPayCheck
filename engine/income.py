"""Everything paid in a year, for the limits that depend on income (the Roth IRA phase-out)."""
from .money import cents, require_non_negative


def yearly_pay(annual_salary, *, bonus=0, stock_vesting=0):
    """Salary plus an expected bonus plus stock that vests in the year, all usd_per_year."""
    require_non_negative(annual_salary=annual_salary, bonus=bonus, stock_vesting=stock_vesting)
    return cents(annual_salary + bonus + stock_vesting)
