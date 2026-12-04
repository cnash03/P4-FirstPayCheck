"""RSU calculator: a grant spread over its vesting years, withheld like a bonus. Hand-worked."""
import pytest

from engine.rsu import rsu


def test_a_grant_of_60k_over_four_years_quarterly(config):
    """60,000 / 4 = 15,000 a year, 3,750 a quarter. Withheld like a 15,000 bonus on a 90,000 salary."""
    r = rsu(90000, 60000, 4, 4, config=config)
    assert (r["per_year"], r["per_vest"]) == (15000.00, 3750.00)
    assert {line["id"]: line["amount"] for line in r["lines"]} == {
        "federal_withholding": 3300.00,     # 15,000 x 22%
        "social_security": 930.00,          # 15,000 x 6.2%
        "medicare": 217.50,                 # 15,000 x 1.45%
        "colorado_withholding": 660.00,     # 15,000 x 4.4%
        "colorado_famli": 66.00,            # 15,000 x 0.44%
    }
    assert (r["withheld_per_year"], r["net_per_year"]) == (5173.50, 9826.50)
    assert r["total_pay_per_year"] == 105000.00
    assert "10%" in r["rule_of_thumb"]
    assert {c["id"] for c in r["cautions"]} == {
        "price_moves", "leave_and_lose", "withholding_may_fall_short", "employer_concentration"}


def test_yearly_vesting_and_uneven_division(config):
    r = rsu(90000, 100000, 3, 1, config=config)
    assert (r["per_year"], r["per_vest"]) == (33333.33, 33333.33)


def test_no_grant_is_all_zeros(config):
    r = rsu(90000, 0, 4, 4, config=config)
    assert (r["per_year"], r["per_vest"], r["withheld_per_year"], r["net_per_year"]) == (0, 0, 0, 0)


@pytest.mark.parametrize("args", [(90000, -1, 4, 4), (90000, 60000, 0, 4), (90000, 60000, 4, 0), (90000, 60000, None, 4)])
def test_bad_inputs_are_refused(config, args):
    with pytest.raises(ValueError):
        rsu(*args, config=config)


def test_yearly_pay_adds_bonus_and_vesting_stock():
    from engine.income import yearly_pay
    assert yearly_pay(90000) == 90000.00
    assert yearly_pay(90000, bonus=9000, stock_vesting=15000) == 114000.00
    with pytest.raises(ValueError):
        yearly_pay(90000, bonus=-1)


def test_a_first_vesting_date_after_six_months(config):
    """80,000 over 3.5 years, yearly, the first date after 6 months: four dates, 20,000 each."""
    r = rsu(90000, 80000, 3.5, 1, first_vest_months=6, config=config)
    assert (r["vests"], r["vest_months"], r["per_vest"], r["per_year"], r["first_year"]) == (
        4, [6, 18, 30, 42], 20000.00, 20000.00, 20000.00)
    # Without a first date the dates are 12, 24 and 36 months: three parts.
    plain = rsu(90000, 80000, 3.5, 1, config=config)
    assert (plain["vests"], plain["vest_months"], plain["per_vest"], plain["first_year"]) == (3, [12, 24, 36], 26666.67, 26666.67)


def test_the_usual_grant_is_unchanged_and_a_year_of_waiting_shows(config):
    usual = rsu(90000, 60000, 4, 4, config=config)
    assert (usual["vests"], usual["per_vest"], usual["per_year"], usual["first_year"]) == (16, 3750.00, 15000.00, 15000.00)
    # A first date after 12 months, then quarterly to 4 years: 13 dates, one of them in the first year.
    waits = rsu(90000, 65000, 4, 4, first_vest_months=12, config=config)
    assert (waits["vests"], waits["per_vest"], waits["per_year"], waits["first_year"]) == (13, 5000.00, 20000.00, 5000.00)


def test_other_pay_in_the_year_uses_up_the_wage_base(config):
    """Base 184,500. With 180,000 already paid, 4,500 of a 15,000 year of vesting is under it: 279.00."""
    social_security = lambda r: next(line["amount"] for line in r["lines"] if line["id"] == "social_security")
    assert social_security(rsu(90000, 60000, 4, 4, ytd_fica_wages=180000, config=config)) == 279.00
    assert social_security(rsu(90000, 60000, 4, 4, config=config)) == 930.00


@pytest.mark.parametrize("first", [0, -6, 43])
def test_a_first_date_outside_the_vesting_period_is_refused(config, first):
    with pytest.raises(ValueError):
        rsu(90000, 80000, 3.5, 1, first_vest_months=first, config=config)
