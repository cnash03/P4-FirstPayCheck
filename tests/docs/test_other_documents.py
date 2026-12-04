"""Documents worded and laid out in ways the samples are not. All text here is made up.

The reader works by rules, so the question for each rule is whether it holds for wording it was
not written from. A case passes when the reader gives what a careful person would read, and
nothing else. Where the reader cannot tell, it must give nothing: a value the person has to
type in is a nuisance, a wrong value they confirm is a wrong plan. KNOWN_GAPS lists wording
the reader does not handle yet; each must still come back empty rather than wrong.
"""
import pytest

from extract import extract_fields
from parse import Page
from redact import redact_pages


def read(text, kind):
    return {f["name"]: f["value"] for f in extract_fields("made_up.pdf", [Page(1, text)], kind=kind)}


def grant(value, years, per_year, first):
    return {"grant_value": value, "vesting_years": years, "vests_per_year": per_year, "first_vest_months": first}


CASES = [
    # ---- a salary stated in a sentence ----
    ("starting salary, semi-monthly", "offer_letter", "Your starting salary will be $72,500 per year, paid semi-monthly.",
     {"offer.annual_salary": 72500, "offer.pay_frequency": "semimonthly"}),
    ("annualized base salary", "offer_letter", "You will earn an annualized base salary of $118,000.", {"offer.annual_salary": 118000}),
    ("USD instead of a dollar sign", "offer_letter", "Your gross annual salary is USD 88,000.", {"offer.annual_salary": 88000}),
    ("Salary: $N/year", "offer_letter", "Salary: $64,000/year", {"offer.annual_salary": 64000}),
    ("per period, then on an annual basis", "offer_letter", "You will be paid $3,400.00 bi-weekly, which equals $88,400 on an annual basis.",
     {"offer.annual_salary": 88400, "offer.pay_frequency": "biweekly"}),
    ("an hourly offer has no annual salary", "offer_letter", "Your base pay will be $41.50 per hour, paid weekly.", {"offer.pay_frequency": "weekly"}),
    ("a signing bonus in the same sentence", "offer_letter", "You will receive a signing bonus of $10,000, and your salary will be $70,000 per year.",
     {"offer.annual_salary": 70000}),
    ("a bonus named after the salary", "offer_letter", "On top of your salary you will receive a signing bonus of $10,000.", {}),
    ("a relocation payment", "offer_letter", "Your salary is competitive. In addition, a relocation payment of $8,000 will be paid.", {}),
    ("salary continuation insurance", "offer_letter", "The plan offers salary continuation of up to $50,000 if you are disabled.", {}),
    ("a yearly figure about something else", "offer_letter", "This covenant applies while earnings from the Company exceed $123,000 per year.", {}),
    # ---- terms set out as a table ----
    ("label and amount on one line", "offer_letter", " Sign-on Bonus        $15,000\n Base Salary          $92,000\n Target Bonus         10%\n",
     {"offer.annual_salary": 92000}),
    ("label above its amount", "offer_letter", "Annual Salary\n$85,000\n\nStart Date\nJanuary 12, 2026\n",
     {"offer.annual_salary": 85000, "offer.start_date": "2026-01-12"}),
    ("stacked, a bonus above the salary", "offer_letter", "Signing Bonus\n$10,000\nBase Salary\n$92,000\n", {"offer.annual_salary": 92000}),
    ("the label beside the middle of a tall cell", "offer_letter",
     " Work location              Denver\n\n                            USD  90,000\n\n"
     " Annual base pay            Your annual base pay is paid on the regular payroll schedule.\n"
     "                            You may also be eligible for a yearly bonus.\n\n Hiring bonus               USD  5,000\n",
     {"offer.annual_salary": 90000}),
    ("the salary is elsewhere, another label's amount is near", "offer_letter", "Base Salary\nSee your offer portal\nSigning Bonus\n$10,000\n", {}),
    ("an hourly rate in the cell", "offer_letter", " Base Pay Rate        $40.87 per hour\n", {}),
    ("a salary grade", "offer_letter", " Salary Grade         12\n Relocation           $8,000\n", {}),
    ("a salary range", "offer_letter", "Salary Band\n\n$60,000 - $90,000\n", {}),
    # ---- a stock award ----
    ("25% each year over four years", "stock_award", "The stock award of $48,000 vests 25% each year over four years.", {"rsu.grant": grant(48000, 4, 1, 12)}),
    ("four equal annual installments", "stock_award", "You will receive restricted stock units valued at $80,000, vesting in four equal annual installments.",
     {"rsu.grant": grant(80000, 4, 1, 12)}),
    ("a share price listed before the award's value", "stock_award",
     "Stock award summary\nFair market value per share: $412.50\nAward value: $60,000 in shares\n\n25% vests annually.", {"rsu.grant": grant(60000, 4, 1, 12)}),
    ("a signing bonus on the same line, in an offer", "offer_letter",
     "You will receive a signing bonus of $10,000 and a stock award of $60,000.\n\n25% of the stock award vests annually.", {"rsu.grant": grant(60000, 4, 1, 12)}),
    ("a year's wait, then quarterly: parts of different sizes", "stock_award",
     "Your RSU grant of $120,000 vests over 4 years: 25% after 12 months, then 6.25% quarterly.", {}),
    ("a number of units and no dollar value", "stock_award", "You will be granted 1,200 RSUs, 25% of which vest annually.", {}),
    ("two different amounts, neither marked as the award", "stock_award",
     "Stock award\nShares worth $60,000 were granted in May.\nShares worth $20,000 were granted in August.\n\n25% vests annually.", {}),
    # ---- the 401(k) match ----
    ("two tiers", "benefits_guide", "We match 100% of the first 3% of pay and 50% of the next 2%.",
     {"retirement.match_tiers": [{"match_percent": 100, "up_to_percent_of_pay": 3}, {"match_percent": 50, "up_to_percent_of_pay": 5}]}),
    ("a dollar cap", "benefits_guide", "The company matches 50% of your 401(k) contributions up to $4,000 per year.",
     {"retirement.match_tiers": [{"match_percent": 50, "up_to_percent_of_pay": None, "max_match_per_year": 4000}]}),
    ("an HSA match", "benefits_guide", "We match 100% of your HSA contributions up to $500 a year.", {}),
    ("an HSA match up to the IRS limit", "benefits_guide", "We match 50% of your HSA contributions up to the IRS limit.", {}),
    ("a student loan match", "benefits_guide", "We match 100% of your student loan payments up to $2,000 a year.", {}),
    ("a gym fee match", "benefits_guide", "We match 50% of your gym fees up to $300 a year.", {}),
]


@pytest.mark.parametrize("case,kind,text,expected", CASES, ids=[c[0] for c in CASES])
def test_reads_what_the_text_says_and_nothing_else(case, kind, text, expected):
    assert read(text, kind) == expected


# Wording the reader does not handle yet. Each gives nothing, so the value is typed in instead.
KNOWN_GAPS = [
    ("'Compensation:' with no pay word", "offer_letter", "Compensation: $95,000 annually, under our standard payroll practices."),
    ("a match given as 'half'", "benefits_guide", "The company matches half of your 401(k) contributions, up to 6% of your salary."),
    ("three columns of text side by side", None,
     "\n".join(f"{a:<34}{b:<34}{c}" for a, b, c in [
         ("Benefits guide: saving for later", "Owning part of the company", "Time away from work"),
         ("The 401(k) match is 50% of what", "You may buy shares at a 10%", "You earn fifteen days of paid"),
         ("you put in, up to the IRS limit", "discount through the ESPP in", "leave in your first year and"),
         ("and it is yours right away.", "six-month offering periods.", "twenty after five years."),
         ("You choose your investments.", "Shares can be sold at once.", "Unused days carry over."),
         ("Changes take effect next check.", "Enrollment opens in May.", "Ask your manager first.")])),
]


@pytest.mark.parametrize("case,kind,text", KNOWN_GAPS, ids=[c[0] for c in KNOWN_GAPS])
def test_a_known_gap_gives_nothing_rather_than_something_wrong(case, kind, text):
    assert read(text, kind) == {}


# ---- names, in the forms an agreement or a table of terms gives them ----

NAMES = [
    ('Name (the "Executive")', 'Jordan A. Rivera (the "Executive") agrees to the terms. Signed, Jordan Rivera', ["Jordan", "Rivera"]),
    ("a three-part name", 'This agreement is between Northwind and Mary Ann Lindqvist ("Employee"). Mary accepts.', ["Mary", "Lindqvist"]),
    ("a table of terms, no colon", " Employee Name          Riley Marchetti\n Job Title              Analyst\n\nRiley, welcome.", ["Riley", "Marchetti"]),
]


@pytest.mark.parametrize("case,text,gone", NAMES, ids=[c[0] for c in NAMES])
def test_a_name_is_removed(case, text, gone):
    out = " ".join(page.text for page in redact_pages([Page(1, text)])[0])
    assert [name for name in gone if name in out] == []


@pytest.mark.parametrize("text", [
    "EMPLOYMENT Agreement between the parties. This Agreement is binding.",      # no name: nothing is learned
    " Plan Name              Summit PPO\n Deductible             $500\n",          # a plan's name is not a person's
    " Name                   Summit PPO\n",
    'Northwind Traders, Inc. ("Company") employs you under this Agreement.',
])
def test_what_is_not_a_name_stays(text):
    assert redact_pages([Page(1, text)])[0][0].text == text
