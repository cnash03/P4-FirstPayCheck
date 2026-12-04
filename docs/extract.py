"""Pull plan details out of redacted pages: salary, pay frequency, premiums,
deductibles, the HSA money, the 401(k) match, the ESPP terms and more.

Rules only (regular expressions over paragraphs and table rows), so every
value comes with the page it was read from. A field the document does not
state is left out, never guessed: the engine and the agent treat a missing
field as unknown and ask the user.

    python docs/extract.py samples/benefits_guide.pdf   # print the fields as JSON
"""
import json
import re
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

SCHEMA_VERSION = "0.1"

# ---------- small parsers ----------

_MONTHS = "January|February|March|April|May|June|July|August|September|October|November|December"
DATE = rf"(?:(?:{_MONTHS})\.? \d{{1,2}},? \d{{4}}|\d{{1,2}}/\d{{1,2}}/\d{{4}}|\d{{4}}-\d{{2}}-\d{{2}})"
MONEY = r"\$\s?(\d[\d,]*(?:\.\d{2})?)"
WORD_NUMBERS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
                "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "eighteen": 18, "twenty-four": 24}


def to_date(text):
    """'February 3, 2027', '2/3/2027' or '2027-02-03' -> '2027-02-03'."""
    text = text.replace(".", "").replace(",", "")
    for fmt in ("%B %d %Y", "%m/%d/%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(text, fmt).date().isoformat()
        except ValueError:
            pass
    return None


def to_money(text):
    """'$1,500' -> 1500, '$62.00' -> 62.0 (whole dollars stay ints, matching the answer files)."""
    value = float(text.replace("$", "").replace(",", "").strip())
    return int(value) if value.is_integer() and "." not in text else value


def to_number(word):
    word = word.lower()
    return int(word) if word.isdigit() else WORD_NUMBERS.get(word)


def tier_of(text):
    """Map a coverage phrase to a schema tier, or None."""
    t = text.lower()
    if "spouse" in t or "partner" in t:
        return "employee_spouse"
    if "child" in t:
        return "employee_children"
    if "family" in t or "dependent" in t:
        return "family"
    if re.search(r"employee[- ]only|individual|single|self[- ]only|employee$", t):
        return "employee_only"
    return None


def plan_type_of(name):
    n = name.lower()
    for pattern, kind in [(r"hdhp|high[- ]deductible|hsa", "hdhp"), (r"\bppo\b", "ppo"),
                          (r"\bhmo\b", "hmo"), (r"\bepo\b", "epo")]:
        if re.search(pattern, n):
            return kind
    return None


NEGATION = re.compile(r"\b(?:no|not|does not|doesn't|do not|without|none)\b", re.I)
PER_CHECK = re.compile(r"biweekly|bi-weekly|per pay(?:check| period)?|each paycheck|per check|semi-?monthly", re.I)


# ---------- page text ----------

# Layout mode keeps the gaps a page has. Not every gap is a table's:
NARROW_GAP = re.compile(r"(?<=\S) {2,3}(?=\S)")   # justified text: a sentence's words, spread to fill the line
WIDE_GAP = re.compile(r"(?<=\S) {4,}(?=\S)")      # a table's columns, or the space between two columns of text
COLUMN_LINES = 5      # lines that must share a gutter before a page is read as two columns of text
COLUMN_WORDS = 4      # and the words a line averages on each side of it; table cells are shorter
SHORT_ROW_WORDS = 6   # a line with narrow gaps and fewer words than this is a tight table row


def is_row(line):
    """A table row (cells in columns), as opposed to a line of a sentence."""
    s = line.strip()
    cells = re.split(r" {4,}", s)
    if len(cells) > 1:
        # "(a)      The Company will pay you..." is a numbered clause or a bullet: a short label, then a sentence.
        label, rest = cells[0], cells[1:]
        return not (len(rest) == 1 and len(label.split()) <= 2 and len(rest[0].split()) > COLUMN_WORDS)
    return bool(NARROW_GAP.search(s)) and len(s.split()) < SHORT_ROW_WORDS


def gutter(text):
    """Where a second column of text starts (a character offset), or None for an ordinary page.

    Two columns of prose show as many lines with one wide gap that ends at the same offset,
    and several words on each side of it. A table's rows have more gaps and shorter cells.
    """
    lines = text.splitlines()
    starts = Counter(m.end() for line in lines for m in WIDE_GAP.finditer(line))
    for offset, count in starts.most_common(3):
        if count < COLUMN_LINES:
            break
        split = [line for line in lines if any(m.end() == offset for m in WIDE_GAP.finditer(line))]
        one_gap = [line for line in split if len(WIDE_GAP.findall(line)) == 1]
        words = lambda part: sum(len(part(line).split()) for line in split) / len(split)
        if len(one_gap) >= COLUMN_LINES and 5 * len(one_gap) >= 4 * len(split) \
                and words(lambda line: line[:offset]) >= COLUMN_WORDS and words(lambda line: line[offset:]) >= COLUMN_WORDS:
            return offset
    return None


def text_columns(text):
    """The page's text in reading order: where two columns sit side by side, the left one, then the right."""
    at = gutter(text)
    if at is None:
        return [text]
    chunks, left, right, across = [], [], [], []

    def flush():
        for lines in (across, left, right):
            if any(lines):
                chunks.append("\n".join(lines))
            lines.clear()

    for line in text.splitlines():
        crosses = len(line) > at and line[at - 1] != " "     # a heading or a paragraph as wide as the page
        if crosses or (across and line.strip() and len(line) <= at):   # ...and that paragraph's short last line
            if left or right:
                flush()
            across.append(line)
        else:
            if across:
                flush()
            left.append(line[:at].rstrip())
            right.append(line[at:].strip())
    flush()
    return chunks


def paragraphs(page):
    """The page's paragraphs, each on one line (layout mode wraps them).

    Table rows are left to table_rows(). Three things have gaps and are still sentences:
    justified text, a numbered clause or bullet, and two columns of text side by side.
    """
    out = []
    for chunk in text_columns(page.text):
        for block in re.split(r"\n\s*\n", chunk):
            para = re.sub(r"\s+", " ", " ".join(line for line in block.splitlines() if not is_row(line))).strip()
            if para:
                out.append(para)
    return out


def table_rows(page):
    """Rows of the page's tables as lists of cells (columns are 2+ spaces apart)."""
    return [re.split(r"\s{2,}", line.strip()) for line in page.text.splitlines()
            if re.search(r"\S {2,}\S", line.strip())]


def sentences(para):
    return re.split(r"(?<=[.;])\s+(?=[A-Z])", para)


# ---------- records ----------

class Fields:
    """Collects records for one document; the first value found for an id wins."""

    def __init__(self, doc):
        self.doc, self.records = doc, {}

    def add(self, name, value, unit, page, source_text, plan=None, tier=None):
        fid = ":".join([self.doc, name] + [x for x in (plan, tier) if x])
        if value is None or fid in self.records:
            return
        rec = {"id": fid, "name": name, "value": value, "unit": unit}
        if plan:
            rec["plan"] = plan
        if tier:
            rec["coverage_tier"] = tier
        rec.update(doc=self.doc, page=page, source_text=source_text.strip(), status="unconfirmed")
        self.records[fid] = rec


# ---------- what kind of document ----------

KIND_CUES = {
    "offer_letter": r"offer of employment|pleased to offer|annual base salary|accept this offer|employment agreement",
    "pay_stub": r"earnings statement|pay stub|net pay|year to date|pay period",
    "benefits_guide": r"benefits guide|deductible|out-of-pocket|premium|open enrollment|401\(k\)",
    # Last, so an offer letter that also describes a stock award stays an offer letter on a tie.
    "stock_award": r"stock award|restricted stock|\brsus?\b",
}


def kind_scores(pages):
    """How often each kind's cues appear. A cue may wrap onto the next line or be spread across one."""
    text = re.sub(r"\s+", " ", " ".join(p.text for p in pages)).lower()
    return {k: len(re.findall(cue, text)) for k, cue in KIND_CUES.items()}


def kind_of(pages):
    """'offer_letter', 'pay_stub', 'benefits_guide' or 'stock_award', by which cues appear most."""
    scores = kind_scores(pages)
    best = max(scores, key=scores.get)
    return best if scores[best] else None


# ---------- offer letter ----------

AMOUNT_CELL = re.compile(r"(?:USD|\$)\s*(\d[\d,]*(?:\.\d{2})?)|(\d[\d,]*(?:\.\d{2})?)\s*USD")
SALARY_LABEL = re.compile(r"\b(?:base (?:salary|pay)|annual (?:salary|pay)|salary)\b", re.I)
# "salary" followed by one of these is about something else: salary continuation insurance, a pay band.
# And an amount that comes after another kind of pay is named (a signing bonus, a stock award)
# belongs to that.
SALARY_AMOUNT = re.compile(r"\bsalary\b(?!\s+(?:continuation|range|band|grade|reduction|deferral))"
                           r"(?:(?!bonus|award|stock|relocat|allowance|stipend|commission)[^$.]){0,60}?"
                           r"(?:\$\s?|\bUSD\s?)(\d[\d,]*(?:\.\d{2})?)", re.I)
PAY_WORD = re.compile(r"\b(?:salary|base pay|wages?|paid|pay)\b", re.I)
LABEL_WORDS = 5     # a table's label is a few words; a longer run is a sentence
TERMS_REACH = 3     # lines between a label and its amount, when the label sits beside the middle of a tall cell
COLUMN_SLACK = 2    # characters a cell may start left of its column


def offer_terms(page, out):
    """An offer's terms set out as a table. Three layouts, tried in this order:

    one line      the label, then the amount in the next column
    stacked       the label, and the amount alone on the next line
    a tall cell   the label beside the middle of its cell, so the amount, alone in the value
                  column, is a line or two above or below, with only that column in between

    The amount is always a cell of its own, with "$" or "USD". One that sits under or beside
    another label is that label's and is not taken.
    """
    lines = page.text.splitlines()
    rows = [[(m.start(), m.group(0)) for m in re.finditer(r"\S+(?: {1,3}\S+)*", line)] for line in lines]   # cells, 4+ spaces apart
    alone = lambda j: rows[j][0] if len(rows[j]) == 1 and AMOUNT_CELL.fullmatch(rows[j][0][1]) else None
    for i, row in enumerate(rows):
        if not row or len(row[0][1].split()) > LABEL_WORDS or not SALARY_LABEL.search(row[0][1]):
            continue
        found = next((cell for _, cell in row[1:] if AMOUNT_CELL.fullmatch(cell)), None)
        if found is None:
            below = next((j for j in range(i + 1, len(rows)) if rows[j]), None)
            if below is not None and alone(below):
                found = alone(below)[1]
        if found is None and len(row) > 1:
            column = row[1][0] - COLUMN_SLACK                        # where the value column starts
            in_column = lambda j: not rows[j] or rows[j][0][0] >= column
            near = [j for distance in range(1, TERMS_REACH + 1) for j in (i + distance, i - distance)
                    if 0 <= j < len(rows) and alone(j) and alone(j)[0] >= column
                    and all(in_column(k) for k in range(min(i, j) + 1, max(i, j)))]
            if near:
                found = alone(near[0])[1]
        if found:
            m = AMOUNT_CELL.fullmatch(found)
            out.add("offer.annual_salary", to_money(m.group(1) or m.group(2)), "usd_per_year", page.page, found)
            return


# How often the parts of a grant vest, as vesting dates a year. "semi-annually" is tried before "annually".
VEST_RATES = [(r"semi-?annual|twice a year|every (?:6|six) months", 2),
              (r"quarterly|(?:each|every) quarter|every (?:3|three) months", 4),
              (r"monthly|(?:each|every) month", 12),
              (r"annual|yearly|(?:each|every|per) year|every (?:12|twelve) months", 1)]
_STOCK_NAME = r"(?:stock award|restricted stock(?: units?)?|RSUs?|stock units?)"
STOCK_WORDS = re.compile(r"\bshares?\b|\bstock\b|\baward|\bgrant", re.I)
PER_SHARE = re.compile(r"per share|/ ?share|\ba share\b|share price|price per|fair market|\bFMV\b|closing price|strike|exercise price", re.I)
# The amount a line gives as the award's own, in the wordings that leave no doubt.
AWARD_AMOUNT = [
    re.compile(rf"{_STOCK_NAME}(?:\s+(?:grant|award))?\s+(?:(?:of|worth|valued at|totaling|equal to|in the amount of|"
               rf"with an? (?:total )?value of)\s+)?{MONEY}", re.I),                                 # a stock award of $60,000
    re.compile(rf"(?:award|grant)\w*\s+(?:value|amount)\W{{0,5}}{MONEY}|\bvalued at\s+{MONEY}", re.I),  # Award value: $60,000
    re.compile(rf"{MONEY}\s+(?:USD\s+)?(?:(?:in|of|worth of)\s+)?(?:company\s+)?(?:{_STOCK_NAME}|stock\b|shares\b)", re.I),  # $60,000 in RSUs
]
_COUNT = r"\d+(?:\.\d+)?|" + "|".join(WORD_NUMBERS)


def _count(text):
    """'3.5' -> 3.5, 'six' -> 6, '4' -> 4."""
    value = to_number(text) if text.lower() in WORD_NUMBERS else float(text)
    return int(value) if float(value).is_integer() else value


def award_amount(pages, named):
    """(the award's value, the text it was read from), or None when the document does not settle it.

    An amount worded as the award's own is taken ("a stock award of $60,000", "Award value:
    $60,000", "$60,000 in RSUs"). Failing that, and only in a stock award document, the one
    amount on a line about stock that is not a price per share. Two different amounts are
    never chosen between. named: an offer letter, where only the first kind counts.
    """
    worded, loose = [], []
    for page in pages:
        texts = [re.sub(r"\s+", " ", line) for line in page.text.splitlines()]
        texts += [s for para in paragraphs(page) for s in sentences(para)]      # a wording may wrap across lines
        for text in texts:
            for pattern in AWARD_AMOUNT:
                worded += [(to_money(next(g for g in m.groups() if g)), m.group(0)) for m in pattern.finditer(text)]
            if STOCK_WORDS.search(text) and not PER_SHARE.search(text):
                loose += [(to_money(m.group(1)), m.group(0)) for m in re.finditer(MONEY, text)]
    for found in (worded,) if named else (worded, loose):
        if found:
            return found[0] if len({value for value, _ in found}) == 1 else None
    return None


def stock_award(pages, out, named=False):
    """A stock grant (RSUs) as one record: its value and how it vests.

    Read only when the document gives the value (award_amount) and enough of the schedule: the
    share that vests each time ("25% vests annually", "four equal annual installments"), with
    the length ("vests over 3.5 years") or the wait before the first date ("after 6 months")
    when it says them. The length and the share settle the first date: 3.5 years in four yearly
    parts starts after 6 months. Parts of different sizes, or statements that do not add up,
    are left out rather than guessed.
    named: an offer letter, where the amount must be worded as the stock award's.
    """
    amount = award_amount(pages, named)
    years = parts = rate = first = where = None
    shares = set()
    for page in pages:
        for para in paragraphs(page):
            for s in sentences(para):
                if not re.search(r"\bvest", s, re.I):
                    continue
                m = re.search(rf"over\s+(?:a\s+)?(?:period of\s+)?({_COUNT})[- ]years?\b", s, re.I)
                if m and years is None:
                    years = _count(m.group(1))
                m = re.search(rf"\b(?:after|in|at)\s+(?:the\s+first\s+)?({_COUNT})\s+months?\b", s, re.I)
                if m and first is None:
                    first = _count(m.group(1))
                percents = [num(p) for p in re.findall(r"(\d+(?:\.\d+)?)\s?%", s)]
                shares.update(percents)
                per_year = next((n for pattern, n in VEST_RATES if re.search(pattern, s, re.I)), None)
                equal = re.search(rf"\b({_COUNT})\s+equal\s+[\w-]+\s+installments?\b", s, re.I)
                if per_year and rate is None and (percents or equal):
                    stated = _count(equal.group(1)) if equal else 100 / percents[0]
                    if float(stated).is_integer():
                        parts, rate, where = int(stated), per_year, (page.page, s)
    if amount is None or not parts or len(shares) > 1 or (shares and parts * shares.pop() != 100):
        return
    between = 12 / rate
    if years is None:
        first = between if first is None else first
        years = (first + (parts - 1) * between) / 12
    elif first is None:
        first = years * 12 - (parts - 1) * between
    if first <= 0 or first + (parts - 1) * between != years * 12:
        return      # the statements do not describe one even schedule
    tidy = lambda value: int(value) if float(value).is_integer() else value
    grant = {"grant_value": amount[0], "vesting_years": tidy(years), "vests_per_year": rate, "first_vest_months": tidy(first)}
    out.add("rsu.grant", grant, "stock_grant", where[0], f"{amount[1]}. {where[1]}")


def offer_letter(pages, out):
    stock_award(pages, out, named=True)
    for page in pages:
        offer_terms(page, out)
        for para in paragraphs(page):
            for s in sentences(para):
                # "$N per year" alone is not a salary: agreements quote yearly figures for other things.
                m = SALARY_AMOUNT.search(s) or (PAY_WORD.search(s) and re.search(
                    rf"{MONEY}\s+(?:per year|a year|annually|per annum|on an annual(?:ized)? basis)", s, re.I))
                if m:
                    out.add("offer.annual_salary", to_money(m.group(1)), "usd_per_year", page.page, s)
                if re.search(r"\bpaid\b|\bpay(?:check|roll)?s?\b", s, re.I):
                    out.add("offer.pay_frequency", pay_frequency(s), "enum", page.page, s)
                m = re.search(rf"(?:first day(?: of employment)?|start date|start(?:ing)? on|begin(?:ning)? on)"
                              rf"[^.]{{0,40}}?({DATE})", s, re.I)
                if m:
                    out.add("offer.start_date", to_date(m.group(1)), "date", page.page, s)


def pay_frequency(text):
    t = text.lower()
    if re.search(r"bi-?weekly|every (?:other|two) weeks?|every other (?:monday|tuesday|wednesday|thursday|friday)", t):
        return "biweekly"
    if re.search(r"semi-?monthly|twice (?:a|per) month", t):
        return "semimonthly"
    if re.search(r"\bweekly\b|every week", t):
        return "weekly"
    if re.search(r"\bmonthly\b|once a month", t):
        return "monthly"
    return None


# ---------- pay stub ----------

def pay_stub(pages, out):
    for page in pages:
        rows = table_rows(page)
        # A "gross" row wins over a salary row, so both are tried in that order.
        for label in (r"gross (?:pay|earnings|wages)", r"regular (?:salary|pay|earnings)|^salary"):
            for cells in rows:
                if re.search(label, cells[0], re.I):
                    amounts = [c for c in cells[1:] if re.fullmatch(MONEY, c)]
                    if amounts:     # the first amount is this period, the next year-to-date
                        out.add("paystub.gross_pay", to_money(amounts[0]), "usd_per_paycheck", page.page,
                                " ".join(cells[:2]))
        for para in paragraphs(page):
            m = re.search(rf"(?:pay|check) date:?\s*({DATE})", para, re.I)
            if m:
                out.add("paystub.pay_date", to_date(m.group(1)), "date", page.page, m.group(0))


# ---------- benefits guide ----------

PLAN_NAME = re.compile(r"\b(?:PPO|HMO|EPO|POS|HDHP|High[- ]Deductible)\b", re.I)


def medical_table(pages, out):
    """Find the cost table (a header row naming 2+ plans), read premiums, deductibles,
    out-of-pocket maximums and coinsurance per plan; return the plan names."""
    plans = []
    for page in pages:
        rows = table_rows(page)
        for i, header in enumerate(rows):
            names = header[1:]
            if len(names) < 2 or not all(PLAN_NAME.search(n) for n in names):
                continue
            plans += [n for n in names if n not in plans]
            per_check = bool(PER_CHECK.search(header[0])) or any(
                PER_CHECK.search(p) for p in paragraphs(page))
            for cells in rows[i + 1:]:
                if len(cells) != len(header):
                    break
                label, values = cells[0], cells[1:]
                low = label.lower()
                # Coinsurance first: its label often says "after deductible".
                if "coinsurance" in low:
                    for plan, v in zip(names, values):
                        m = re.fullmatch(r"(\d+(?:\.\d+)?)%", v)
                        if m:
                            out.add("health.coinsurance_percent", num(m.group(1)), "percent", page.page, v, plan=plan)
                    continue
                elif "deductible" in low:
                    name, unit = "health.deductible", "usd_per_year"
                elif "out-of-pocket" in low or "out of pocket" in low:
                    name, unit = "health.out_of_pocket_max", "usd_per_year"
                elif per_check and tier_of(label):
                    name, unit = "health.premium", "usd_per_paycheck"
                else:
                    continue
                tier = tier_of(label.split(",")[-1])
                for plan, v in zip(names, values):
                    if re.fullmatch(MONEY, v) and tier:
                        out.add(name, to_money(v), unit, page.page, v, plan=plan, tier=tier)
    # A plan's type is cited where the guide first names the plan.
    for plan in plans:
        page = next((p for p in pages if plan in re.sub(r"\s+", " ", p.text)), None)
        if page:
            out.add("health.plan_type", plan_type_of(plan), "enum", page.page, plan, plan=plan)
    return plans


def hsa_money(pages, plans, out):
    hsa_plans = [p for p in plans if plan_type_of(p) == "hdhp"]
    if len(hsa_plans) != 1:
        return          # which plan the money belongs to would be a guess
    for page in pages:
        for para in paragraphs(page):
            if not (re.search(r"\bHSA\b|health savings", para, re.I) and re.search(r"contribut|deposit|adds?", para, re.I)):
                continue
            # The coverage phrase ends before the next amount: "... for individual coverage and $1,500 ..."
            for m in re.finditer(rf"{MONEY}\s*(?:per year|a year|annually)?\s+for\s+([^.;$]+?)(?=\s+(?:and|or)\b|[,.;$]|$)",
                                 para, re.I):
                out.add("health.employer_hsa_contribution", to_money(m.group(1)), "usd_per_year", page.page,
                        m.group(0), plan=hsa_plans[0], tier=tier_of(m.group(2)))


def dental_vision(pages, out):
    for page in pages:
        for para in paragraphs(page):
            m = re.match(r"(Dental|Vision)\b", para)
            if not (m and PER_CHECK.search(para)):
                continue
            for amt in re.finditer(rf"{MONEY}\s+(employee[- ]only|individual|single|employee \+ \w+|family)", para, re.I):
                out.add("health.premium", to_money(amt.group(1)), "usd_per_paycheck", page.page, amt.group(0),
                        plan=m.group(1), tier=tier_of(amt.group(2)))


def benefits_credit(pages, out):
    credit = re.compile(r"benefits? credit|flex (?:dollars|credits)|benefits? (?:fund|dollars|allowance)", re.I)
    for page in pages:
        for para in paragraphs(page):
            if not credit.search(para):
                continue
            for s in sentences(para):
                named = credit.search(s)
                if named:
                    m = re.search(rf"{MONEY}\s*(?:per year|a year|annually|each year)", s, re.I)
                    if m:
                        out.add("benefits.employer_credit", to_money(m.group(1)), "usd_per_year", page.page, s)
                    elif NEGATION.search(s[:named.end()][-40:]):
                        out.add("benefits.employer_credit", 0, "usd_per_year", page.page, s)
                # A later sentence may say where leftover credit goes without naming the credit again.
                if re.search(r"unused|left ?over|remaining", s, re.I):
                    if re.search(r"401\(k\)", s):
                        where = "401k"
                    elif re.search(r"\bcash\b|paid (?:out|to you)|taxable pay|in your paycheck", s, re.I):
                        where = "cash"
                    elif re.search(r"forfeit|\blost\b|\blose\b", s, re.I):
                        where = "forfeit"
                    else:
                        where = None
                    out.add("benefits.credit_leftover_to", where, "enum", page.page, s)


def retirement(pages, out):
    for page in pages:
        for para in paragraphs(page):
            for s in sentences(para):
                if re.search(r"\bmatch", s, re.I):
                    out.add("retirement.match_tiers", match_tiers(s), "match_tiers", page.page, s)
                if re.search(r"profit[- ]sharing|non-?matching|non-?elective", s, re.I):
                    if NEGATION.search(s):
                        out.add("retirement.employer_nonmatch", 0, "usd_per_year", page.page, s)
                    else:
                        m = re.search(rf"{MONEY}\s*(?:per year|a year|annually|each year)", s, re.I)
                        if m:
                            out.add("retirement.employer_nonmatch", to_money(m.group(1)), "usd_per_year", page.page, s)


# A company can match other things than 401(k) contributions; a sentence about one of these alone is not the 401(k) match.
OTHER_MATCH = re.compile(r"\bHSA\b|health savings|student loans?|tuition|donat|charit|\bgifts?\b|volunteer|non-?profit", re.I)
RETIREMENT = re.compile(r"401\(k\)|403\(b\)|retirement|\bdeferr?als?\b|\bRoth\b", re.I)


def match_tiers(s):
    """Read a match formula into cumulative tiers; None if the sentence states none."""
    if OTHER_MATCH.search(s) and not RETIREMENT.search(s):
        return None
    pct = r"(\d+(?:\.\d+)?)%"
    # Capped at a share of the IRS limit ("up to 50% of the IRS limit"). First, because the
    # patterns below would read that 50% as a percent of pay.
    irs = r"(?:the |an? )?(?:IRS|annual|federal|deferral|contribution|401\(k\))[^.%]{0,40}?limit"
    for rate, pattern in (
        (None, rf"{pct}\s*(?:match\s+)?(?:of|on)\s+(?:all|every|each|your|the|any)\b[^.%]{{0,40}}?"
               rf"(?:contributions?|deferrals?|dollars?)[^.%]{{0,60}}?up to {pct} of {irs}"),
        (None, rf"(\d+) cents (?:for|on) (?:every|each|the) dollar[^.%]{{0,60}}?up to {pct} of {irs}"),
        (100, rf"dollar[- ]for[- ]dollar[^.%]{{0,60}}?up to {pct} of {irs}"),
    ):
        m = re.search(pattern, s, re.I)
        if m:
            groups = m.groups()
            return [{"match_percent": rate if rate is not None else num(groups[0]), "up_to_percent_of_pay": None,
                     "up_to_percent_of_irs_limit": num(groups[-1])}]
    m = re.search(rf"(\d+) cents (?:for|on) (?:every|each) dollar.*?(?:first|up to) {pct}", s, re.I)
    if m:
        return [{"match_percent": int(m.group(1)), "up_to_percent_of_pay": num(m.group(2))}]
    m = re.search(rf"dollar[- ]for[- ]dollar.*?(?:first|up to) {pct}", s, re.I)
    if m:
        return [{"match_percent": 100, "up_to_percent_of_pay": num(m.group(1))}]
    tiers, top = [], 0
    for m in re.finditer(rf"{pct}\s+(?:match\s+)?(?:of|on)\s+(?:the\s+)?(first|next)\s+{pct}", s, re.I):
        top = num(m.group(3)) if m.group(2).lower() == "first" else top + num(m.group(3))
        tiers.append({"match_percent": num(m.group(1)), "up_to_percent_of_pay": top})
    if tiers:
        return tiers
    # No percent cap: every contribution is matched, up to the IRS limit. up_to_percent_of_pay is null.
    limit = r"up to (?:the |an? )?(?:IRS|annual|federal|deferral|contribution|401\(k\))[^.%]{0,40}?limit"
    m = re.search(rf"{pct}\s*(?:match\s+)?(?:of|on)\s+(?:all|every|each|your|the|any)\b[^.%]{{0,40}}?"
                  rf"(?:contributions?|deferrals?|dollars?)[^.%]{{0,60}}?{limit}", s, re.I)
    if m:
        return [{"match_percent": num(m.group(1)), "up_to_percent_of_pay": None}]
    m = re.search(rf"(\d+) cents (?:for|on) (?:every|each|the) dollar[^.%]{{0,60}}?{limit}", s, re.I)
    if m:
        return [{"match_percent": int(m.group(1)), "up_to_percent_of_pay": None}]
    # Capped in dollars: "matches 50% of what you put in, up to $6,000 a year", read as the most the
    # company adds. Plenty of things are matched "up to $N" (gym fees, donations), so the sentence
    # must be about retirement savings or contributions.
    if RETIREMENT.search(s) or re.search(r"contribut|\bput in\b", s, re.I):
        m = re.search(rf"{pct}\s*(?:match\s+)?(?:of|on)\b[^.%$]{{0,160}}?up to (?:a (?:maximum|total) of )?{MONEY}", s, re.I)
        if m:
            return [{"match_percent": num(m.group(1)), "up_to_percent_of_pay": None,
                     "max_match_per_year": to_money(m.group(2))}]
    return None


def num(text):
    value = float(text)
    return int(value) if value.is_integer() else value


def espp(pages, out):
    for page in pages:
        if not re.search(r"\bESPP\b|stock purchase", page.text, re.I):
            continue
        for para in paragraphs(page):
            for s in sentences(para):
                if re.search(r"401\(k\)", s):
                    continue
                m = re.search(r"(\d+(?:\.\d+)?)%\s+discount|discount of (\d+(?:\.\d+)?)%", s, re.I)
                if m:
                    out.add("espp.discount_percent", num(m.group(1) or m.group(2)), "percent", page.page, s)
                if re.search(r"look-?back", s, re.I):
                    out.add("espp.lookback", not re.search(r"\b(?:no|without|does not)\b[^.]{0,20}look-?back", s, re.I),
                            "boolean", page.page, s)
                m = re.search(r"(\w+)[- ]month offering periods?|offering periods? (?:of|last(?:s|ing)?) (\w+) months", s, re.I)
                if m:
                    out.add("espp.offering_period_months", to_number(m.group(1) or m.group(2)), "months", page.page, s)
                if re.search(r"no holding period", s, re.I):
                    out.add("espp.holding_period_months", 0, "months", page.page, s)
                m = re.search(r"(?:cannot|can't|may not|must not) be sold (?:for|until) (\w+) (days?|months?|years?)|"
                              r"(?:hold(?:ing)? (?:period )?(?:of|for)|(?:held|kept) for(?: at least)?) "
                              r"(\w+) (days?|months?|years?)", s, re.I)
                if m:
                    n, unit = to_number(m.group(1) or m.group(3)), (m.group(2) or m.group(4)).lower()
                    if n is not None:
                        months = round(n / 30) if unit.startswith("day") else n * 12 if unit.startswith("year") else n
                        out.add("espp.holding_period_months", months, "months", page.page, s)
                m = re.search(r"\d+% to (\d+)% of (?:your )?(?:eligible )?(?:pay|compensation|salary)|"
                              r"up to (\d+)% of (?:your )?(?:eligible )?(?:pay|compensation|salary)", s, re.I)
                if m:
                    out.add("espp.max_contribution_percent", num(m.group(1) or m.group(2)), "percent", page.page, s)
                if re.search(r"no (?:service )?waiting period", s, re.I):
                    out.add("espp.months_until_eligible", 0, "months", page.page, s)
                m = re.search(r"after (\w+) months? of (?:service|employment)", s, re.I)
                if m and re.search(r"join|eligible|enroll", s, re.I):
                    out.add("espp.months_until_eligible", to_number(m.group(1)), "months", page.page, s)


def enrollment(pages, out):
    for page in pages:
        for para in paragraphs(page):
            for s in sentences(para):
                m = re.search(rf"(?:deadline|enroll by|elections? (?:are )?due)\D{{0,20}}?({DATE})", s, re.I)
                if m:
                    out.add("enrollment.deadline", to_date(m.group(1)), "date", page.page, s)


def benefits_guide(pages, out):
    plans = medical_table(pages, out)
    hsa_money(pages, plans, out)
    dental_vision(pages, out)
    benefits_credit(pages, out)
    retirement(pages, out)
    espp(pages, out)
    enrollment(pages, out)


EXTRACTORS = {"offer_letter": offer_letter, "pay_stub": pay_stub, "benefits_guide": benefits_guide,
              "stock_award": stock_award}


def extract_fields(doc, pages, kind=None):
    """Return field records (the docs/fields.schema.json shape) for one document's redacted pages.

    kind is 'offer_letter', 'pay_stub', 'benefits_guide' or 'stock_award'; worked out from the text when not given.
    """
    kind = kind or kind_of(pages)
    out = Fields(doc)
    if kind:
        EXTRACTORS[kind](pages, out)
    return list(out.records.values())


def main():
    sys.path.insert(0, str(Path(__file__).parent))
    from parse import ParseError, parse_pdf
    from redact import redact_pages
    if len(sys.argv) != 2:
        sys.exit("usage: python docs/extract.py <file.pdf>")
    try:
        pages, _ = redact_pages(parse_pdf(sys.argv[1]))
    except ParseError as e:
        sys.exit(f"error: {e}")
    fields = extract_fields(Path(sys.argv[1]).name, pages)
    print(json.dumps({"schema_version": SCHEMA_VERSION, "fields": fields}, indent=2))


if __name__ == "__main__":
    main()
