"""When money arrives: paydays, bonus payments and vesting dates from a start date. Hand-worked."""
from datetime import date

import pytest

from engine.timeline import add_months, paydays, timeline

START = "2026-01-05"      # a Monday


def test_biweekly_paydays_for_a_year(config):
    """One period after the start, then every two weeks: Jan 19 2026 to Jan 4 2027 is 26 checks."""
    r = timeline(START, "biweekly", 2000, config=config)
    checks = [e["date"] for e in r["events"] if e["kind"] == "paycheck"]
    assert (r["first_paycheck"], checks[:3], checks[-1], len(checks)) == (
        "2026-01-19", ["2026-01-19", "2026-02-02", "2026-02-16"], "2027-01-04", 26)
    assert (r["start_date"], r["end_date"], r["months"]) == ("2026-01-05", "2027-01-05", 12)
    assert r["totals"] == {"paychecks": 52000.00, "bonuses": 0, "stock": 0, "cash": 52000.00, "total": 52000.00}
    # January has one check, March three (the 2nd, 16th and 30th).
    months = {m["month"]: m for m in r["by_month"]}
    assert (months["2026-01"]["checks"], months["2026-01"]["paychecks"]) == (1, 2000.00)
    assert (months["2026-03"]["checks"], months["2026-03"]["paychecks"]) == (3, 6000.00)
    assert r["by_month"][-1]["so_far"] == {"paychecks": 52000.00, "bonuses": 0, "stock": 0, "total": 52000.00}
    assert r["by_month"][2]["so_far"]["total"] == 12000.00 and len(r["by_month"]) == 13      # 1 + 2 + 3 checks by March


@pytest.mark.parametrize("frequency,first_five", [
    ("weekly", ["2026-01-12", "2026-01-19", "2026-01-26", "2026-02-02", "2026-02-09"]),
    ("semimonthly", ["2026-01-15", "2026-01-31", "2026-02-14", "2026-02-28", "2026-03-15"]),
    ("monthly", ["2026-01-31", "2026-02-28", "2026-03-31", "2026-04-30", "2026-05-31"]),
])
def test_other_pay_frequencies(config, frequency, first_five):
    days = paydays(date(2026, 1, 5), frequency, date(2027, 1, 5), config)
    assert [day.isoformat() for day in days[:5]] == first_five
    assert len(days) == {"weekly": 52, "semimonthly": 24, "monthly": 12}[frequency]


def test_bonuses_by_how_often_they_are_paid(config):
    """Quarterly: Apr 5, Jul 5, Oct 5, Jan 5. Yearly: Jan 5 2027. One time: with the first paycheck."""
    bonuses = [
        {"name": "Performance", "once": False, "payments_per_year": 4, "per_payment": 2250.00, "net_per_payment": 1473.98},
        {"name": "Clearance", "once": False, "payments_per_year": 1, "per_payment": 13500.00, "net_per_payment": 8843.85},
        {"name": "Relocation", "once": True, "payments_per_year": 1, "per_payment": 6000.00, "net_per_payment": 3930.60},
    ]
    r = timeline(START, "biweekly", 2000, bonuses=bonuses, config=config)
    paid = [(e["date"], e["name"], e["amount"], e["net"]) for e in r["events"] if e["kind"] == "bonus"]
    assert paid == [
        ("2026-01-19", "Relocation", 6000.00, 3930.60),
        ("2026-04-05", "Performance", 2250.00, 1473.98),
        ("2026-07-05", "Performance", 2250.00, 1473.98),
        ("2026-10-05", "Performance", 2250.00, 1473.98),
        ("2027-01-05", "Performance", 2250.00, 1473.98),      # same day: in the order they were given
        ("2027-01-05", "Clearance", 13500.00, 8843.85),
    ]
    assert r["totals"]["bonuses"] == 18670.37                      # 3,930.60 + 4 x 1,473.98 + 8,843.85
    assert r["totals"]["cash"] == 70670.37
    january = r["by_month"][0]
    assert (january["paychecks"], january["bonuses"], january["total"]) == (2000.00, 3930.60, 5930.60)


def test_stock_vests_months_after_the_start(config):
    stock = {"vest_months": [6, 18, 30, 42], "per_vest": 20000.00, "net_per_vest": 13000.00}
    first_year = timeline(START, "biweekly", 2000, stock=stock, config=config)
    assert [(e["date"], e["amount"], e["net"]) for e in first_year["events"] if e["kind"] == "stock"] == [("2026-07-05", 20000.00, 13000.00)]
    assert first_year["totals"] == {"paychecks": 52000.00, "bonuses": 0, "stock": 13000.00, "cash": 52000.00, "total": 65000.00}
    four_years = timeline(START, "biweekly", 2000, stock=stock, months=48, config=config)
    assert [e["date"] for e in four_years["events"] if e["kind"] == "stock"] == ["2026-07-05", "2027-07-05", "2028-07-05", "2029-07-05"]
    assert four_years["totals"]["stock"] == 52000.00


def test_month_ends_and_bad_input(config):
    assert add_months(date(2026, 1, 31), 1) == date(2026, 2, 28)       # February is shorter
    assert add_months(date(2026, 11, 15), 3) == date(2027, 2, 15)      # across a year end
    assert add_months(date(2026, 1, 1), 1.5) == date(2026, 2, 15)      # half of February's 28 days
    for bad in ({"start_date": "next spring"}, {"pay_frequency": "fortnightly"}, {"net_pay": -1}, {"months": 0}):
        with pytest.raises(ValueError):
            timeline(**{"start_date": START, "pay_frequency": "biweekly", "net_pay": 2000, "config": config, **bad})
