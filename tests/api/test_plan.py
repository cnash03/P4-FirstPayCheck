"""The plan: no calculator runs on unconfirmed values, and every figure is the engine's own.

Expected numbers are the eval cases' (eval/README.md), not copied from a run.
"""
import pytest

import engine

CALCULATORS = {
    "paycheck": engine.paycheck, "benefits": engine.benefits_cost,
    "contribution_order": engine.contribution_order, "espp": engine.espp, "split": engine.paycheck_split,
    "bonuses": engine.bonuses, "rsu": engine.rsu, "timeline": engine.timeline,
}
SALARY = "offer_letter.pdf:offer.annual_salary"


def sections(client, **what_if):
    plan = client.post("/plan/what-if", json=what_if).json() if what_if else client.get("/plan").json()
    return plan["sections"]


def test_nothing_runs_until_values_are_confirmed(loaded):
    plan = loaded.get("/plan").json()
    assert plan["ready"] == {"documents": 3, "fields_total": 51, "fields_confirmed": 0, "quiz": False}
    for section in plan["sections"].values():
        assert section["status"] == "blocked" and "result" not in section
    missing = plan["sections"]["paycheck"]["missing"]
    assert {"reason": "unconfirmed", "name": "offer.annual_salary", "plan": None, "coverage_tier": None,
            "field_id": SALARY, "doc": "offer_letter.pdf", "page": 1} in missing
    assert {"reason": "quiz", "name": "filing_status"} in missing


def test_one_unconfirmed_value_blocks_only_the_calculators_that_use_it(loaded, quiz):
    discount = "benefits_guide.pdf:espp.discount_percent"
    ids = [f["id"] for f in loaded.get("/fields").json() if f["id"] != discount]
    loaded.post("/fields/confirm", json={"fields": [{"id": i} for i in ids]})
    loaded.patch("/profile", json=quiz)
    status = {name: s["status"] for name, s in sections(loaded).items()}
    assert status == {"paycheck": "ok", "benefits": "ok", "contribution_order": "ok", "espp": "blocked", "split": "ok", "timeline": "ok"}
    assert [m["field_id"] for m in sections(loaded)["espp"]["missing"]] == [discount]


def test_every_figure_is_the_calculator_output_exactly(ready):
    for name, section in sections(ready).items():
        assert section["status"] == "ok", name
        assert section["result"] == CALCULATORS[name](**section["args"]), name


def test_example_1_take_home_on_the_ppo_750(ready):
    """eval ex1-take-home: 6% 401(k), PPO 750 employee only, Denver."""
    pay = sections(ready, health_plan="PPO 750")["paycheck"]["result"]
    assert pay["gross_pay"] == 3461.54 and pay["net_pay"] == 2417.36
    assert pay["net_pay_without_monthly_local_tax"] == 2423.11
    assert pay["deductions"] == {
        "401k_traditional": 207.69, "medical": 62.00, "federal_withholding": 362.59, "social_security": 210.77,
        "medicare": 49.29, "colorado_withholding": 131.13, "colorado_famli": 14.96, "local_occupational_tax": 5.75}


def test_example_2_plan_costs_and_the_highlight(ready):
    benefits = sections(ready)["benefits"]
    cost = {p["name"]: (p["low_use_year"], p["high_use_year"]) for p in benefits["result"]["plans"]}
    assert cost == {"PPO 750": (1612.00, 5112.00), "PPO 1500": (988.00, 5988.00), "HDHP with HSA": (-32.00, 6468.00)}
    assert benefits["result"]["hsa"]["tax_savings_at_max"] == 1327.95
    assert benefits["highlight"] == {"doctor_visits": "rarely", "basis": "low_use", "plan": "HDHP with HSA"}
    often = sections(ready, doctor_visits="often")["benefits"]["highlight"]
    assert often == {"doctor_visits": "often", "basis": "high_use", "plan": "PPO 750"}


def test_example_3_order_in_dollars_per_check(ready):
    order = sections(ready, health_plan="PPO 750")["contribution_order"]["result"]
    assert {s["id"]: s["per_check"] for s in order["steps"]} == {
        "401k_to_match": 207.69, "hsa": 0.00, "roth_ira": 288.46, "extra_401k": 103.85}
    assert (order["match_per_check"], order["match_per_year"]) == (103.85, 2700.00)


def test_example_4_espp_gain_and_the_example_while_not_enrolled(ready):
    stock = sections(ready)["espp"]
    assert stock["result"]["per_check"] == 0.00 and stock["example"]["built_in_gain_per_period"] == 794.12
    joined = sections(ready, espp_percent=10, health_plan="PPO 750")
    assert joined["espp"]["result"]["per_check"] == 346.15 and "example" not in joined["espp"]
    assert joined["espp"]["result"]["hard_case_triggers"] == ["holding_period"]
    # The ESPP deduction comes out of take-home: 2,417.36 - 346.15
    assert joined["paycheck"]["result"]["net_pay"] == 2071.21


def test_espp_over_the_plan_cap_is_an_error_not_a_number(ready):
    stock = sections(ready, espp_percent=20)["espp"]
    assert stock["status"] == "error" and "15%" in stock["message"]


def test_split_adds_up_to_net_pay(ready):
    for change in ({}, {"emergency_fund_months": 0}, {"retirement_401k_percent": 15}, {"espp_percent": 15}):
        s = sections(ready, **change)
        split = s["split"]["result"]
        assert split["net_pay"] == s["paycheck"]["result"]["net_pay"] == split["total"]
        assert round(sum(b["per_check"] for b in split["buckets"]), 2) == split["net_pay"]


@pytest.mark.parametrize("dollars,per_check", [(0, 0), (1000, 38.46), (5400, 207.69), (12000, 461.54), (24500, 942.31)])
def test_the_401k_slider_changes_pay_and_savings(ready, dollars, per_check):
    """The slider sets dollars a year, up to the IRS limit; each check takes a 26th of it."""
    plan = ready.post("/plan/what-if", json={"retirement_401k_per_year": dollars, "health_plan": "PPO 750"}).json()
    pay = plan["sections"]["paycheck"]["result"]
    assert pay["deductions"].get("401k_traditional", 0) == per_check
    assert pay["net_pay"] == engine.paycheck(90000, "biweekly", "single", retirement_401k_per_year=dollars,
                                             pretax_deductions={"medical": 62.00}, city="Denver")["net_pay"]
    shown = plan["controls"]["retirement_401k"]
    assert (shown["per_year"], shown["per_check"], shown["limit_per_year"]) == (dollars, per_check, 24500)


def test_a_percent_in_the_profile_still_works(ready):
    """The eval's profiles say the 401(k) as a percent; dollars win when both are set."""
    assert sections(ready, retirement_401k_percent=10, health_plan="PPO 750")["paycheck"]["result"]["deductions"]["401k_traditional"] == 346.15
    both = sections(ready, retirement_401k_percent=10, retirement_401k_per_year=2600)["paycheck"]["result"]
    assert both["deductions"]["401k_traditional"] == 100.00


def test_what_if_saves_nothing(ready):
    sections(ready, retirement_401k_per_year=12000, health_plan="PPO 750")
    profile = ready.get("/profile").json()
    assert profile["retirement_401k_per_year"] is None and profile["health_plan"] is None


def test_controls_start_at_the_full_match_and_the_highlighted_plan(ready):
    controls = ready.get("/plan").json()["controls"]
    # 50% of the first 6%: the full match takes 6% of 90,000 = 5,400 a year, and earns 2,700.
    assert controls["retirement_401k"] == {
        "per_year": 5400.00, "per_check": 207.69, "percent_of_pay": 6.0, "limit_per_year": 24500,
        "full_match_per_year": 5400.00, "full_match_at_irs_limit": False, "match_per_year": 2700.00,
        "type": "traditional"}
    assert controls["health_plan"] == "HDHP with HSA" and controls["espp_max_percent"] == 15
    assert controls["health_plans"] == ["HDHP with HSA", "PPO 1500", "PPO 750"]


def test_the_match_shown_follows_the_amount(ready):
    at = lambda dollars: ready.post("/plan/what-if", json={"retirement_401k_per_year": dollars}).json()["controls"]["retirement_401k"]["match_per_year"]
    assert (at(0), at(2700), at(5400), at(24500)) == (0.00, 1350.00, 2700.00, 2700.00)    # nothing past 6% of pay


def test_offer_letter_alone_gives_take_home(client):
    """Proposal Example 1: upload the offer letter, confirm, answer the quiz, see net pay."""
    pdf = open("samples/offer_letter.pdf", "rb").read()
    client.post("/documents", files={"file": ("offer_letter.pdf", pdf, "application/pdf")})
    client.post("/fields/confirm", json={"fields": [{"id": f["id"]} for f in client.get("/fields").json()]})
    client.patch("/profile", json={"filing_status": "single", "city": "Denver"})
    pay = sections(client)["paycheck"]
    assert pay["status"] == "ok" and pay["result"]["deductions"].get("medical") is None
    assert pay["result"]["net_pay"] == engine.paycheck(90000, "biweekly", "single", city="Denver")["net_pay"]


def test_typed_pay_stands_in_for_a_missing_offer_letter(client, quiz):
    """No offer letter among the uploads: salary and pay frequency are typed in instead."""
    pdf = open("samples/benefits_guide.pdf", "rb").read()
    client.post("/documents", files={"file": ("benefits_guide.pdf", pdf, "application/pdf")})
    client.post("/fields/confirm", json={"fields": [{"id": f["id"]} for f in client.get("/fields").json()]})
    client.patch("/profile", json=quiz)
    waiting = sections(client)["paycheck"]
    assert waiting["status"] == "blocked"
    assert {(m["reason"], m["name"]) for m in waiting["missing"]} == {
        ("not_found", "offer.annual_salary"), ("not_found", "offer.pay_frequency")}

    client.patch("/profile", json={"annual_salary": 90000, "pay_frequency": "biweekly"})
    plan = sections(client)
    # With no offer letter there is no start date either, so the timeline alone waits for one to be typed.
    assert {name for name, section in plan.items() if section["status"] != "ok"} == {"timeline"}
    client.patch("/profile", json={"start_date": "2027-01-04"})
    plan = sections(client)
    assert all(section["status"] == "ok" for section in plan.values())
    assert plan["paycheck"]["result"]["net_pay"] == 2446.18            # the same as with the offer letter
    assert {"name": "offer.annual_salary", "value": 90000, "source": "quiz"} in plan["paycheck"]["inputs"]


def test_typed_pay_wins_over_a_document_until_it_is_cleared(ready):
    assert sections(ready)["paycheck"]["result"]["gross_pay"] == 3461.54           # 90,000 / 26, from the letter
    ready.patch("/profile", json={"annual_salary": 100000})
    assert sections(ready)["paycheck"]["result"]["gross_pay"] == 3846.15           # 100,000 / 26
    ready.patch("/profile", json={"pay_frequency": "semimonthly"})
    assert sections(ready)["paycheck"]["result"]["gross_pay"] == 4166.67           # 100,000 / 24
    ready.patch("/profile", json={"annual_salary": None, "pay_frequency": None})
    assert sections(ready)["paycheck"]["result"]["gross_pay"] == 3461.54


def test_a_typed_in_bonus_gets_its_own_section(ready):
    """10% of 90,000: 9,000 before tax, 5,895.90 after the flat withholding (engine/tests/test_bonus.py)."""
    assert "bonus" not in sections(ready)                       # nothing typed in, nothing shown
    plan = sections(ready, bonus_percent=10)
    yearly = plan["bonus"]
    assert yearly["status"] == "ok" and yearly["result"] == engine.bonuses(**yearly["args"])
    assert yearly["args"]["items"] == [
        {"name": "Yearly bonus", "percent": 10.0, "amount": None, "once": False, "payments_per_year": 1}]
    assert (yearly["result"]["amount"], yearly["result"]["withheld"], yearly["result"]["net"]) == (9000.00, 3104.10, 5895.90)
    # A yearly bonus does not change a regular check, but it is part of the year's pay.
    assert plan["paycheck"]["result"]["net_pay"] == sections(ready)["paycheck"]["result"]["net_pay"]
    assert plan["contribution_order"]["args"]["modified_agi"] == 99000.00
    assert sections(ready)["contribution_order"]["args"]["modified_agi"] is None


def test_a_bonus_can_shrink_the_roth_ira_step(ready):
    # 150,000 + 10% = 165,000, inside the single phase-out (153,000 to 168,000); 150,000 alone is under it.
    plain = sections(ready, annual_salary=150000, savings_goal_per_check=1500)["contribution_order"]["result"]
    with_bonus = sections(ready, annual_salary=150000, savings_goal_per_check=1500, bonus_percent=10)["contribution_order"]["result"]
    roth = lambda r: next(s["per_check"] for s in r["steps"] if s["id"] == "roth_ira")
    assert roth(with_bonus) < roth(plain)


def test_a_bonus_waits_for_the_salary_like_everything_else(loaded, quiz):
    loaded.patch("/profile", json={**quiz, "bonus_percent": 10})
    yearly = loaded.get("/plan").json()["sections"]["bonus"]
    assert yearly["status"] == "blocked" and yearly["missing"][0]["name"] == "offer.annual_salary"


def test_extra_pay_on_every_check_is_taxed_as_wages(ready):
    """A stipend or per-period bonus of 200: gross 3,461.54 + 200, and every tax is figured on the total."""
    plain = sections(ready, health_plan="PPO 750")["paycheck"]["result"]
    more = sections(ready, health_plan="PPO 750", extra_pay_per_check=200)["paycheck"]
    assert more["result"] == engine.paycheck(**more["args"])
    assert (more["result"]["base_pay"], more["result"]["gross_pay"]) == (3461.54, 3661.54)
    assert more["result"]["other_taxable_earnings"] == {"extra_pay": 200.0}
    assert plain["net_pay"] < more["result"]["net_pay"] < plain["net_pay"] + 200      # taxed, so less than 200 more
    assert more["result"]["deductions"]["401k_traditional"] == 207.69                 # the 401(k) % is on base pay only


def test_checklist_shows_the_deadline_with_its_page(ready):
    checklist = ready.get("/plan").json()["checklist"]
    deadline = checklist["deadline"]
    assert (deadline["value"], deadline["cite"], deadline["status"]) == ("2027-02-03", "[benefits_guide.pdf p2]", "confirmed")
    items = {i["id"]: i for i in checklist["items"]}
    assert all(items[i]["done"] for i in ("upload", "confirm", "quiz"))
    assert items["401k"]["full_match_per_year"] == 5400.00 and items["401k"]["cite"] == "[benefits_guide.pdf p7]"
    ready.patch("/profile", json={"checklist_done": ["w4"]})
    done = {i["id"]: i["done"] for i in ready.get("/plan").json()["checklist"]["items"]}
    assert done["w4"] is True and done["401k"] is False


# ---- your own HSA contribution ----

def test_an_hsa_contribution_comes_out_of_take_home_before_tax(ready):
    """The samples' HDHP is the chosen plan. 2,600 a year is 100 a check, and take-home falls by less than that."""
    before = ready.get("/plan").json()
    hsa = before["controls"]["hsa"]
    assert hsa["eligible"] and (hsa["per_year"], hsa["per_check"], hsa["limit_per_year"]) == (0, 0, 4400)
    assert hsa["room_per_year"] == 4400 - hsa["employer_per_year"] and hsa["employer_per_year"] > 0
    assert "hsa" not in before["sections"]["paycheck"]["result"]["deductions"]      # nothing chosen, nothing taken

    ready.patch("/profile", json={"hsa_per_year": 2600})
    after = ready.get("/plan").json()
    pay = after["sections"]["paycheck"]
    assert pay["result"] == engine.paycheck(**pay["args"]) and pay["args"]["pretax_deductions"]["hsa"] == 100.00
    assert pay["result"]["deductions"]["hsa"] == 100.00
    drop = before["sections"]["paycheck"]["result"]["net_pay"] - pay["result"]["net_pay"]
    assert 60 < drop < 80                                    # 100 in, less the tax it saves
    assert (after["controls"]["hsa"]["per_year"], after["controls"]["hsa"]["per_check"]) == (2600.00, 100.00)
    assert {"id": "hsa", "label": "HSA, pre-tax (Section 125)", "per_check": 100.00} in after["sections"]["split"]["result"]["saved_before_net_pay"]
    # the timeline's paychecks are the smaller ones
    assert after["sections"]["timeline"]["result"]["events"][0]["net"] == pay["result"]["net_pay"]


def test_an_hsa_choice_above_the_room_is_held_to_it_and_a_plan_without_an_hsa_ignores_it(ready):
    ready.patch("/profile", json={"hsa_per_year": 99999})
    hsa = ready.get("/plan").json()["controls"]["hsa"]
    assert hsa["per_year"] == hsa["room_per_year"] and hsa["held_to_the_room"]
    other = next(name for name in ready.get("/plan").json()["controls"]["health_plans"] if "HDHP" not in name)
    on_ppo = ready.post("/plan/what-if", json={"health_plan": other}).json()
    assert on_ppo["controls"]["hsa"] == {"eligible": False}
    assert "hsa" not in on_ppo["sections"]["paycheck"]["result"]["deductions"]
    assert ready.patch("/profile", json={"hsa_per_year": -5}).status_code == 422


def test_an_hsa_contribution_on_a_typed_plan(client, quiz):
    plan = {"name": "Core HDHP", "plan_type": "hdhp", "premium_per_check": 20, "deductible": 1600, "out_of_pocket_max": 4000, "employer_hsa_annual": 750}
    client.patch("/profile", json={**quiz, "annual_salary": 90000, "pay_frequency": "biweekly", "typed": {"health_plans": [plan]}, "hsa_per_year": 3650})
    p = client.get("/plan").json()
    assert (p["controls"]["hsa"]["room_per_year"], p["controls"]["hsa"]["per_check"]) == (3650.00, 140.38)
    assert p["sections"]["paycheck"]["result"]["deductions"]["hsa"] == 140.38
