"""When money arrives: paydays, bonus payments and vesting dates, worked out from a start date.

The dates are estimates, since the employer's own calendar decides the real ones:
  paychecks     weekly and biweekly pay comes a fixed number of weeks apart, the first check one
                period after the start date; monthly pay on the last day of the month and
                twice-monthly pay at mid-month and month end, starting with the first such day
                after the start date
  bonuses       one paid N times a year comes every 12/N months after the start date; a one-time
                bonus comes with the first paycheck
  stock         each part vests the stated number of months after the start date

The amounts are the other calculators' results, passed in and not changed here.
"""
import calendar
from datetime import date, timedelta

from .config import resolve
from .money import cents, require_non_negative


def add_months(day, months):
    """The same day of the month `months` later (the last day when that month is shorter)."""
    whole = int(months)
    index = day.year * 12 + day.month - 1 + whole
    year, month = index // 12, index % 12 + 1
    last = calendar.monthrange(year, month)[1]
    return date(year, month, min(day.day, last)) + timedelta(days=round((months - whole) * last))


def paydays(start, pay_frequency, end, config=None):
    """Every payday after `start`, up to and including `end`."""
    periods = resolve(config).get("pay_periods")
    if pay_frequency not in periods:
        raise ValueError(f"pay_frequency must be one of {sorted(periods)}, got {pay_frequency!r}")
    per_year, out = periods[pay_frequency], []
    if per_year % 12:                                # weekly, biweekly: a fixed number of weeks apart
        step = timedelta(weeks=periods["weekly"] // per_year)
        day = start + step
        while day <= end:
            out.append(day)
            day += step
    else:                                            # monthly, twice a month: set days of the month
        per_month, month = per_year // 12, date(start.year, start.month, 1)
        while month <= end:
            last = calendar.monthrange(month.year, month.month)[1]
            out += [day for day in (date(month.year, month.month, last * n // per_month) for n in range(1, per_month + 1))
                    if start < day <= end]
            month = add_months(month, 1)
    return out


def timeline(start_date, pay_frequency, net_pay, *, bonuses=None, stock=None, months=12, config=None):
    """Every payment in the first `months` months, and what each calendar month brings.

    start_date: "YYYY-MM-DD", the first day of work. net_pay: usd per paycheck, after everything.
    bonuses: the items engine.bonuses() returns ({"name", "once", "payments_per_year",
    "per_payment", "net_per_payment"}). stock: engine.rsu()'s result ({"vest_months",
    "per_vest", "net_per_vest"}); its amounts are share value at the grant price, not cash.
    """
    config = resolve(config)
    require_non_negative(net_pay=net_pay)
    if months is None or months <= 0:
        raise ValueError(f"months must be more than 0, got {months!r}")
    start = date.fromisoformat(start_date)
    end = add_months(start, months)

    checks = paydays(start, pay_frequency, end, config)
    events = [{"date": day, "kind": "paycheck", "name": "Paycheck", "amount": None, "net": cents(net_pay)} for day in checks]
    for item in bonuses or []:
        if item["once"]:
            when = checks[:1]                                        # with the first paycheck
        else:
            every = 12 / item["payments_per_year"]
            when = [add_months(start, every * n) for n in range(1, int(months // every) + 1)]
        events += [{"date": day, "kind": "bonus", "name": item["name"], "amount": item["per_payment"],
                    "net": item["net_per_payment"]} for day in when]
    if stock:
        events += [{"date": add_months(start, month), "kind": "stock", "name": "Stock vests", "amount": stock["per_vest"],
                    "net": stock["net_per_vest"]} for month in stock["vest_months"] if month <= months]
    events.sort(key=lambda event: (event["date"], event["kind"] != "paycheck"))

    # by_month: what each calendar month brings, and the running totals up to and including it,
    # so a screen can show the first year or the first four without adding anything up itself.
    names = {"paycheck": "paychecks", "bonus": "bonuses", "stock": "stock"}
    by_month, so_far, month = [], dict.fromkeys([*names.values(), "total"], 0), date(start.year, start.month, 1)
    while month <= end:
        mine = [e for e in events if (e["date"].year, e["date"].month) == (month.year, month.month)]
        got = {name: cents(sum(e["net"] for e in mine if e["kind"] == kind)) for kind, name in names.items()}
        got["total"] = cents(sum(got.values()))
        so_far = {name: cents(so_far[name] + got[name]) for name in so_far}
        by_month.append({"month": month.strftime("%Y-%m"), **got, "so_far": so_far,
                         "checks": sum(e["kind"] == "paycheck" for e in mine)})
        month = add_months(month, 1)

    total = lambda kind: cents(sum(e["net"] for e in events if e["kind"] == kind))
    return {
        "start_date": start.isoformat(),
        "end_date": end.isoformat(),
        "months": months,
        "first_paycheck": checks[0].isoformat() if checks else None,
        "events": [{**event, "date": event["date"].isoformat()} for event in events],
        "by_month": by_month,
        "totals": {"paychecks": total("paycheck"), "bonuses": total("bonus"), "stock": total("stock"),
                   "cash": cents(total("paycheck") + total("bonus")),
                   "total": cents(total("paycheck") + total("bonus") + total("stock"))},
        "notes": [
            "Dates are estimates from your start date. Your employer's pay calendar and bonus dates decide the real ones.",
            "Every amount is after withholding. A first paycheck often covers less than a full period.",
            "Stock is share value at the grant price, not cash; it arrives as shares.",
        ],
    }
