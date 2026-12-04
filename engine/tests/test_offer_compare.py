"""offer_compare: two job offers as the person describes them, side by side.

Totals before tax are hand-worked. Take-home comes from the paycheck and bonus calculators
themselves, so it is checked against them; outside Colorado there are no tax tables, so no
take-home is given at all.
"""
import pytest

from engine.bonus import bonus
from engine.offer_compare import offer_compare
from engine.paycheck import paycheck

SF = {"name": "Notion", "annual_salary": 150000, "state": "CA", "city": "San Francisco",
      "rsu_per_year": 75000, "sign_on_bonus": 25000}
ARVADA = {"name": "Arvada job", "annual_salary": 100000, "state": "CO", "city": "Arvada",
          "employer_401k_per_year": 50000}


def by_name(result):
    return {o["name"]: o for o in result["offers"]}


def test_totals_before_tax(config):
    r = by_name(offer_compare([SF, ARVADA], "single", config=config))
    assert r["Notion"]["first_year_total"] == 250000.00           # 150,000 + 75,000 + 25,000
    assert r["Notion"]["later_year_total"] == 225000.00           # no sign-on after year one
    assert r["Arvada job"]["first_year_total"] == 150000.00       # 100,000 + 50,000 into the 401(k)
    assert r["Arvada job"]["later_year_total"] == 150000.00
    assert r["Arvada job"]["cash_pay_per_year"] == 100000.00
    assert r["Notion"]["employer_401k_per_year"] == 0.00


def test_colorado_take_home_is_the_paycheck_calculators(config):
    r = by_name(offer_compare([ARVADA], "single", config=config))["Arvada job"]
    check = paycheck(100000, "biweekly", "single", city="Arvada", config=config)
    assert r["take_home"]["net_pay_per_check"] == check["net_pay"]
    assert r["take_home"]["pay_frequency"] == "biweekly"
    assert r["take_home"]["checks_per_year"] == 26


def test_sign_on_after_withholding_in_colorado(config):
    offer = {**ARVADA, "sign_on_bonus": 10000}
    r = by_name(offer_compare([offer], "single", config=config))["Arvada job"]
    assert r["take_home"]["sign_on_after_withholding"] == bonus(100000, bonus_amount=10000, config=config)["net"]


def test_no_take_home_outside_colorado(config):
    r = by_name(offer_compare([SF], "single", config=config))["Notion"]
    assert r["take_home"] is None
    assert "CA" in r["take_home_note"] and "before tax" in r["take_home_note"]


def test_differences_between_two_offers(config):
    r = offer_compare([SF, ARVADA], "single", config=config)
    diff = r["difference"]
    assert diff["of"] == ["Arvada job", "Notion"]                 # second minus first, by the order given
    assert diff["changes"]["first_year_total"] == {"before": 250000.00, "after": 150000.00, "change": -100000.00}


def test_employer_401k_over_the_irs_limit_warns(config):
    offer = {**ARVADA, "employer_401k_per_year": 80000}
    r = by_name(offer_compare([offer], "single", config=config))["Arvada job"]
    assert any("72,000" in w for w in r["warnings"])


def test_cautions_on_stock_and_sign_on(config):
    r = by_name(offer_compare([SF], "single", config=config))["Notion"]
    ids = {c["id"] for c in r["cautions"]}
    assert {"rsu_not_cash", "sign_on_repayment"} <= ids


def test_bad_offers_are_refused(config):
    with pytest.raises(ValueError):
        offer_compare([], "single", config=config)
    with pytest.raises(ValueError):
        offer_compare([{**ARVADA, "annual_salary": -1}], "single", config=config)
