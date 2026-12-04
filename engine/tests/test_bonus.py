"""Bonus calculator: the amount and the withholding on it. Expected numbers hand-worked."""
import pytest

from engine.bonus import bonus


def amounts(result):
    return {line["id"]: line["amount"] for line in result["lines"]}


def test_ten_percent_bonus_on_90k(config):
    """10% of 90,000 = 9,000, paid apart from a regular check."""
    r = bonus(90000, bonus_percent=10, config=config)
    assert r["amount"] == 9000.00
    assert amounts(r) == {
        "federal_withholding": 1980.00,     # 9,000 x 22% (Pub 15 section 7)
        "social_security": 558.00,          # 9,000 x 6.2%
        "medicare": 130.50,                 # 9,000 x 1.45%
        "colorado_withholding": 396.00,     # 9,000 x 4.4% (DR 1098 line 2c)
        "colorado_famli": 39.60,            # 9,000 x 0.44%
    }
    assert r["withheld"] == 3104.10
    assert r["net"] == 5895.90              # 9,000 - 3,104.10
    assert r["total_pay_per_year"] == 99000.00
    assert r["federal_rate"] == 0.22 and r["bonus_percent"] == 10


def test_irs_worked_example(config):
    """Pub 15 section 7: 22% of a $1,000 bonus is $220."""
    assert amounts(bonus(60000, bonus_amount=1000, config=config))["federal_withholding"] == 220.00


def test_a_dollar_amount_gives_the_same_as_the_percent(config):
    by_amount = bonus(90000, bonus_amount=9000, config=config)
    by_percent = bonus(90000, bonus_percent=10, config=config)
    assert by_amount["lines"] == by_percent["lines"] and by_amount["bonus_percent"] is None


def test_no_bonus_is_all_zeros(config):
    r = bonus(90000, bonus_percent=0, config=config)
    assert (r["amount"], r["withheld"], r["net"], r["total_pay_per_year"]) == (0, 0, 0, 90000)


def test_social_security_stops_at_the_wage_base(config):
    # Salary 180,000, wage base 184,500: only 4,500 of an 18,000 bonus is taxed, 4,500 x 6.2% = 279.00.
    r = amounts(bonus(180000, bonus_percent=10, config=config))
    assert r["social_security"] == 279.00
    assert r["colorado_famli"] == 19.80     # the FAMLI base is the same: 4,500 x 0.44%
    assert r["medicare"] == 261.00          # 18,000 x 1.45%: 198,000 stays under the 200,000 threshold
    # Paid in January instead, before any wages: the whole bonus is under the base.
    assert amounts(bonus(180000, bonus_percent=10, ytd_fica_wages=0, config=config))["social_security"] == 1116.00


def test_additional_medicare_over_the_threshold(config):
    # 190,000 + 19,000 = 209,000: 9,000 is over 200,000. 19,000 x 1.45% + 9,000 x 0.9% = 275.50 + 81.00.
    assert amounts(bonus(190000, bonus_percent=10, config=config))["medicare"] == 356.50


def test_rates_come_from_the_config(config):
    changed = config.with_value("federal.withholding.supplemental_rate", 0.25)
    assert amounts(bonus(90000, bonus_percent=10, config=changed))["federal_withholding"] == 2250.00


@pytest.mark.parametrize("kwargs", [
    {}, {"bonus_percent": 10, "bonus_amount": 9000}, {"bonus_percent": -1}, {"bonus_amount": -5},
    {"bonus_amount": 1000001},                   # the 37% rate above $1 million is not modeled
    {"bonus_percent": 10, "state": "UT"},
])
def test_bad_inputs_are_refused(config, kwargs):
    with pytest.raises(ValueError):
        bonus(90000, config=config, **kwargs)


# ---- several bonuses in one year ----

def test_two_bonuses_a_yearly_one_and_a_one_time_one(config):
    """10% of 90,000 (9,000) every year and 6,000 once. Each is withheld on its own; the totals add up."""
    from engine.bonus import bonuses
    r = bonuses(90000, [{"name": "Performance", "percent": 10}, {"name": "Relocation", "amount": 6000, "once": True}],
                config=config)
    first, second = r["items"]
    assert (first["name"], first["once"], first["amount"], first["withheld"], first["net"]) == (
        "Performance", False, 9000.00, 3104.10, 5895.90)
    # 6,000: federal 1,320.00 + Social Security 372.00 + Medicare 87.00 + Colorado 264.00 + FAMLI 26.40
    assert (second["name"], second["once"], second["amount"], second["withheld"], second["net"]) == (
        "Relocation", True, 6000.00, 2069.40, 3930.60)
    assert (r["amount"], r["yearly"], r["one_time"], r["withheld"], r["net"]) == (15000.00, 9000.00, 6000.00, 5173.50, 9826.50)
    assert amounts(r) == {"federal_withholding": 3300.00, "social_security": 930.00, "medicare": 217.50,
                          "colorado_withholding": 660.00, "colorado_famli": 66.00}
    assert r["total_pay_per_year"] == 105000.00


def test_the_wage_base_is_used_up_once_across_bonuses(config):
    """180,000 of pay, base 184,500. The first 3,000 bonus is all under it; of the second, 1,500 is."""
    from engine.bonus import bonuses
    r = bonuses(180000, [{"name": "A", "amount": 3000}, {"name": "B", "amount": 3000}], config=config)
    social_security = [next(line["amount"] for line in one["lines"] if line["id"] == "social_security") for one in r["items"]]
    assert social_security == [186.00, 93.00]            # 3,000 x 6.2%, then 1,500 x 6.2%
    assert amounts(r)["social_security"] == 279.00


def test_no_bonuses_and_bad_ones(config):
    from engine.bonus import bonuses
    r = bonuses(90000, [], config=config)
    assert (r["amount"], r["withheld"], r["net"], r["lines"], r["total_pay_per_year"]) == (0, 0, 0, [], 90000.00)
    with pytest.raises(ValueError):
        bonuses(90000, [{"name": "Both", "percent": 10, "amount": 500}], config=config)
    with pytest.raises(ValueError):
        bonuses(90000, [{"name": "Neither"}], config=config)


def test_a_bonus_paid_in_several_payments(config):
    """9,000 a year paid quarterly: 2,250 a payment before withholding, 5,895.90 / 4 = 1,473.98 after."""
    from engine.bonus import bonuses
    quarterly, once = bonuses(90000, [{"name": "Performance", "percent": 10, "payments_per_year": 4},
                                      {"name": "Relocation", "amount": 6000, "once": True, "payments_per_year": 4}],
                              config=config)["items"]
    assert (quarterly["payments_per_year"], quarterly["per_payment"], quarterly["net_per_payment"]) == (4, 2250.00, 1473.98)
    assert (once["payments_per_year"], once["per_payment"], once["net_per_payment"]) == (1, 6000.00, 3930.60)   # one time is one payment
    plain = bonuses(90000, [{"name": "Yearly", "percent": 10}], config=config)["items"][0]
    assert (plain["payments_per_year"], plain["per_payment"], plain["net_per_payment"]) == (1, 9000.00, 5895.90)
    with pytest.raises(ValueError):
        bonuses(90000, [{"name": "Odd", "percent": 10, "payments_per_year": 2.5}], config=config)
