"""Typed-in values: whatever a document does not give can be entered by hand, counts as
confirmed, and is used ahead of the documents."""
import pytest

import engine

PAY = {"annual_salary": 90000, "pay_frequency": "biweekly"}
HDHP = {"name": "Core HDHP", "plan_type": "hdhp", "premium_per_check": 20, "deductible": 3000,
        "out_of_pocket_max": 6000, "employer_hsa_annual": 750}
PPO = {"name": "Plus PPO", "plan_type": "ppo", "premium_per_check": 70, "deductible": 500, "out_of_pocket_max": 3000}
TO_THE_LIMIT = {"match_percent": 50, "up_to_percent_of_pay": None}
STOCK = {"discount_percent": 10, "offering_period_months": 3, "lookback": False,
         "holding_period_months": None, "max_contribution_percent": 15}


def plan(client, **what_if):
    return (client.post("/plan/what-if", json=what_if) if what_if else client.get("/plan")).json()


def test_a_whole_plan_from_typed_values_and_no_documents(client, quiz):
    """Nothing uploaded: pay, two health plans, the match, the stock plan and the deadline are all typed."""
    client.patch("/profile", json={**quiz, **PAY, "typed": {
        "health_plans": [HDHP, PPO], "match": TO_THE_LIMIT, "espp": STOCK, "enrollment_deadline": "2027-02-10"}})
    p = plan(client)
    assert {k: v["status"] for k, v in p["sections"].items()} == {
        "paycheck": "ok", "benefits": "ok", "contribution_order": "ok", "espp": "ok", "split": "ok", "timeline": "blocked"}
    assert p["sections"].pop("timeline")["missing"] == [{"reason": "not_found", "name": "offer.start_date", "plan": None, "coverage_tier": None}]
    for name, section in p["sections"].items():      # still the calculators' own output, unchanged
        calculator = {"paycheck": engine.paycheck, "benefits": engine.benefits_cost, "split": engine.paycheck_split,
                      "contribution_order": engine.contribution_order, "espp": engine.espp}[name]
        assert section["result"] == calculator(**section["args"]), name

    cost = {x["name"]: (x["low_use_year"], x["high_use_year"]) for x in p["sections"]["benefits"]["result"]["plans"]}
    # HDHP: 20 x 26 = 520 premiums - 750 company HSA = -230; + 6,000 max = 5,770. PPO: 1,820 and 4,820.
    assert cost == {"Core HDHP": (-230.00, 5770.00), "Plus PPO": (1820.00, 4820.00)}
    assert p["controls"]["health_plans"] == ["Core HDHP", "Plus PPO"] and p["controls"]["health_plan"] == "Core HDHP"
    assert p["sections"]["paycheck"]["result"]["deductions"]["medical"] == 20.00
    assert p["sections"]["espp"]["result"]["hard_case_triggers"] == ["holding_period_not_stated"]
    assert p["checklist"]["deadline"]["value"] == "2027-02-10" and p["checklist"]["deadline"]["source"] == "typed"


def test_typed_values_are_labelled_and_have_no_page(client, quiz):
    client.patch("/profile", json={**quiz, **PAY, "typed": {"health_plans": [HDHP], "match": TO_THE_LIMIT}})
    inputs = plan(client)["sections"]["benefits"]["inputs"]
    premium = next(i for i in inputs if i["name"] == "health.premium")
    assert premium == {"name": "health.premium", "plan": "Core HDHP", "coverage_tier": None, "value": 20.0,
                       "unit": "usd_per_paycheck", "source": "typed"}
    assert not any("cite" in i or "page" in i for i in inputs)


def test_a_match_that_runs_to_the_irs_limit(client, quiz):
    """'50% of what you put in, up to the IRS limit': full at 24,500 a year, worth 12,250."""
    client.patch("/profile", json={**quiz, **PAY, "typed": {"match": TO_THE_LIMIT}, "savings_goal_per_check": 1500})
    p = plan(client)
    assert p["controls"]["retirement_401k"] == {
        "per_year": 24500.00, "per_check": 942.31, "percent_of_pay": 27.22, "limit_per_year": 24500,
        "full_match_per_year": 24500.00, "full_match_at_irs_limit": True, "match_per_year": 12250.00,
        "type": "traditional"}
    order = p["sections"]["contribution_order"]["result"]
    assert order["steps"][0]["label"] == "401(k) to the IRS limit for the full match"
    assert (order["steps"][0]["per_check"], order["match_per_check"], order["match_per_year"]) == (942.31, 471.15, 12250.00)
    # Putting in less earns half of whatever goes in.
    assert plan(client, retirement_401k_per_year=10000)["controls"]["retirement_401k"]["match_per_year"] == 5000.00


def test_a_typed_value_is_used_ahead_of_the_documents_until_cleared(ready):
    assert plan(ready)["sections"]["contribution_order"]["result"]["match_per_year"] == 2700.00      # the guide's 50% of 6%
    ready.patch("/profile", json={"typed": {"match": {"match_percent": 100, "up_to_percent_of_pay": 4}}})
    order = plan(ready)["sections"]["contribution_order"]
    assert order["result"]["match_per_year"] == 3600.00                                             # 100% of 4% of 90,000
    assert [i.get("source") for i in order["inputs"] if i["name"] == "retirement.match_tiers"] == ["typed"]
    ready.patch("/profile", json={"typed": {}})
    assert plan(ready)["sections"]["contribution_order"]["result"]["match_per_year"] == 2700.00


def test_a_typed_plan_joins_the_documents_plans_and_replaces_one_of_the_same_name(ready):
    ready.patch("/profile", json={"typed": {"health_plans": [PPO, {**PPO, "name": "PPO 750", "premium_per_check": 99}]}})
    p = plan(ready)
    assert p["controls"]["health_plans"] == ["HDHP with HSA", "PPO 1500", "PPO 750", "Plus PPO"]
    premiums = {x["name"]: x["premiums_per_year"] for x in p["sections"]["benefits"]["result"]["plans"]}
    assert premiums["Plus PPO"] == 1820.00 and premiums["PPO 750"] == 2574.00        # 99 x 26, not the guide's 62


def test_a_typed_value_settles_a_disagreement_between_documents(ready):
    pdf = open("safety/injection/benefits_guide_injected.pdf", "rb").read()
    ready.post("/documents", files={"file": ("benefits_guide_injected.pdf", pdf, "application/pdf")})
    ready.post("/fields/confirm", json={"fields": [{"id": f["id"]} for f in ready.get("/fields").json()]})
    ready.post("/fields/confirm", json={"fields": [{"id": "benefits_guide_injected.pdf:espp.discount_percent", "value": 10}]})
    assert plan(ready)["sections"]["espp"]["status"] == "blocked"
    ready.patch("/profile", json={"typed": {"espp": {**STOCK, "discount_percent": 15, "offering_period_months": 6,
                                                      "lookback": True, "holding_period_months": 6}}})
    assert plan(ready)["sections"]["espp"]["status"] == "ok"


@pytest.mark.parametrize("bad", [
    {"health_plans": [{**HDHP, "premium_per_check": -1}]},
    {"health_plans": [{**HDHP, "plan_type": "gold"}]},
    {"health_plans": [{"name": "Half a plan"}]},
    {"match": {"match_percent": 50, "up_to_percent_of_pay": 0}},
    {"espp": {**STOCK, "discount_percent": 100}},
    {"enrollment_deadline": "next Friday"},
    {"something_else": 1},
])
def test_bad_typed_values_are_refused(client, bad):
    assert client.patch("/profile", json={"typed": bad}).status_code == 422
    assert client.get("/profile").json()["typed"] == {
        "health_plans": [], "match": None, "espp": None, "rsu": None, "bonuses": [], "enrollment_deadline": None}


def test_a_match_capped_at_a_share_of_the_irs_limit(client, quiz):
    """'100% of what you put in, up to 50% of the IRS limit': full at 12,250 a year, worth 12,250."""
    share = {"match_percent": 100, "up_to_percent_of_pay": None, "up_to_percent_of_irs_limit": 50}
    client.patch("/profile", json={**quiz, **PAY, "typed": {"match": share}, "savings_goal_per_check": 1500})
    p = plan(client)
    shown = p["controls"]["retirement_401k"]
    assert (shown["per_year"], shown["full_match_per_year"], shown["full_match_at_irs_limit"], shown["match_per_year"]) == (
        12250.00, 12250.00, False, 12250.00)
    assert p["sections"]["contribution_order"]["result"]["steps"][0]["label"] == "401(k) at $12,250.00 a year for the full match"
    at = lambda dollars: plan(client, retirement_401k_per_year=dollars)["controls"]["retirement_401k"]["match_per_year"]
    assert (at(6000), at(24500)) == (6000.00, 12250.00)
    # one cap or the other, never both
    both = {"match_percent": 50, "up_to_percent_of_pay": 6, "up_to_percent_of_irs_limit": 50}
    assert client.patch("/profile", json={"typed": {"match": both}}).status_code == 422


def test_a_typed_stock_grant_gets_its_own_section(ready):
    """60,000 over 4 years, quarterly: 15,000 a year, 3,750 a vesting date (engine/tests/test_rsu.py)."""
    assert "rsu" not in plan(ready)["sections"]
    ready.patch("/profile", json={"typed": {"rsu": {"grant_value": 60000, "vesting_years": 4, "vests_per_year": 4}}})
    p = plan(ready)
    grant = p["sections"]["rsu"]
    assert grant["status"] == "ok" and grant["result"] == engine.rsu(**grant["args"])
    assert (grant["result"]["per_year"], grant["result"]["per_vest"], grant["result"]["net_per_year"]) == (15000.00, 3750.00, 9826.50)
    assert [(i["name"], i["source"], i["value"]["grant_value"]) for i in grant["inputs"] if i["name"] == "rsu.grant"] == [
        ("rsu.grant", "typed", 60000.0)]
    # Vesting stock is part of the year's pay, with a bonus too when there is one.
    assert p["sections"]["contribution_order"]["args"]["modified_agi"] == 105000.00
    assert plan(ready, bonus_percent=10)["sections"]["contribution_order"]["args"]["modified_agi"] == 114000.00
    # A regular check does not change.
    assert p["sections"]["paycheck"]["result"]["net_pay"] == 2446.18


@pytest.mark.parametrize("bad", [{"grant_value": -1, "vesting_years": 4}, {"grant_value": 60000, "vesting_years": 0},
                                 {"grant_value": 60000, "vesting_years": 4, "vests_per_year": 0}])
def test_a_bad_stock_grant_is_refused(client, bad):
    assert client.patch("/profile", json={"typed": {"rsu": bad}}).status_code == 422


def test_a_match_capped_in_dollars(client, quiz):
    """'50% of what you put in, up to 6,000 a year': full at 12,000 a year from you."""
    capped = {"match_percent": 50, "up_to_percent_of_pay": None, "max_match_per_year": 6000}
    client.patch("/profile", json={**quiz, **PAY, "typed": {"match": capped}, "savings_goal_per_check": 1500})
    shown = plan(client)["controls"]["retirement_401k"]
    assert (shown["per_year"], shown["full_match_per_year"], shown["full_match_at_irs_limit"], shown["match_per_year"]) == (
        12000.00, 12000.00, False, 6000.00)
    at = lambda dollars: plan(client, retirement_401k_per_year=dollars)["controls"]["retirement_401k"]["match_per_year"]
    assert (at(6000), at(24500)) == (3000.00, 6000.00)
    for two_caps in ({**capped, "up_to_percent_of_pay": 6}, {**capped, "up_to_percent_of_irs_limit": 50}):
        assert client.patch("/profile", json={"typed": {"match": two_caps}}).status_code == 422


def test_more_bonuses_join_the_yearly_one(ready):
    """10% yearly (9,000), a second yearly 15% (13,500) and 6,000 once: 28,500 in all on a 90,000 salary."""
    more = [{"name": "Clearance", "percent": 15}, {"name": "Relocation", "amount": 6000, "once": True}]
    ready.patch("/profile", json={"bonus_percent": 10, "typed": {"bonuses": more}})
    p = plan(ready)
    section = p["sections"]["bonus"]
    assert section["calculator"] == "bonuses" and section["result"] == engine.bonuses(**section["args"])
    assert [(item["name"], item["amount"], item["once"]) for item in section["result"]["items"]] == [
        ("Yearly bonus", 9000.00, False), ("Clearance", 13500.00, False), ("Relocation", 6000.00, True)]
    assert (section["result"]["amount"], section["result"]["yearly"], section["result"]["one_time"]) == (28500.00, 22500.00, 6000.00)
    assert p["sections"]["contribution_order"]["args"]["modified_agi"] == 118500.00
    # Without the Pay card's bonus the others still show.
    ready.patch("/profile", json={"bonus_percent": None})
    assert [item["name"] for item in plan(ready)["sections"]["bonus"]["result"]["items"]] == ["Clearance", "Relocation"]
    ready.patch("/profile", json={"typed": {"bonuses": []}})
    assert "bonus" not in plan(ready)["sections"]


@pytest.mark.parametrize("bad", [{"name": "Both", "percent": 10, "amount": 500}, {"name": "Neither"},
                                 {"name": "", "percent": 10}, {"name": "Minus", "amount": -1}])
def test_a_bad_bonus_is_refused(client, bad):
    assert client.patch("/profile", json={"typed": {"bonuses": [bad]}}).status_code == 422


def test_a_stock_grant_with_a_first_vesting_date(ready):
    """80,000 over 3.5 years, yearly, the first date after 6 months: four parts of 20,000."""
    grant = {"grant_value": 80000, "vesting_years": 3.5, "vests_per_year": 1, "first_vest_months": 6}
    ready.patch("/profile", json={"typed": {"rsu": grant}})
    section = plan(ready)["sections"]["rsu"]
    assert section["status"] == "ok" and section["result"] == engine.rsu(**section["args"])
    assert (section["result"]["vests"], section["result"]["per_vest"], section["result"]["per_year"]) == (4, 20000.00, 20000.00)
    # The year's bonuses are counted before the stock for the wage bases.
    ready.patch("/profile", json={"bonus_percent": 10})
    assert plan(ready)["sections"]["rsu"]["args"]["ytd_fica_wages"] == 99000.00
    assert ready.patch("/profile", json={"typed": {"rsu": {**grant, "first_vest_months": 0}}}).status_code == 422


STOCK_AWARD = ("On-hire stock award\n\nAward amount              $60,000 USD, converted to shares on the award date\n\n"
               "Your award will vest over 3.5 years after your start date.\n\n"
               "Then          25% will vest annually thereafter, on the vest date.\n")


def stock_award_pdf(folder):
    from reportlab.lib.pagesizes import letter
    from reportlab.pdfgen import canvas
    path = folder / "stock_award.pdf"
    page = canvas.Canvas(str(path), pagesize=letter)
    for n, line in enumerate(STOCK_AWARD.splitlines()):
        page.drawString(72, 720 - 16 * n, line.strip() if "Award amount" not in line and "Then" not in line else line.split("  ")[0])
        if "Award amount" in line or "Then" in line:
            page.drawString(260, 720 - 16 * n, line.split("  ")[-1].strip())
    page.save()
    return path


def test_a_stock_grant_read_from_a_document(ready, tmp_path):
    """The reader finds it; the plan waits until it is confirmed; a typed grant then wins over it."""
    with open(stock_award_pdf(tmp_path), "rb") as pdf:
        assert ready.post("/documents", files={"file": ("stock_award.pdf", pdf, "application/pdf")}).json()["fields"] == 1
    (field,) = [f for f in ready.get("/fields").json() if f["name"] == "rsu.grant"]
    assert (field["unit"], field["status"], field["value"]) == (
        "stock_grant", "unconfirmed", {"grant_value": 60000, "vesting_years": 3.5, "vests_per_year": 1, "first_vest_months": 6})
    waiting = plan(ready)["sections"]["rsu"]
    assert waiting["status"] == "blocked" and waiting["missing"][0]["reason"] == "unconfirmed"

    ready.post("/fields/confirm", json={"fields": [{"id": field["id"]}]})
    section = plan(ready)["sections"]["rsu"]
    assert section["status"] == "ok" and section["result"] == engine.rsu(**section["args"])
    assert (section["result"]["vests"], section["result"]["per_vest"], section["result"]["first_vest_months"]) == (4, 15000.00, 6)
    assert section["inputs"][-1]["doc"] == "stock_award.pdf" and section["inputs"][-1]["page"] == 1

    ready.patch("/profile", json={"typed": {"rsu": {"grant_value": 80000, "vesting_years": 4, "vests_per_year": 4}}})
    typed = plan(ready)["sections"]["rsu"]
    assert typed["result"]["grant_value"] == 80000.00 and typed["inputs"][-1]["source"] == "typed"


# ---- how often a bonus is paid, and when money arrives ----

def test_a_bonus_paid_quarterly(ready):
    """10% of 90,000 paid every quarter: four payments of 2,250, 1,473.98 each after withholding."""
    ready.patch("/profile", json={"bonus_percent": 10, "bonus_paid": "quarterly",
                                  "typed": {"bonuses": [{"name": "Clearance", "percent": 15, "paid": "twice_a_year"},
                                                        {"name": "Relocation", "amount": 6000, "paid": "once"}]}})
    items = {item["name"]: item for item in plan(ready)["sections"]["bonus"]["result"]["items"]}
    assert [(items[n]["payments_per_year"], items[n]["per_payment"], items[n]["once"]) for n in ("Yearly bonus", "Clearance", "Relocation")] == [
        (4, 2250.00, False), (2, 6750.00, False), (1, 6000.00, True)]
    assert items["Yearly bonus"]["net_per_payment"] == 1473.98
    # A profile saved before `paid` existed said "once": true.
    ready.patch("/profile", json={"typed": {"bonuses": [{"name": "Signing", "amount": 5000, "once": True}]}})
    assert ready.get("/profile").json()["typed"]["bonuses"][0]["paid"] == "once"
    assert ready.patch("/profile", json={"bonus_paid": "fortnightly"}).status_code == 422


def test_when_money_arrives(ready):
    """The sample offer starts on 2027-01-04 and pays 2,446.18 every two weeks: the first check is on the 18th."""
    section = plan(ready)["sections"]["timeline"]
    assert section["status"] == "ok" and section["result"] == engine.timeline(**section["args"])
    result = section["result"]
    assert (result["start_date"], result["first_paycheck"], result["months"]) == ("2027-01-04", "2027-01-18", 48)
    assert [e["net"] for e in result["events"][:2]] == [2446.18, 2446.18] and len(result["by_month"]) == 49
    assert {"name": "offer.start_date", "doc": "offer_letter.pdf"}.items() <= section["inputs"][0].items()

    # A quarterly bonus, a one-time payment and a stock grant each land on their dates.
    ready.patch("/profile", json={"bonus_percent": 10, "bonus_paid": "quarterly", "typed": {
        "bonuses": [{"name": "Relocation", "amount": 6000, "paid": "once"}],
        "rsu": {"grant_value": 80000, "vesting_years": 3.5, "vests_per_year": 1, "first_vest_months": 6}}})
    result = plan(ready)["sections"]["timeline"]["result"]
    special = [(e["date"], e["kind"], e["name"], e["net"]) for e in result["events"] if e["kind"] != "paycheck"]
    assert special[:4] == [("2027-01-18", "bonus", "Relocation", 3930.60), ("2027-04-04", "bonus", "Yearly bonus", 1473.98),
                           ("2027-07-04", "bonus", "Yearly bonus", 1473.98), ("2027-07-04", "stock", "Stock vests", 13102.00)]      # 20,000 less 6,898.00 withheld
    assert [e["date"] for e in result["events"] if e["kind"] == "stock"] == ["2027-07-04", "2028-07-04", "2029-07-04", "2030-07-04"]

    # A start date typed on the Pay card wins over the document's.
    ready.patch("/profile", json={"start_date": "2027-03-01"})
    assert plan(ready)["sections"]["timeline"]["result"]["first_paycheck"] == "2027-03-15"
    assert ready.patch("/profile", json={"start_date": "March 1"}).status_code == 422


def test_the_timeline_waits_for_a_start_date_and_for_the_paycheck(client, quiz):
    client.patch("/profile", json={**quiz, **PAY})
    waiting = plan(client)["sections"]["timeline"]
    assert waiting["status"] == "blocked" and [m["name"] for m in waiting["missing"]] == ["offer.start_date"]
    client.patch("/profile", json={"start_date": "2027-01-04"})
    assert plan(client)["sections"]["timeline"]["status"] == "ok"
    client.patch("/profile", json={"pay_frequency": None})
    assert {m["name"] for m in plan(client)["sections"]["timeline"]["missing"]} == {"offer.pay_frequency"}
