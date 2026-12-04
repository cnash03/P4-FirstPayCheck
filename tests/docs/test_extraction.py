"""Extraction: ingesting the synthetic samples stores every field in their answer files,
with the same value, unit and page, and each field's page holds its source text.

The samples are ingested into a temporary store, the same path python docs/ingest.py takes,
so the test checks what the engine and app will read, not only extract.py on its own.
"""
import json
import re
from pathlib import Path

import pytest

from cite import check_citations, cite
from store import get_fields, get_page, ingest_file

SAMPLES = Path(__file__).resolve().parents[2] / "samples"
DOCS = ["offer_letter", "benefits_guide", "pay_stub", "pay_stub_payroll"]
COMPARED = ["value", "unit", "plan", "coverage_tier", "doc", "page"]


def norm(text):
    return re.sub(r"\s+", " ", text)


@pytest.fixture(scope="module")
def db(tmp_path_factory):
    path = tmp_path_factory.mktemp("store") / "test.sqlite"
    for name in DOCS:
        ingest_file(SAMPLES / f"{name}.pdf", db_path=path)
    return path


@pytest.fixture(params=DOCS)
def sample(request, db):
    spec = json.loads((SAMPLES / "answers" / f"{request.param}.json").read_text())
    expected = {f["id"]: f for f in spec["fields"]}
    stored = {f["id"]: f for f in get_fields(doc=f"{request.param}.pdf", db_path=db)}
    return expected, stored


def test_every_answer_field_is_extracted(sample):
    expected, stored = sample
    assert sorted(set(expected) - set(stored)) == []


def test_nothing_extracted_beyond_the_answers(sample):
    expected, stored = sample
    assert sorted(set(stored) - set(expected)) == []


def test_values_match_the_answer_file(sample):
    expected, stored = sample
    wrong = {i: {k: (stored[i].get(k), f.get(k)) for k in COMPARED if stored[i].get(k) != f.get(k)}
             for i, f in expected.items() if i in stored}
    assert {i: d for i, d in wrong.items() if d} == {}


def test_every_field_starts_unconfirmed(sample):
    _, stored = sample
    assert [i for i, f in stored.items() if f["status"] != "unconfirmed"] == []


def test_every_field_cites_a_stored_page(sample, db):
    _, stored = sample
    problems = [p for f in stored.values() for p in check_citations(cite(f["doc"], f["page"]), db_path=db)]
    assert problems == []


def test_cited_page_holds_the_source_text(sample, db):
    """The page a field links to is the page the user will see; its value must be on it."""
    expected, _ = sample
    lost = [i for i, f in expected.items()
            if norm(f["source_text"]) not in norm(get_page(f["doc"], f["page"], db) or "")]
    assert lost == []


# ---- A match with no percent cap ("up to the IRS limit") reads as a tier with a null top ----

@pytest.mark.parametrize("sentence,percent", [
    ("The company matches 50% of all your contributions, up to the IRS limit.", 50),
    ("50% match on all contributions up to IRS limit.", 50),
    ("Company match: 50% of every dollar you contribute, up to the IRS annual deferral limit.", 50),
    ("We match 100% of your contributions up to the annual 401(k) contribution limit.", 100),
    ("The company will match 50 cents on the dollar up to the annual IRS contribution limit.", 50),
])
def test_match_up_to_the_irs_limit(sentence, percent):
    from extract import match_tiers
    assert match_tiers(sentence) == [{"match_percent": percent, "up_to_percent_of_pay": None}]


def test_a_percent_capped_match_is_still_read_as_before():
    from extract import match_tiers
    assert match_tiers("The company matches 50% of the first 6% of pay you contribute.") == [
        {"match_percent": 50, "up_to_percent_of_pay": 6}]
    assert match_tiers("We match dollar-for-dollar up to 4% of pay, within IRS limits.") == [
        {"match_percent": 100, "up_to_percent_of_pay": 4}]
    assert match_tiers("Contributions are subject to the IRS annual limit.") is None


@pytest.mark.parametrize("sentence,percent,share", [
    ("The company matches 100% of your contributions, up to 50% of the IRS limit.", 100, 50),
    ("50% match on all contributions up to 50% of the IRS annual deferral limit.", 50, 50),
    ("We match 50 cents on the dollar up to 75% of the annual IRS contribution limit.", 50, 75),
    ("Contributions are matched dollar-for-dollar up to 50% of the IRS limit.", 100, 50),
])
def test_match_up_to_a_share_of_the_irs_limit(sentence, percent, share):
    """The percent after "up to" is a share of the IRS limit here, not a percent of pay."""
    from extract import match_tiers
    assert match_tiers(sentence) == [
        {"match_percent": percent, "up_to_percent_of_pay": None, "up_to_percent_of_irs_limit": share}]


# ---- Layouts real documents have and the samples do not. All of this text is made up. ----

def fields_of(text, kind=None):
    from extract import extract_fields
    from parse import Page
    return {f["name"]: f["value"] for f in extract_fields("made_up.pdf", [Page(1, text)], kind=kind)}


def paras(text):
    from extract import paragraphs
    from parse import Page
    return paragraphs(Page(1, text))


JUSTIFIED = (
    "We  are  pleased  to  offer  you  the  position  of  Analyst  at  Northwind.  Your  annual  base\n"
    "salary  will  be  $90,000,   paid  biweekly.  Your  first  day  of  employment  will  be  January\n"
    "12, 2026. Please accept this offer by signing below.\n"
)


def test_justified_text_is_read_as_sentences():
    """Justified text spreads its words two or three spaces apart. That is not a table."""
    assert paras(JUSTIFIED) == [
        "We are pleased to offer you the position of Analyst at Northwind. Your annual base salary will be "
        "$90,000, paid biweekly. Your first day of employment will be January 12, 2026. "
        "Please accept this offer by signing below."]
    assert fields_of(JUSTIFIED) == {
        "offer.annual_salary": 90000, "offer.pay_frequency": "biweekly", "offer.start_date": "2026-01-12"}


def test_a_numbered_clause_is_a_sentence_not_a_row():
    clause = ("2.        Compensation.  The  Company  will  pay  you  an  annual  base  salary  of  $90,000,\n"
              "paid semimonthly.\n\n"
              "(a)       Your first day of employment will be January 12, 2026. We are pleased to offer this.\n")
    assert paras(clause)[0].startswith("2. Compensation. The Company will pay you an annual base salary of $90,000")
    assert fields_of(clause) == {
        "offer.annual_salary": 90000, "offer.pay_frequency": "semimonthly", "offer.start_date": "2026-01-12"}


def side_by_side(left, right, at=48):
    """Two columns of text as layout mode gives them: the right one starting at the same character on every line."""
    rows = max(len(left), len(right))
    left, right = left + [""] * (rows - len(left)), right + [""] * (rows - len(right))
    return "\n".join(f"{a:<{at}}{b}".rstrip() for a, b in zip(left, right)) + "\n"


LEFT = ["Your benefits guide: saving for later.", "",
        "The 401(k) plan is open to you from your",
        "first day. The company matches 50% of your",
        "contributions, up to the IRS limit. The",
        "match vests right away.", "",
        "You choose how your savings are invested."]
RIGHT = ["Owning a piece of the company.", "",
         "Through the employee stock purchase plan",
         "(ESPP) you buy shares at a 10% discount.",
         "There are six-month offering periods, and",
         "you may put in up to 15% of your pay.", "",
         "Open enrollment has a deadline: the deadline", "is November 20, 2026."]


def test_two_columns_are_read_one_after_the_other():
    from extract import gutter
    page = "Benefits at a glance for new employees, the 2026 plan year\n\n" + side_by_side(LEFT, RIGHT)
    assert gutter(page) == 48
    assert paras(page) == [
        "Benefits at a glance for new employees, the 2026 plan year",
        "Your benefits guide: saving for later.",
        "The 401(k) plan is open to you from your first day. The company matches 50% of your contributions, "
        "up to the IRS limit. The match vests right away.",
        "You choose how your savings are invested.",
        "Owning a piece of the company.",
        "Through the employee stock purchase plan (ESPP) you buy shares at a 10% discount. There are six-month "
        "offering periods, and you may put in up to 15% of your pay.",
        "Open enrollment has a deadline: the deadline is November 20, 2026.",
    ]
    assert fields_of(page) == {
        "retirement.match_tiers": [{"match_percent": 50, "up_to_percent_of_pay": None}],
        "espp.discount_percent": 10, "espp.offering_period_months": 6, "espp.max_contribution_percent": 15,
        "enrollment.deadline": "2026-11-20",
    }


def test_a_paragraph_as_wide_as_the_page_stays_whole_above_two_columns():
    wide = ("This guide describes the benefits offered to every full-time employee for the plan year, and it\n"
            "replaces any earlier guide you were given.\n\n")
    assert paras(wide + side_by_side(LEFT, RIGHT))[0] == (
        "This guide describes the benefits offered to every full-time employee for the plan year, and it "
        "replaces any earlier guide you were given.")


@pytest.mark.parametrize("line", [
    "Employee only            $62.00      $38.00      $18.00",       # cells in columns
    "Per paycheck (biweekly)      Summit PPO      Ridge HMO      Peak HDHP",
    "Benefits overview                                   Page 3 of 14",   # a footer: two things side by side
    "Total  $500.00",                                                # a tight row of short cells
])
def test_a_table_row_is_still_a_table_row(line):
    from extract import table_rows
    from parse import Page
    assert paras(line + "\n") == [] and len(table_rows(Page(1, line))[0]) >= 2


def test_a_table_is_not_taken_for_two_columns_of_text():
    from extract import gutter
    table = "\n".join(f"{label:<44}{a:<12}{b:<12}{c}" for label, a, b, c in [
        ("Per paycheck (biweekly)", "Summit PPO", "Ridge HMO", "Peak HDHP"),
        ("Employee only, medical premium", "$62.00", "$38.00", "$18.00"),
        ("Employee and spouse, medical premium", "$140.00", "$96.00", "$52.00"),
        ("Deductible for employee only coverage", "$500", "$1,000", "$1,600"),
        ("Out-of-pocket maximum, employee only", "$3,000", "$4,000", "$4,500"),
        ("Coinsurance you pay after the deductible", "20%", "20%", "10%"),
    ])
    two_cells = "\n".join(f"{label:<40}{value}" for label, value in [
        ("Regular pay for this period", "$3,461.54"), ("Federal income tax withheld", "$412.00"),
        ("Social Security tax withheld", "$214.62"), ("Medicare tax withheld", "$50.19"),
        ("Colorado income tax withheld", "$130.00"), ("Net pay for this period", "$2,446.18")])
    assert gutter(table) is None and gutter(two_cells) is None
    assert paras(table) == [] and paras(two_cells) == []


def test_a_cue_that_wraps_or_is_spread_out_still_counts():
    from extract import kind_of, kind_scores
    from parse import Page
    pages = [Page(1, "We  are  pleased  to\noffer you a role. Your annual  base\nsalary is set out below.")]
    assert kind_scores(pages)["offer_letter"] == 2 and kind_of(pages) == "offer_letter"


@pytest.mark.parametrize("sentence,percent,dollars", [
    ("The company matches 50% of your pre-tax and Roth 401(k) deferrals, up to $6,000 (in 2026).", 50, 6000),
    ("We offer a 100% match on your contributions up to a maximum of $4,500 each year.", 100, 4500),
])
def test_match_capped_in_dollars(sentence, percent, dollars):
    """Read as the most the company adds in a year."""
    from extract import match_tiers
    assert match_tiers(sentence) == [
        {"match_percent": percent, "up_to_percent_of_pay": None, "max_match_per_year": dollars}]


@pytest.mark.parametrize("sentence", [
    "We match 100% of your donations to charity, up to $10,000 a year.",
    "The company matches your gifts dollar-for-dollar up to $10,000 a year.",
    "Volunteer for a nonprofit and we match 100% of the hours, up to $2,500.",
])
def test_a_charity_match_is_not_the_401k_match(sentence):
    from extract import match_tiers
    assert match_tiers(sentence) is None


def test_an_employment_agreement_is_read_as_an_offer():
    from extract import kind_of
    from parse import Page
    agreement = ("Employment Agreement\n\nThis employment agreement sets out your pay. You will be paid $90,000 per year, "
                 "on the company's regular payroll schedule. Any signing bonus is repaid at a premium if you leave early.")
    assert kind_of([Page(1, agreement)]) == "offer_letter"
    assert fields_of(agreement)["offer.annual_salary"] == 90000


TERMS_TABLE = (
    " Job title                  Analyst\n"
    " Work location              Denver\n"
    "                            Colorado office\n"
    "\n"
    "                            USD  90,000\n"
    "\n"
    " Annual base pay            Your annual base pay is paid on the regular payroll schedule for employees.\n"
    "                            You may also be eligible for a yearly bonus.\n"
    "\n"
    " Hiring bonus               USD  5,000\n"
)


def test_terms_set_out_as_a_table():
    """The label sits beside the middle of a tall cell, so the amount is two lines above it. The
    hiring bonus has a label of its own and is not the salary."""
    assert fields_of(TERMS_TABLE, "offer_letter")["offer.annual_salary"] == 90000
    same_line = " Base salary                $85,500.00\n Start date                 January 12, 2026\n"
    assert fields_of(same_line, "offer_letter")["offer.annual_salary"] == 85500
    assert "offer.annual_salary" not in fields_of(" Hiring bonus               USD 5,000\n Stock award                USD 40,000\n", "offer_letter")


def test_a_yearly_figure_about_something_else_is_not_a_salary():
    """An agreement quotes dollars a year for other things, such as an earnings threshold in a covenant."""
    clause = "This covenant applies only while earnings from the Company exceed $123,000 per year, as adjusted."
    assert "offer.annual_salary" not in fields_of(clause, "offer_letter")
    assert fields_of("You will be paid $90,000 per year.", "offer_letter")["offer.annual_salary"] == 90000


# ---- A stock award (RSUs): the value and the vesting schedule, as one record. Made-up text. ----

STOCK_PAGE = (
    "On-hire stock award\n\n"
    "Award amount              $60,000 USD, converted to shares on the award date\n\n"
    "Your award will vest over 3.5 years after your start date.\n\n"
    "The first 25% will be yours on the first vest date.\n\n"
    "Then          25% will vest annually thereafter, on the vest date.\n"
)


def test_a_stock_award_document():
    """3.5 years in four yearly parts of 25%: the first is 6 months in, though the page never says "6 months"."""
    from extract import kind_of
    from parse import Page
    assert kind_of([Page(1, STOCK_PAGE)]) == "stock_award"
    assert fields_of(STOCK_PAGE) == {
        "rsu.grant": {"grant_value": 60000, "vesting_years": 3.5, "vests_per_year": 1, "first_vest_months": 6}}


@pytest.mark.parametrize("schedule,expected", [
    ("The stock award of $48,000 vests quarterly: 6.25% each quarter over 4 years.",
     {"grant_value": 48000, "vesting_years": 4, "vests_per_year": 4, "first_vest_months": 3}),
    ("Your stock award is $40,000. 25% vests annually.",
     {"grant_value": 40000, "vesting_years": 4, "vests_per_year": 1, "first_vest_months": 12}),
    ("Your stock award is $40,000. 50% vests every six months, the first after 12 months.",
     {"grant_value": 40000, "vesting_years": 1.5, "vests_per_year": 2, "first_vest_months": 12}),
])
def test_stock_award_schedules(schedule, expected):
    assert fields_of(schedule, "stock_award") == {"rsu.grant": expected}


@pytest.mark.parametrize("unclear", [
    "Your stock award is $40,000. 50% vests annually after the first year and 25% vests annually after that.",   # uneven parts
    "Your stock award is $40,000. 30% vests annually.",                       # 30% does not divide the grant
    "Your stock award is $40,000. 25% vests annually over 2 years.",          # four yearly parts do not fit in two years
    "Your stock award is $40,000 and it vests over 4 years.",                 # no share, so no schedule
    "Stock awards vest 25% annually.",                                        # no value
])
def test_a_stock_award_that_is_not_clear_is_left_out(unclear):
    assert fields_of(unclear, "stock_award") == {}


def test_an_offer_letter_reads_its_stock_award_and_a_benefits_guide_does_not():
    offer = ("We are pleased to offer you the role. Your annual base salary will be $90,000, paid biweekly. "
             "You will also receive a signing bonus of $5,000.\n\n"
             "You will receive a stock award of $60,000.\n\n25% of it vests annually.")
    assert fields_of(offer) == {
        "offer.annual_salary": 90000, "offer.pay_frequency": "biweekly",
        "rsu.grant": {"grant_value": 60000, "vesting_years": 4, "vests_per_year": 1, "first_vest_months": 12}}
    guide = ("Benefits guide. Through the stock purchase plan you may buy up to $25,000 of stock a year. "
             "The 401(k) match vests 20% annually. Your deductible and premium are below.")
    assert "rsu.grant" not in fields_of(guide)
