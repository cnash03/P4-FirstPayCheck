"""Contribution-order calculator: Appendix A Example 3 (and Example 5's dollar order). Hand-worked."""
import pytest

from engine.contribution_order import (contribution_order, full_match_percent, match_percent_of_pay,
                                       roth_ira_limit)

HALF_OF_SIX = [{"match_percent": 50, "up_to_percent_of_pay": 6}]


def steps(result):
    return {s["id"]: s["per_check"] for s in result["steps"]}


def test_example_3_match_then_roth(config, fields, profiles):
    """'The company matches 6%... Roth IRA, which comes first?' (eval: ex3-match-then-roth)."""
    p = profiles["default"]
    result = contribution_order(fields["offer_letter.pdf:offer.annual_salary"],
                                fields["offer_letter.pdf:offer.pay_frequency"],
                                fields["benefits_guide.pdf:retirement.match_tiers"],
                                p["savings_goal_per_check"], emergency_fund_months=p["emergency_fund_months"],
                                config=config)
    # The match is 50% of the first 6%: worth 3% of pay, not 6%
    assert result["full_match_contribution_percent"] == 6
    assert result["match_percent_of_pay"] == 3
    assert [s["id"] for s in result["steps"]] == ["401k_to_match", "hsa", "roth_ira", "extra_401k"]
    s = steps(result)
    assert s["401k_to_match"] == 207.69          # 3,461.54 x 6%
    assert s["hsa"] == 0                         # PPO 750: no HSA
    assert s["roth_ira"] == 288.46               # 7,500 / 26
    assert s["extra_401k"] == 103.85             # 600 - 207.69 - 288.46
    assert result["match_per_check"] == 103.85   # 3,461.54 x 3%
    assert result["match_per_year"] == 2700.00   # 90,000 x 3%
    assert result["left_over_per_check"] == 0
    assert result["warnings"] == []


def test_example_3_tyler_profile(config, profiles):
    p = profiles["tyler"]
    result = contribution_order(p["annual_salary"], p["pay_frequency"], HALF_OF_SIX, p["savings_goal_per_check"],
                                emergency_fund_months=p["emergency_fund_months"], config=config)
    s = steps(result)
    assert (s["401k_to_match"], s["roth_ira"], s["extra_401k"]) == (196.15, 288.46, 115.39)
    assert (result["match_per_check"], result["match_per_year"]) == (98.08, 2550.00)


def test_hdhp_puts_hsa_second(config):
    # (4,400 - 500) / 26 = 150.00; Roth gets what's left of 600: 600 - 207.69 - 150 = 242.31
    result = contribution_order(90000, "biweekly", HALF_OF_SIX, 600, emergency_fund_months=3,
                                hsa_eligible_plan=True, employer_hsa_annual=500, config=config)
    s = steps(result)
    assert (s["401k_to_match"], s["hsa"], s["roth_ira"], s["extra_401k"]) == (207.69, 150.00, 242.31, 0)


def test_tyler_hdhp_hsa_step(config):
    # (4,400 - 750) / 26 = 140.38
    result = contribution_order(85000, "biweekly", HALF_OF_SIX, 600, emergency_fund_months=3,
                                hsa_eligible_plan=True, employer_hsa_annual=750, config=config)
    assert steps(result)["hsa"] == 140.38


def test_no_emergency_fund_builds_it_after_the_match(config):
    result = contribution_order(90000, "biweekly", HALF_OF_SIX, 600, emergency_fund_months=0, config=config)
    assert [s["id"] for s in result["steps"]] == ["401k_to_match", "emergency_fund"]
    assert steps(result) == {"401k_to_match": 207.69, "emergency_fund": 392.31}


def test_goal_smaller_than_match(config):
    # All 150 to the 401(k): 4.33% of pay, matched at 50% = 75.00 a check
    result = contribution_order(90000, "biweekly", HALF_OF_SIX, 150, emergency_fund_months=3, config=config)
    assert steps(result)["401k_to_match"] == 150.00
    assert result["match_per_check"] == 75.00
    assert result["match_per_year"] == 1950.00
    assert result["warnings"]


def test_married_family_profile_without_emergency_fund(config, profiles):
    p = profiles["married_hdhp_family"]
    result = contribution_order(p["annual_salary"], p["pay_frequency"], HALF_OF_SIX, p["savings_goal_per_check"],
                                emergency_fund_months=p["emergency_fund_months"], hsa_eligible_plan=True,
                                employer_hsa_annual=1000, coverage=p["coverage"],
                                filing_status=p["filing_status"], age=p["age"], config=config)
    # 120,000 / 26 = 4,615.38 x 6% = 276.92; the rest of 1,000 to the emergency fund
    assert steps(result) == {"401k_to_match": 276.92, "emergency_fund": 723.08}


def test_multi_tier_match():
    tiers = [{"match_percent": 100, "up_to_percent_of_pay": 3}, {"match_percent": 50, "up_to_percent_of_pay": 5}]
    assert full_match_percent(tiers) == 5
    assert match_percent_of_pay(5, tiers) == 4      # 3 + 50% x 2
    assert match_percent_of_pay(2, tiers) == 2
    assert match_percent_of_pay(10, tiers) == 4


def test_multi_tier_match_dollars(config):
    tiers = [{"match_percent": 100, "up_to_percent_of_pay": 3}, {"match_percent": 50, "up_to_percent_of_pay": 5}]
    result = contribution_order(52000, "biweekly", tiers, 500, emergency_fund_months=6, config=config)
    assert steps(result)["401k_to_match"] == 100.00    # 2,000 x 5%
    assert (result["match_per_check"], result["match_per_year"]) == (80.00, 2080.00)


@pytest.mark.parametrize("magi,status,age,expected", [
    (100000, "single", None, 7500),
    (153000, "single", None, 7500),
    (160000, "single", None, 4000),     # 7,500 x (1 - 7,000 / 15,000) = 4,000
    (161234, "single", None, 3390),     # 7,500 x (1 - 8,234 / 15,000) = 3,383.00, rounded up to 3,390
    (167900, "single", None, 200),      # 50.00, raised to the 200 minimum
    (168000, "single", None, 0),
    (247000, "married_filing_jointly", None, 3750),  # 7,500 x (1 - 5,000 / 10,000)
    (100000, "single", 50, 8600),       # + 1,100 catch-up
])
def test_roth_ira_phaseout(config, magi, status, age, expected):
    assert roth_ira_limit(magi, status, age, config) == expected


def test_high_earner_hits_401k_limit_and_roth_phaseout(config):
    # 300,000 / 26 = 11,538.46; 6% = 692.31. Over the Roth limit -> 0.
    # Extra 401(k): 24,500 / 26 = 942.31 - 692.31 = 250.00; left over 3,000 - 942.31 = 2,057.69
    result = contribution_order(300000, "biweekly", HALF_OF_SIX, 3000, emergency_fund_months=6, config=config)
    s = steps(result)
    assert (s["401k_to_match"], s["roth_ira"], s["extra_401k"]) == (692.31, 0, 250.00)
    assert result["left_over_per_check"] == 2057.69
    assert any("backdoor" in w for w in result["warnings"])


# ---- A match with no percent cap: "50% of what you put in, up to the IRS limit" ----

UP_TO_THE_LIMIT = [{"match_percent": 50, "up_to_percent_of_pay": None}]


def test_full_match_contribution_for_both_kinds_of_match(config):
    from engine.contribution_order import full_match_contribution
    # Percent of pay: 6% of 90,000.
    assert full_match_contribution(90000, HALF_OF_SIX, config) == {
        "per_year": 5400.00, "percent_of_pay": 6, "at_irs_limit": False, "in_dollars": False}
    # No percent cap: the whole 24,500 deferral limit, which is 27.22% of 90,000.
    full = full_match_contribution(90000, UP_TO_THE_LIMIT, config)
    assert (full["per_year"], full["at_irs_limit"], round(full["percent_of_pay"], 2)) == (24500.00, True, 27.22)
    # A percent cap that would pass the limit is cut off there too: 10% of 400,000 is 40,000.
    assert full_match_contribution(400000, [{"match_percent": 100, "up_to_percent_of_pay": 10}], config)["per_year"] == 24500.00
    assert full_match_contribution(90000, [], config) == {
        "per_year": 0.0, "percent_of_pay": 0, "at_irs_limit": False, "in_dollars": False}


def test_employer_match_per_year(config):
    from engine.contribution_order import employer_match_per_year
    assert employer_match_per_year(90000, 5400, HALF_OF_SIX) == 2700.00       # 50% of 5,400
    assert employer_match_per_year(90000, 9000, HALF_OF_SIX) == 2700.00       # nothing past 6% of pay
    assert employer_match_per_year(90000, 2700, HALF_OF_SIX) == 1350.00
    assert employer_match_per_year(90000, 24500, UP_TO_THE_LIMIT) == 12250.00  # 50% of every dollar
    assert employer_match_per_year(90000, 10000, UP_TO_THE_LIMIT) == 5000.00
    assert employer_match_per_year(90000, 5400, []) == 0.00


def test_match_up_to_the_irs_limit_takes_the_whole_401k_first(config):
    """Goal 1,500 a check. The full match needs 24,500 / 26 = 942.31; the match is half of it."""
    r = contribution_order(90000, "biweekly", UP_TO_THE_LIMIT, 1500, emergency_fund_months=3, config=config)
    s = steps(r)
    assert s["401k_to_match"] == 942.31
    assert r["steps"][0]["label"] == "401(k) to the IRS limit for the full match"
    assert (r["match_per_check"], r["match_per_year"]) == (471.15, 12250.00)   # not 50% of the whole salary
    assert (r["full_match_contribution_per_year"], r["full_match_at_irs_limit"]) == (24500.00, True)
    assert r["full_match_contribution_percent"] == 27.22
    assert s["roth_ira"] == 288.46 and s["extra_401k"] == 0     # the limit is already used
    assert r["left_over_per_check"] == 269.23                   # 1,500 - 942.31 - 288.46


def test_a_small_goal_gets_half_matched_under_that_plan(config):
    r = contribution_order(90000, "biweekly", UP_TO_THE_LIMIT, 600, emergency_fund_months=3, config=config)
    assert steps(r)["401k_to_match"] == 600.00 and r["match_per_check"] == 300.00
    assert any("needed for the full match" in w for w in r["warnings"])



def test_a_steps_yearly_figure_is_the_real_one_not_26_rounded_checks(config):
    """24,500 / 26 rounds to 942.31 a check, but the year is 24,500.00, not 24,500.06."""
    by_id = lambda r: {s["id"]: (s["per_check"], s["per_year"]) for s in r["steps"]}
    limit = by_id(contribution_order(90000, "biweekly", UP_TO_THE_LIMIT, 1500, emergency_fund_months=3, config=config))
    assert limit["401k_to_match"] == (942.31, 24500.00) and limit["roth_ira"] == (288.46, 7500.00)
    six = by_id(contribution_order(90000, "biweekly", HALF_OF_SIX, 600, emergency_fund_months=3, config=config))
    assert six["401k_to_match"] == (207.69, 5400.00)


# ---- A match capped at a share of the IRS limit: "100% of what you put in, up to 50% of the IRS limit" ----

HALF_THE_LIMIT = [{"match_percent": 100, "up_to_percent_of_pay": None, "up_to_percent_of_irs_limit": 50}]


def test_match_up_to_a_share_of_the_irs_limit(config):
    from engine.contribution_order import employer_match_per_year, full_match_contribution
    # 50% of the 24,500 limit = 12,250 of contributions are matched: 13.61% of pay at 90,000 a year.
    full = full_match_contribution(90000, HALF_THE_LIMIT, config)
    assert (full["per_year"], full["at_irs_limit"], full["in_dollars"], round(full["percent_of_pay"], 2)) == (
        12250.00, False, True, 13.61)
    assert employer_match_per_year(90000, 6000, HALF_THE_LIMIT, config) == 6000.00      # dollar for dollar
    assert employer_match_per_year(90000, 12250, HALF_THE_LIMIT, config) == 12250.00
    assert employer_match_per_year(90000, 24500, HALF_THE_LIMIT, config) == 12250.00    # nothing past the cap
    # The whole limit, said as a share, is the same as saying "up to the IRS limit".
    whole = [{"match_percent": 50, "up_to_percent_of_pay": None, "up_to_percent_of_irs_limit": 100}]
    assert full_match_contribution(90000, whole, config) == full_match_contribution(90000, UP_TO_THE_LIMIT, config)
    assert employer_match_per_year(90000, 24500, whole, config) == 12250.00


def test_the_order_fills_the_matched_part_first_then_moves_on(config):
    """Goal 1,500 a check. Matched part: 12,250 / 26 = 471.15. Then Roth IRA 288.46, then the rest of the 401(k)."""
    r = contribution_order(90000, "biweekly", HALF_THE_LIMIT, 1500, emergency_fund_months=3, config=config)
    s = steps(r)
    assert r["steps"][0]["label"] == "401(k) at $12,250.00 a year for the full match"   # privacy: allow (a 401(k) amount)
    assert (s["401k_to_match"], r["match_per_check"], r["match_per_year"]) == (471.15, 471.15, 12250.00)
    assert r["steps"][0]["per_year"] == 12250.00            # the year, to the cent
    assert s["roth_ira"] == 288.46
    assert s["extra_401k"] == 471.16            # the other half of the limit: 942.31 - 471.15
    assert r["left_over_per_check"] == 269.23


@pytest.mark.parametrize("share", [0, -5, 101])
def test_a_share_of_the_limit_must_be_between_0_and_100(config, share):
    with pytest.raises(ValueError):
        contribution_order(90000, "biweekly", [{"match_percent": 50, "up_to_percent_of_pay": None,
                                               "up_to_percent_of_irs_limit": share}], 600,
                           emergency_fund_months=3, config=config)


# ---- A match capped in dollars: "50% of what you put in, up to 6,000 a year from the company" ----

UP_TO_6000 = [{"match_percent": 50, "up_to_percent_of_pay": None, "max_match_per_year": 6000}]


def test_match_capped_by_the_most_the_company_adds(config):
    from engine.contribution_order import employer_match_per_year, full_match_contribution
    # A 50% match of 6,000 takes 12,000 from you: 13.33% of pay at 90,000 a year.
    full = full_match_contribution(90000, UP_TO_6000, config)
    assert (full["per_year"], full["at_irs_limit"], full["in_dollars"], round(full["percent_of_pay"], 2)) == (
        12000.00, False, True, 13.33)
    assert employer_match_per_year(90000, 6000, UP_TO_6000, config) == 3000.00
    assert employer_match_per_year(90000, 12000, UP_TO_6000, config) == 6000.00
    assert employer_match_per_year(90000, 24500, UP_TO_6000, config) == 6000.00     # nothing past the cap
    r = contribution_order(90000, "biweekly", UP_TO_6000, 1500, emergency_fund_months=3, config=config)
    assert "12,000.00" in r["steps"][0]["label"] and r["steps"][0]["per_year"] == 12000.00
    assert (r["match_per_check"], r["match_per_year"]) == (230.77, 6000.00)       # 6,000 / 26


def test_a_dollar_cap_past_the_irs_limit_is_capped_by_the_limit(config):
    from engine.contribution_order import employer_match_per_year, full_match_contribution
    # 50% up to 20,000 would take 40,000 from you; the limit is 24,500, so the most is 12,250.
    generous = [{"match_percent": 50, "up_to_percent_of_pay": None, "max_match_per_year": 20000}]
    full = full_match_contribution(90000, generous, config)
    assert (full["per_year"], full["at_irs_limit"]) == (24500.00, True)
    assert employer_match_per_year(90000, 24500, generous, config) == 12250.00
    with pytest.raises(ValueError):
        full_match_contribution(90000, [{"match_percent": 50, "up_to_percent_of_pay": None, "max_match_per_year": -1}], config)


def test_roth_ira_income_check_is_reported(config):
    """The answer can say $90k is under the Roth IRA income limit: the check is in the result."""
    r = contribution_order(90000, "biweekly", [{"match_percent": 50, "up_to_percent_of_pay": 6}], 600,
                           emergency_fund_months=3, config=config)
    assert r["roth_ira_income"] == {"modified_agi": 90000, "filing_status": "single",
                                    "phaseout_start": 153000, "phaseout_end": 168000,
                                    "limit_per_year": 7500, "under_phaseout": True}


def test_roth_ira_income_check_in_the_phaseout(config):
    r = contribution_order(160000, "biweekly", [], 3000, emergency_fund_months=3, config=config)
    assert r["roth_ira_income"]["under_phaseout"] is False
    assert 0 < r["roth_ira_income"]["limit_per_year"] < 7500


def test_no_roth_income_check_while_the_emergency_fund_comes_first(config):
    r = contribution_order(90000, "biweekly", [], 600, emergency_fund_months=0, config=config)
    assert r["roth_ira_income"] is None
