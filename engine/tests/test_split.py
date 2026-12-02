"""Paycheck split: the app's split view. Expected numbers hand-worked from Examples 1, 3 and 5."""
import pytest

from engine.contribution_order import contribution_order
from engine.paycheck import paycheck
from engine.split import loan_payment_per_month, paycheck_split

MATCH = [{"match_percent": 50, "up_to_percent_of_pay": 6}]


def default_inputs(config, profiles, emergency_fund_months=None):
    p = profiles["default"]
    months = p["emergency_fund_months"] if emergency_fund_months is None else emergency_fund_months
    pay = paycheck(90000, "biweekly", "single", retirement_401k_percent=6,
                   pretax_deductions={"medical": 62.00}, city="Denver", config=config)
    order = contribution_order(90000, "biweekly", MATCH, 600, emergency_fund_months=months, config=config)
    return p, pay, order


def by_id(result):
    return {b["id"]: b["per_check"] for b in result["buckets"]}


def test_loan_payment_matches_example_5():
    # 25,000 at 4.5% over 10 years: 25,000 x 0.00375 / (1 - 1.00375^-120) = 259.10 a month
    assert loan_payment_per_month(25000, 4.5, 10) == 259.10
    assert loan_payment_per_month(12000, 0, 10) == 100.00      # no interest: 12,000 / 120
    assert loan_payment_per_month(0, 4.5, 10) == 0.00


@pytest.mark.parametrize("term", [0, -1, None])
def test_loan_needs_a_term(term):
    with pytest.raises(ValueError):
        loan_payment_per_month(25000, 4.5, term)


def test_default_profile_split_adds_up_to_net_pay(config, profiles):
    """Net 2,417.36 (ex1). Loan 259.10 x 12 / 26 = 119.58 (ex5). Roth IRA 288.46 (ex3)."""
    p, pay, order = default_inputs(config, profiles)
    r = paycheck_split(pay["net_pay"], "biweekly", contribution_steps=order["steps"],
                       student_loans=p["student_loans"], payroll_lines=pay["lines"], config=config)
    assert r["net_pay"] == 2417.36
    assert by_id(r) == {"debt": 119.58, "savings": 0.00, "investing": 288.46,
                        "bills": 2009.32}                       # 2,417.36 - 119.58 - 288.46
    assert r["total"] == r["net_pay"]
    assert r["loans"][0]["payment_per_month"] == 259.10
    # The 401(k) left before net pay, so it is listed apart and is not in any bucket.
    assert r["saved_before_net_pay"] == [
        {"id": "401k_traditional", "label": "401(k) 6% pre-tax", "per_check": 207.69}]
    assert r["warnings"] == []


def test_no_emergency_fund_moves_the_money_to_savings(config, profiles):
    # Under 3 months saved: after the 207.69 match step, the rest of the 600 goal (392.31)
    # is the emergency fund, and there is no Roth IRA step.
    p, pay, order = default_inputs(config, profiles, emergency_fund_months=0)
    r = paycheck_split(pay["net_pay"], "biweekly", contribution_steps=order["steps"],
                       student_loans=p["student_loans"], config=config)
    assert by_id(r) == {"debt": 119.58, "savings": 392.31, "investing": 0.00,
                        "bills": 1905.47}                       # 2,417.36 - 119.58 - 392.31
    assert r["total"] == 2417.36


def test_no_loans_and_no_steps_is_all_bills(config):
    r = paycheck_split(2417.36, "biweekly", config=config)
    assert by_id(r) == {"debt": 0.00, "savings": 0.00, "investing": 0.00, "bills": 2417.36}
    assert r["loans"] == [] and r["saved_before_net_pay"] == []


def test_percentages_follow_the_buckets(config, profiles):
    p, pay, order = default_inputs(config, profiles)
    r = paycheck_split(pay["net_pay"], "biweekly", contribution_steps=order["steps"],
                       student_loans=p["student_loans"], config=config)
    pct = {b["id"]: b["percent_of_net_pay"] for b in r["buckets"]}
    assert pct == {"debt": 4.9, "savings": 0.0, "investing": 11.9, "bills": 83.1}


def test_more_than_net_pay_is_capped_and_warned(config):
    # Loan 2,590.96 a month -> 1,195.83 a check; net 1,000 covers part of it and nothing else.
    steps = [{"id": "roth_ira", "label": "Roth IRA (opened outside work)", "per_check": 288.46}]
    r = paycheck_split(1000, "biweekly", contribution_steps=steps,
                       student_loans=[{"balance": 250000, "rate_percent": 4.5, "term_years": 10}], config=config)
    assert by_id(r) == {"debt": 1000.00, "savings": 0.00, "investing": 0.00, "bills": 0.00}
    assert r["total"] == 1000.00
    assert len(r["warnings"]) == 2


def test_semimonthly_uses_24_checks(config):
    r = paycheck_split(3000, "semimonthly",
                       student_loans=[{"balance": 25000, "rate_percent": 4.5, "term_years": 10}], config=config)
    assert by_id(r)["debt"] == 129.55                           # 259.10 x 12 / 24
