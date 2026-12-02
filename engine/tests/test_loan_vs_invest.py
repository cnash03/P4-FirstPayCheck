"""loan_vs_invest: Appendix A Example 5 (eval/cases/ex5-loans-vs-invest.json), hand-worked.

$25,000 federal loans at 4.5% over 10 years: 25,000 x 0.00375 / (1 - 1.00375^-120) = 259.10 a
month; x 12 / 26 = 119.58 a check. The match is 50% on the first 6%: a 50% instant return.
"""
from engine.loan_vs_invest import loan_vs_invest

HALF_OF_SIX = [{"match_percent": 50, "up_to_percent_of_pay": 6}]
LOAN = {"balance": 25000, "rate_percent": 4.5, "term_years": 10, "type": "federal"}


def test_example_5_minimums_match_return_and_order(config):
    r = loan_vs_invest([LOAN], "biweekly", HALF_OF_SIX, emergency_fund_months=3, config=config)
    assert r["loans"][0]["min_payment_per_month"] == 259.10
    assert r["loans"][0]["min_payment_per_check"] == 119.58
    assert r["min_payment_per_month_total"] == 259.10
    assert r["min_payment_per_check_total"] == 119.58
    assert r["match_return_percent"] == 50
    assert r["assumed_return_percent"] == 7
    assert "not guaranteed" in r["assumed_return_note"]
    assert r["loans"][0]["vs_assumed_return"] == "invest_expected_higher"
    assert r["emergency_fund_ok"] is True
    assert r["order"] == ["loan_minimums", "401k_to_match", "roth_ira", "extra_loan_or_401k"]
    assert "2,500" in r["deduction_note"]


def test_no_emergency_fund_comes_right_after_the_match(config):
    """Same order as contribution_order: minimums and the full match first, then the fund."""
    r = loan_vs_invest([LOAN], "biweekly", HALF_OF_SIX, emergency_fund_months=0, config=config)
    assert r["emergency_fund_ok"] is False
    assert r["order"] == ["loan_minimums", "401k_to_match", "emergency_fund", "roth_ira", "extra_loan_or_401k"]


def test_unknown_emergency_fund_is_not_assumed(config):
    r = loan_vs_invest([LOAN], "biweekly", HALF_OF_SIX, config=config)
    assert r["emergency_fund_ok"] is None
    assert "emergency_fund" not in r["order"]


def test_high_rate_loan_goes_before_roth(config):
    loan = {**LOAN, "rate_percent": 8.0}
    r = loan_vs_invest([loan], "biweekly", HALF_OF_SIX, emergency_fund_months=3, config=config)
    assert r["loans"][0]["vs_assumed_return"] == "loan_rate_higher"
    assert r["order"] == ["loan_minimums", "401k_to_match", "extra_loan_payments", "roth_ira"]


def test_two_loans_add_up(config):
    second = {"balance": 10000, "rate_percent": 0, "term_years": 10, "type": "private"}
    r = loan_vs_invest([LOAN, second], "biweekly", HALF_OF_SIX, emergency_fund_months=3, config=config)
    assert r["loans"][1]["min_payment_per_month"] == 83.33           # 10,000 / 120
    assert r["min_payment_per_month_total"] == 342.43                 # 259.10 + 83.33
    assert r["min_payment_per_check_total"] == 158.04                 # 342.43 x 12 / 26


def test_no_loans(config):
    r = loan_vs_invest([], "biweekly", HALF_OF_SIX, emergency_fund_months=3, config=config)
    assert r["loans"] == []
    assert (r["min_payment_per_month_total"], r["min_payment_per_check_total"]) == (0.00, 0.00)
    assert r["deduction_note"] is None
    assert r["order"] == ["401k_to_match", "roth_ira", "extra_401k"]


def test_no_match(config):
    r = loan_vs_invest([LOAN], "biweekly", [], emergency_fund_months=3, config=config)
    assert r["match_return_percent"] is None
    assert "401k_to_match" not in r["order"]


def test_assumed_return_comes_from_config(config):
    lower = config.with_value("planning.assumed_stock_return_percent", 4)
    r = loan_vs_invest([LOAN], "biweekly", HALF_OF_SIX, emergency_fund_months=3, config=lower)
    assert r["assumed_return_percent"] == 4
    assert r["loans"][0]["vs_assumed_return"] == "loan_rate_higher"


def test_deduction_cap_comes_from_config(config):
    r = loan_vs_invest([LOAN], "biweekly", HALF_OF_SIX, emergency_fund_months=3,
                       config=config.with_value("federal.student_loan_interest_deduction_max", 3000))
    assert "3,000" in r["deduction_note"]


def test_monthly_pay_frequency(config):
    r = loan_vs_invest([LOAN], "monthly", HALF_OF_SIX, emergency_fund_months=3, config=config)
    assert r["loans"][0]["min_payment_per_check"] == 259.10
