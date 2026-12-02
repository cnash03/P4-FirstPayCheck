"""The agent's tools: plan-backed, so their figures are the dashboard's and a missing value blocks.

Expected numbers are the eval cases' (eval/README.md), not copied from a run.
"""
import pytest

from agent.store import build_store
from agent.tools import ToolBox, ToolError

from .conftest import SAMPLES

SALARY = "offer_letter.pdf:offer.annual_salary"


def not_enrolled(profile, store_db):
    """Example 1's take-home has no stock purchase line; the default profile buys 10% (for
    Example 4), which api/eval_chat.py also drops for the other cases."""
    return ToolBox({**profile, "espp_percent": 0}, store_db)


# ---- the five examples ----

def test_paycheck_matches_example_1(profile, store_db):
    r = not_enrolled(profile, store_db).run("paycheck", {})
    assert r["status"] == "ok" and r["calculator"] == "paycheck"
    assert r["result"]["gross_pay"] == 3461.54 and r["result"]["net_pay"] == 2417.36
    assert "what_if" not in r


def test_benefits_matches_example_2(toolbox):
    r = toolbox.run("benefits_cost", {})
    cost = {p["name"]: (p["low_use_year"], p["high_use_year"]) for p in r["result"]["plans"]}
    assert cost == {"PPO 750": (1612.00, 5112.00), "PPO 1500": (988.00, 5988.00), "HDHP with HSA": (-32.00, 6468.00)}
    assert r["highlight"]["plan"] == "HDHP with HSA"


def test_order_matches_example_3(toolbox):
    r = toolbox.run("contribution_order", {})
    assert {s["id"]: s["per_check"] for s in r["result"]["steps"]} == {
        "401k_to_match": 207.69, "hsa": 0.00, "roth_ira": 288.46, "extra_401k": 103.85}
    assert r["result"]["match_per_year"] == 2700.00


def test_espp_matches_example_4(toolbox):
    r = toolbox.run("espp", {})
    assert r["result"]["per_check"] == 346.15 and r["result"]["built_in_gain_per_period"] == 794.12


def test_espp_shows_the_example_rate_when_not_enrolled(toolbox):
    r = toolbox.run("espp", {"espp_percent": 0})
    assert r["result"]["per_check"] == 0.00 and r["example"]["built_in_gain_per_period"] == 794.12


def test_loans_match_example_5(toolbox):
    r = toolbox.run("loan_vs_invest", {})
    assert r["status"] == "ok" and r["calculator"] == "loan_vs_invest"
    assert r["result"]["min_payment_per_check_total"] == 119.58
    assert r["result"]["match_return_percent"] == 50


def test_search_documents_returns_cited_pages(toolbox):
    hits = toolbox.run("search_documents", {"query": "401(k) match"})
    assert hits and all(h["cite"].startswith("[") for h in hits)


# ---- what-ifs ----

def test_what_if_is_flagged_and_not_saved(profile, store_db):
    toolbox = not_enrolled(profile, store_db)
    r = toolbox.run("paycheck", {"retirement_401k_percent": 10})
    assert r["what_if"] == {"retirement_401k_percent": 10}
    assert r["result"]["net_pay"] != 2417.36
    assert toolbox.run("paycheck", {})["result"]["net_pay"] == 2417.36
    assert profile["retirement_401k_percent"] == 6


def test_percent_what_if_wins_over_a_saved_dollar_amount(store_db, profile):
    """The app saves the 401(k) in dollars, and dollars win over a percent in build_plan."""
    tools = ToolBox({**profile, "retirement_401k_per_year": 1000}, store_db)
    r = tools.run("paycheck", {"retirement_401k_percent": 10})
    assert r["result"]["retirement_401k"]["percent_of_pay"] == 10


def test_what_if_plan_choice(toolbox):
    r = toolbox.run("paycheck", {"health_plan": "HDHP with HSA"})
    assert r["status"] == "ok" and r["result"]["deductions"]["medical"] != 62.00


def test_unknown_plan_name_is_refused(toolbox):
    """Review Focus 1: build_plan would quietly fall back to another plan."""
    with pytest.raises(ToolError, match="HDHP with HSA"):
        toolbox.run("paycheck", {"health_plan": "HDHP"})


@pytest.mark.parametrize("name,args", [
    ("paycheck", {"retirement_401k_percent": -5}),
    ("paycheck", {"salary": 100000}),
    ("benefits_cost", {"coverage": "everyone"}),
    ("no_such_tool", {}),
])
def test_bad_arguments_are_refused(toolbox, name, args):
    """Review Focus 2."""
    with pytest.raises(ToolError):
        toolbox.run(name, args)


def test_espp_over_the_plan_cap_is_not_ok(toolbox):
    try:
        r = toolbox.run("espp", {"espp_percent": 150})
    except ToolError:
        return
    assert r["status"] == "error"


def test_override_of_unanswered_quiz_is_refused(store_db, profile):
    """A what-if can't slip in a value the person never gave."""
    tools = ToolBox({**profile, "coverage": None}, store_db)
    with pytest.raises(ToolError, match="coverage"):
        tools.run("benefits_cost", {"coverage": "family"})


# ---- ask, don't guess ----

def test_missing_salary_blocks(tmp_path, profile):
    db = tmp_path / "s.sqlite"
    build_store([SAMPLES / "benefits_guide.pdf"], db)
    r = ToolBox(profile, db).run("paycheck", {})
    assert r["status"] == "blocked" and "result" not in r
    salary = next(m for m in r["missing"] if m["name"] == "offer.annual_salary")
    assert salary["reason"] == "not_found"


def test_unconfirmed_blocks(tmp_path, profile):
    db = tmp_path / "s.sqlite"
    build_store([SAMPLES / "offer_letter.pdf", SAMPLES / "benefits_guide.pdf"], db, confirm=False)
    r = ToolBox(profile, db).run("paycheck", {})
    assert r["status"] == "blocked"
    assert any(m["reason"] == "unconfirmed" and m["name"] == "offer.annual_salary" for m in r["missing"])


def test_conflicting_documents_block(tmp_path, profile):
    """Review Focus 3: two confirmed documents disagree; the tool never picks one."""
    import shutil
    import store
    other = tmp_path / "other_offer.pdf"
    shutil.copy(SAMPLES / "offer_letter.pdf", other)
    db = tmp_path / "s.sqlite"
    build_store([SAMPLES / "offer_letter.pdf", other, SAMPLES / "benefits_guide.pdf"], db)
    store.confirm_field("other_offer.pdf:offer.annual_salary", 80000, db_path=db)
    r = ToolBox(profile, db).run("paycheck", {})
    assert r["status"] == "blocked"
    assert any(m["reason"] == "conflict" and m["name"] == "offer.annual_salary" for m in r["missing"])


def test_build_store_skips_an_unreadable_file(tmp_path):
    broken = tmp_path / "broken.pdf"
    broken.write_bytes(b"not a pdf")
    problems = build_store([broken, SAMPLES / "benefits_guide.pdf"], tmp_path / "s.sqlite")
    assert len(problems) == 1 and "broken.pdf" in problems[0]


# ---- what the model sees ----

def test_for_model_drops_args_and_labels_missing(store_db, tmp_path, profile):
    ok = ToolBox.for_model(not_enrolled(profile, store_db).run("paycheck", {}))
    assert "args" not in ok and ok["result"]["net_pay"] == 2417.36
    db = tmp_path / "s.sqlite"
    build_store([SAMPLES / "benefits_guide.pdf"], db)
    blocked = ToolBox.for_model(ToolBox(profile, db).run("paycheck", {}))
    assert {"name": "offer.annual_salary", "reason": "not_found", "label": "your salary"}.items() <= \
        next(m for m in blocked["missing"] if m["name"] == "offer.annual_salary").items()


def test_definitions_are_stable(toolbox):
    names = [d["name"] for d in toolbox.definitions()]
    assert names == ["search_documents", "paycheck", "benefits_cost", "contribution_order", "espp", "loan_vs_invest",
                     "offer_compare"]
    assert toolbox.definitions() == toolbox.definitions()
    for d in toolbox.definitions()[1:]:
        assert d["input_schema"]["additionalProperties"] is False


# ---- final review fixes: a what-if never comes back "ok" with a figure it didn't change ----

def test_espp_what_if_over_the_cap_in_paycheck_is_refused(profile, store_db):
    """The plan caps the stock purchase at 15%; build_plan would drop the line and say ok."""
    with pytest.raises(ToolError, match="15"):
        not_enrolled(profile, store_db).run("paycheck", {"espp_percent": 20})


def test_hsa_what_if_on_a_plan_without_an_hsa_is_refused(profile, store_db):
    with pytest.raises(ToolError, match="HDHP with HSA"):
        not_enrolled(profile, store_db).run("paycheck", {"hsa_per_year": 2000})


def test_hsa_held_to_the_limit_says_so(profile, store_db):
    r = not_enrolled(profile, store_db).run("paycheck", {"health_plan": "HDHP with HSA", "hsa_per_year": 20000})
    assert r["status"] == "ok" and r["hsa"]["held_to_the_room"] is True


def test_both_401k_amounts_at_once_is_refused(toolbox):
    with pytest.raises(ToolError, match="one"):
        toolbox.run("paycheck", {"retirement_401k_percent": 10, "retirement_401k_per_year": 5000})


def test_what_if_comes_with_the_difference(profile, store_db):
    """team-13: "how much will going to 8% reduce my paycheck?" The tool gives the change, so the
    model never subtracts two figures itself."""
    tools = not_enrolled(profile, store_db)
    before, after = tools.run("paycheck", {})["result"], tools.run("paycheck", {"retirement_401k_percent": 8})
    changes = after["changes"]
    assert changes["deductions.401k_traditional"] == {"before": 207.69, "after": 276.92, "change": 69.23}
    assert changes["net_pay"]["before"] == before["net_pay"] == 2417.36
    assert changes["net_pay"]["after"] == after["result"]["net_pay"]
    assert changes["net_pay"]["change"] < 0
    assert "gross_pay" not in changes                      # unchanged figures are left out


@pytest.mark.parametrize("args", [{"query": "pay", "k": "five"}, {"query": "pay", "k": 50}, {"query": "pay", "doc": 3}])
def test_bad_search_arguments_are_refused(toolbox, args):
    with pytest.raises(ToolError):
        toolbox.run("search_documents", args)


# ---- offer_compare: offers as the person describes them ----

SF = {"name": "Notion", "annual_salary": 150000, "state": "CA", "city": "San Francisco",
      "rsu_per_year": 75000, "sign_on_bonus": 25000}
ARVADA = {"name": "Arvada job", "annual_salary": 100000, "state": "CO", "city": "Arvada",
          "employer_401k_per_year": 50000}


def test_offer_compare_takes_the_persons_numbers(toolbox):
    r = toolbox.run("offer_compare", {"offers": [SF, ARVADA]})
    assert r["status"] == "ok" and r["calculator"] == "offer_compare"
    assert r["source"] == "as the person described them"
    offers = {o["name"]: o for o in r["result"]["offers"]}
    assert offers["Notion"]["first_year_total"] == 250000.00 and offers["Notion"]["take_home"] is None
    assert offers["Arvada job"]["take_home"]["net_pay_per_check"] > 0


def test_offer_compare_waits_for_filing_status(store_db, profile):
    r = ToolBox({**profile, "filing_status": None}, store_db).run("offer_compare", {"offers": [ARVADA]})
    assert r["status"] == "blocked" and r["missing"] == [{"reason": "quiz", "name": "filing_status"}]


@pytest.mark.parametrize("args", [{}, {"offers": []}, {"offers": [{"name": "x"}]},
                                  {"offers": [{**ARVADA, "annual_salary": -5}]}, {"offers": [{**ARVADA, "bonus": 1}]}])
def test_offer_compare_refuses_incomplete_offers(toolbox, args):
    with pytest.raises(ToolError):
        toolbox.run("offer_compare", args)
