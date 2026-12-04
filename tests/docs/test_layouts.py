"""Layouts real documents use and the samples do not, as real PDFs: justified text, numbered
clauses, and two columns of text side by side. Each PDF is made here (made-up text) and read
through the same path an upload takes, so this also covers how pypdf lays the text out.
"""
import pytest
from reportlab.lib.enums import TA_JUSTIFY
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import BaseDocTemplate, Frame, FrameBreak, PageTemplate, Paragraph, SimpleDocTemplate, Spacer

from extract import gutter, paragraphs
from parse import parse_pdf
from store import get_fields, ingest_file

BODY = getSampleStyleSheet()["BodyText"]
JUSTIFIED = ParagraphStyle("justified", parent=BODY, alignment=TA_JUSTIFY)
CLAUSE = ParagraphStyle("clause", parent=JUSTIFIED, leftIndent=0.6 * inch, bulletIndent=0)

AGREEMENT = [
    ("", "EMPLOYMENT AGREEMENT"),
    ("", "This Employment Agreement is made between Northwind Traders (the Company) and the employee named in "
         "the signature block below, and it sets out the terms on which the Company employs you from your first day."),
    ("1.", "Position. You will work as an Analyst, reporting to the head of the finance group, and you will carry out "
           "the duties that the Company reasonably assigns to someone in that position from time to time."),
    ("2.", "Compensation. The Company will pay you an annual base salary of $90,000, paid biweekly on the regular "
           "payroll schedule and less the taxes and other amounts that the law requires the Company to withhold."),
    ("3.", "Start. Your first day of employment will be January 12, 2026, and your employment is at will, which "
           "means that either you or the Company may end it at any time, with or without a stated reason."),
]

LEFT = [
    "Saving for later",
    "The 401(k) plan is open to you from your first day at the company, and you choose how much of each paycheck "
    "goes into it. The company matches 50% of your pre-tax and Roth 401(k) deferrals, up to $6,000 (in 2026). "
    "The match is yours right away.",
    "You can change what you put in at any time during the year, and the change takes effect on the next paycheck.",
]
RIGHT = [
    "Owning a piece of the company",
    "Through the employee stock purchase plan (ESPP) you buy company shares at a 10% discount, with money taken "
    "from each paycheck. There are six-month offering periods, and you may put in up to 15% of your pay.",
    "We also match 100% of your donations to charity, up to $10,000 a year.",
    "Open enrollment has a deadline: the deadline is November 20, 2026.",
]


@pytest.fixture(scope="module")
def folder(tmp_path_factory):
    return tmp_path_factory.mktemp("layouts")


@pytest.fixture(scope="module")
def agreement(folder):
    path = folder / "agreement.pdf"
    story = [Paragraph(text, CLAUSE if label else JUSTIFIED, bulletText=label or None) for label, text in AGREEMENT]
    SimpleDocTemplate(str(path), pagesize=letter).build(story)
    return path


@pytest.fixture(scope="module")
def two_columns(folder):
    path = folder / "benefits.pdf"
    width, height = letter
    column = (width - 1.5 * inch) / 2
    frames = [Frame(0.5 * inch, 0.75 * inch, column, height - 2.5 * inch, id="left"),
              Frame(1.0 * inch + column, 0.75 * inch, column, height - 2.5 * inch, id="right")]

    def title(canvas, _doc):
        canvas.setFont("Helvetica-Bold", 16)
        canvas.drawString(0.5 * inch, height - inch, "Benefits guide: your benefits at a glance for the 2026 plan year")

    doc = BaseDocTemplate(str(path), pagesize=letter)
    doc.addPageTemplates(PageTemplate(id="two", frames=frames, onPage=title))
    block = lambda texts: [item for text in texts for item in (Paragraph(text, BODY), Spacer(1, 8))]
    doc.build(block(LEFT) + [FrameBreak()] + block(RIGHT))
    return path


def test_a_justified_agreement_with_numbered_clauses(agreement, folder):
    (page,) = parse_pdf(agreement)
    assert "  " in page.text                  # the gaps justified text leaves, which used to read as table rows
    assert any("annual base salary of $90,000, paid biweekly" in para for para in paragraphs(page))
    ingest_file(agreement, db_path=folder / "agreement.sqlite")
    assert {f["name"]: f["value"] for f in get_fields(db_path=folder / "agreement.sqlite")} == {
        "offer.annual_salary": 90000, "offer.pay_frequency": "biweekly", "offer.start_date": "2026-01-12"}


def test_two_columns_of_text_side_by_side(two_columns, folder):
    (page,) = parse_pdf(two_columns)
    assert gutter(page.text) is not None
    read = paragraphs(page)
    assert any("matches 50% of your pre-tax and Roth 401(k) deferrals, up to $6,000 (in 2026)" in para for para in read)
    assert any("buy company shares at a 10% discount, with money taken from each paycheck" in para for para in read)
    ingest_file(two_columns, db_path=folder / "benefits.sqlite")
    assert {f["name"]: f["value"] for f in get_fields(db_path=folder / "benefits.sqlite")} == {
        "retirement.match_tiers": [{"match_percent": 50, "up_to_percent_of_pay": None, "max_match_per_year": 6000}],
        "espp.discount_percent": 10, "espp.offering_period_months": 6, "espp.max_contribution_percent": 15,
        "enrollment.deadline": "2026-11-20",
    }
