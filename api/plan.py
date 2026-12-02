"""The dashboard's numbers: confirmed document fields + the profile -> calculator calls.

No math here. This module only picks which field feeds which calculator argument (the
mapping in engine/fields.md) and returns each calculator's output unchanged, next to the
fields it used, so every figure on a screen links to its page.

A calculator does not run while a field it would use is unconfirmed. Its section then comes
back as {"status": "blocked", "missing": [...]}; each missing entry says why:
  unconfirmed   the field was extracted but the new hire has not confirmed it
  not_found     no uploaded document states it
  quiz          a quiz question is not answered yet
  conflict      two documents state it, both confirmed, with different values

Any number of documents can be uploaded. When more than one states a field, a confirmed value
is used; if the confirmed ones disagree, the calculators that need it wait until they agree
(correct one, or remove the out-of-date document).

Whatever a document does not give can be typed in instead (the profile's `typed` block: health
plans, the 401(k) match, stock plan terms, the enrollment deadline). A typed value counts as
confirmed, is used ahead of any document, and has no page to link to.

    build_plan(profile, get_fields(db_path=...))
"""
import json

from cite import cite

from engine import benefits_cost, bonuses, contribution_order, espp, loan_vs_invest, paycheck, paycheck_split, rsu, timeline
from engine.benefits_cost import hsa_election
from engine.contribution_order import employer_match_per_year, full_match_contribution
from engine.income import yearly_pay

from .profile import BONUS_PAYMENTS, quiz_complete

# Which yearly-cost column fits each doctor-visits answer; picks the plan to highlight.
VISITS_BASIS = {"rarely": "low_use", "a_few_times": "low_use", "often": "high_use"}
# Shown on the ESPP card while the contribution is 0%: the rate the eval cases use.
ESPP_EXAMPLE_PERCENT = 10
TIMELINE_MONTHS = 48      # long enough for a four-year stock grant; the screen shows a year at a time
HSA_PLAN_TYPE = "hdhp"
# Facts about one document, not about the job: two pay stubs differing here is not a disagreement.
PER_DOCUMENT = ("paystub.",)


def same(value):
    """A value in a form that compares equal across documents (62 and 62.0, tier lists)."""
    return json.dumps(value, sort_keys=True) if isinstance(value, (list, dict)) else value


def typed_records(profile):
    """What the new hire typed in, as field records: confirmed, with no document or page.

    A typed health plan is for the person's own coverage, so its records carry no tier and
    answer for whichever tier is asked.
    """
    typed, out = profile["typed"], []

    def add(name, value, unit, plan=None):
        out.append({"id": ":".join(["typed", name] + ([plan] if plan else [])), "name": name, "value": value,
                    "unit": unit, "plan": plan, "coverage_tier": None, "doc": None, "page": None,
                    "status": "confirmed", "typed": True})

    for plan in typed["health_plans"]:
        add("health.plan_type", plan["plan_type"], "enum", plan["name"])
        add("health.premium", plan["premium_per_check"], "usd_per_paycheck", plan["name"])
        add("health.deductible", plan["deductible"], "usd_per_year", plan["name"])
        add("health.out_of_pocket_max", plan["out_of_pocket_max"], "usd_per_year", plan["name"])
        if plan["plan_type"] == HSA_PLAN_TYPE:
            add("health.employer_hsa_contribution", plan["employer_hsa_annual"], "usd_per_year", plan["name"])
    if typed["match"]:
        add("retirement.match_tiers", [typed["match"]], "match_tiers")
    if typed["rsu"]:
        add("rsu.grant", typed["rsu"], "stock_grant")
    stock = typed["espp"]
    if stock:
        add("espp.discount_percent", stock["discount_percent"], "percent")
        add("espp.offering_period_months", stock["offering_period_months"], "months")
        add("espp.lookback", stock["lookback"], "boolean")
        if stock["holding_period_months"] is not None:   # left out when not stated, as the reader does
            add("espp.holding_period_months", stock["holding_period_months"], "months")
        if stock["max_contribution_percent"] is not None:
            add("espp.max_contribution_percent", stock["max_contribution_percent"], "percent")
    if typed["enrollment_deadline"]:
        add("enrollment.deadline", typed["enrollment_deadline"], "date")
    return out


class FieldIndex:
    """Field records (the docs/fields.schema.json shape), looked up by name: those read from the
    documents, and those typed in, which are used first."""

    def __init__(self, records, typed=()):
        self.records, self.typed = records, list(typed)

    def candidates(self, name, plan=None, tier=None):
        """Every record of one field, confirmed ones first. A typed-in one settles it alone."""
        typed = [r for r in self.typed if r["name"] == name and r.get("plan") == plan]
        if typed:
            return typed
        # A tier that covers a dependent uses the family row when the guide has no row of its own.
        tiers = [tier] if tier in (None, "employee_only", "family") else [tier, "family"]
        for t in tiers:
            found = [r for r in self.records
                     if r["name"] == name and r.get("plan") == plan and r.get("coverage_tier") == t]
            if found:
                return sorted(found, key=lambda r: r["status"] != "confirmed")
        return []

    def find(self, name, plan=None, tier=None):
        """One record of a field: a confirmed one when any document's is confirmed."""
        found = self.candidates(name, plan, tier)
        return found[0] if found else None

    def conflict(self, name, plan=None, tier=None):
        """The confirmed records of a field when they state different values; [] when they agree."""
        confirmed = [r for r in self.candidates(name, plan, tier) if r["status"] == "confirmed"]
        return confirmed if len({same(r["value"]) for r in confirmed}) > 1 else []

    def medical_plans(self):
        """Plan names, each once, however many documents describe it or wherever it was typed in."""
        return list(dict.fromkeys(r["plan"] for r in [*self.records, *self.typed] if r["name"] == "health.plan_type"))

    def has(self, prefix):
        return any(r["name"].startswith(prefix) for r in [*self.records, *self.typed])


def page_of(record):
    """The citation for a record's page; None for a value that was typed in."""
    return None if record.get("typed") else cite(record["doc"], record["page"])


def source(record):
    """A field as a screen shows it under a figure: its value, and the page it came from or
    that it was typed in."""
    seen = {"name": record["name"], "plan": record.get("plan"), "coverage_tier": record.get("coverage_tier"),
            "value": record["value"], "unit": record["unit"]}
    if record.get("typed"):
        return {**seen, "source": "typed"}
    return {**seen, "field_id": record["id"], "doc": record["doc"], "page": record["page"], "cite": page_of(record)}


class Need:
    """What one calculator call uses: the confirmed fields it read, and what is still missing."""

    def __init__(self, fields, profile):
        self.fields, self.profile = fields, profile
        self.inputs, self.missing = [], []

    def doc(self, name, plan=None, tier=None, optional=False, default=None):
        """A confirmed field's value. An optional field no document states gives `default`."""
        clash = self.fields.conflict(name, plan, tier)
        if clash:
            self.missing.append({"reason": "conflict", "name": name, "plan": plan, "coverage_tier": tier,
                                 "documents": [{"field_id": r["id"], "doc": r["doc"], "page": r["page"],
                                                "value": r["value"]} for r in clash]})
            return default
        record = self.fields.find(name, plan, tier)
        if record is None:
            if not optional:
                self.missing.append({"reason": "not_found", "name": name, "plan": plan, "coverage_tier": tier})
            return default
        if record["status"] != "confirmed":
            self.missing.append({"reason": "unconfirmed", "name": name, "plan": plan, "coverage_tier": tier,
                                 "field_id": record["id"], "doc": record["doc"], "page": record["page"]})
            return default
        self.inputs.append(source(record))
        return record["value"]

    def quiz(self, key):
        value = self.profile.get(key)
        if value is None:
            self.missing.append({"reason": "quiz", "name": key})
        return value

    def doc_or_quiz(self, name, key):
        """The value the new hire typed in, when there is one; otherwise the document's.

        Typing it in is for when no document states it (no offer letter), and it also settles
        the matter when a document was read wrongly: what the person says about their own
        pay wins, and clearing it goes back to the documents.
        """
        if self.profile.get(key) is not None:
            self.inputs.append({"name": name, "value": self.profile[key], "source": "quiz"})
            return self.profile[key]
        return self.doc(name)

    def pay(self):
        return (self.doc_or_quiz("offer.annual_salary", "annual_salary"),
                self.doc_or_quiz("offer.pay_frequency", "pay_frequency"))

    def extend(self, other):
        """Also depend on everything another section used or is waiting for."""
        self.inputs += [i for i in other.get("inputs", []) if i not in self.inputs]
        self.missing += [m for m in other.get("missing", []) if m not in self.missing]


def disagreements(records):
    """{field id: [documents stating a different value for the same field]}, for the confirm screen."""
    groups = {}
    for r in records:
        if not r["name"].startswith(PER_DOCUMENT):
            groups.setdefault((r["name"], r.get("plan"), r.get("coverage_tier")), []).append(r)
    out = {}
    for group in groups.values():
        for r in group:
            others = sorted({o["doc"] for o in group if o["doc"] != r["doc"] and same(o["value"]) != same(r["value"])})
            if others:
                out[r["id"]] = others
    return out


def blocked(calculator, need):
    return {"status": "blocked", "calculator": calculator, "missing": need.missing, "inputs": need.inputs}


def run(calculator, need, function, **args):
    """Call a calculator once nothing is missing; return its output unchanged, with the arguments."""
    if need.missing:
        return blocked(calculator, need)
    try:
        result = function(**args)
    except ValueError as error:   # the calculator refused an input, e.g. ESPP percent over the plan's cap
        return {"status": "error", "calculator": calculator, "message": str(error), "inputs": need.inputs,
                "args": args}
    return {"status": "ok", "calculator": calculator, "result": result, "inputs": need.inputs, "args": args}


def benefits_section(fields, profile):
    need = Need(fields, profile)
    coverage, visits, filing = need.quiz("coverage"), need.quiz("doctor_visits"), need.quiz("filing_status")
    salary, frequency = need.pay()
    names = fields.medical_plans()
    if not names:
        need.missing.append({"reason": "not_found", "name": "health.plan_type"})
    plans = []
    for name in names if coverage else []:
        hsa_eligible = need.doc("health.plan_type", name) == HSA_PLAN_TYPE
        plan = {"name": name,
                "premium_per_check": need.doc("health.premium", name, coverage),
                "deductible": need.doc("health.deductible", name, coverage),
                "out_of_pocket_max": need.doc("health.out_of_pocket_max", name, coverage),
                "hsa_eligible": hsa_eligible}
        if hsa_eligible:
            plan["employer_hsa_annual"] = need.doc("health.employer_hsa_contribution", name, coverage,
                                                   optional=True, default=0)
        coinsurance = need.doc("health.coinsurance_percent", name, optional=True)
        if coinsurance is not None:
            plan["coinsurance_percent"] = coinsurance
        plans.append(plan)
    section = run("benefits_cost", need, benefits_cost, plans=plans, pay_frequency=frequency,
                  coverage=coverage, annual_salary=salary, filing_status=filing, age=profile.get("age"),
                  employer_credit_annual=need.doc("benefits.employer_credit", optional=True, default=0),
                  leftover_credit_to=need.doc("benefits.credit_leftover_to", optional=True, default="forfeit"))
    if section["status"] == "ok":
        basis = VISITS_BASIS[visits]
        section["highlight"] = {"doctor_visits": visits, "basis": basis,
                                "plan": section["result"][f"cheapest_{basis}"]}
    return section


def espp_section(fields, profile, percent=None):
    need = Need(fields, profile)
    salary, frequency = need.pay()
    months_saved = need.quiz("emergency_fund_months")
    return run("espp", need, espp, annual_salary=salary, pay_frequency=frequency,
               contribution_percent=profile["espp_percent"] if percent is None else percent,
               discount_percent=need.doc("espp.discount_percent"),
               offering_period_months=need.doc("espp.offering_period_months"),
               lookback=need.doc("espp.lookback"),
               # Not stated in the document means unknown (None), never "no holding period".
               holding_period_months=need.doc("espp.holding_period_months", optional=True, default=None),
               max_contribution_percent=need.doc("espp.max_contribution_percent", optional=True),
               emergency_fund_months=months_saved,
               months_until_eligible=need.doc("espp.months_until_eligible", optional=True, default=0))


def hsa_choice(fields, profile, health_plan):
    """Your own HSA contribution on the chosen plan (engine.hsa_election's result).

    None while that plan has no HSA, or while what the amount depends on is not settled: the
    plan's type and company money confirmed, who is covered, and how often you are paid.
    """
    if not health_plan:
        return None
    need = Need(fields, profile)
    plan_type, coverage = need.doc("health.plan_type", health_plan), need.quiz("coverage")
    frequency = need.doc_or_quiz("offer.pay_frequency", "pay_frequency")
    employer = need.doc("health.employer_hsa_contribution", health_plan, coverage, optional=True, default=0)
    if need.missing or plan_type != HSA_PLAN_TYPE:
        return None
    return hsa_election(profile["hsa_per_year"] or 0, frequency, coverage, employer_hsa_annual=employer, age=profile.get("age"))


def paycheck_section(fields, profile, health_plan, choice_401k, espp_result, hsa=None):
    """choice_401k: {"retirement_401k_per_year": usd} or {"retirement_401k_percent": percent}.
    hsa: hsa_choice()'s result; its per-check amount comes out before every tax."""
    need = Need(fields, profile)
    salary, frequency = need.pay()
    filing, city = need.quiz("filing_status"), need.quiz("city")
    pretax, after_tax = {}, {}
    if health_plan:
        pretax["medical"] = need.doc("health.premium", health_plan, need.quiz("coverage"))
    if hsa and hsa["per_check"]:
        pretax["hsa"] = hsa["per_check"]
    if profile["espp_percent"] > 0:
        need.extend(espp_result)
        if espp_result["status"] == "ok":
            after_tax["espp"] = espp_result["result"]["per_check"]
    # Pay that arrives with every check (a stipend, a per-period bonus), typed in on the Pay card.
    extra = {"extra_pay": profile["extra_pay_per_check"]} if profile["extra_pay_per_check"] else {}
    section = run("paycheck", need, paycheck, annual_salary=salary, pay_frequency=frequency,
                  filing_status=filing, **choice_401k, retirement_401k_type=profile["retirement_401k_type"],
                  pretax_deductions=pretax, after_tax_deductions=after_tax, other_taxable_earnings=extra,
                  state=profile["state"], city=city, w4=profile["w4"])
    if section["status"] == "ok" and not health_plan:
        section["result"]["notes"].append("No health plan premium is included: upload the benefits guide to add it.")
    return section


def bonus_items(profile):
    """Every bonus typed in: the Pay card's yearly one first, then the others in the order they were added."""
    first = {"name": "Yearly bonus", "percent": profile["bonus_percent"], "amount": None, "paid": profile["bonus_paid"]}
    return [{"name": item["name"], "percent": item["percent"], "amount": item["amount"], "once": item["paid"] == "once",
             "payments_per_year": BONUS_PAYMENTS[item["paid"]]}
            for item in ([first] if profile["bonus_percent"] else []) + list(profile["typed"]["bonuses"])]


def bonus_section(fields, profile):
    """The bonuses typed in, and the withholding on each."""
    need = Need(fields, profile)
    salary = need.doc_or_quiz("offer.annual_salary", "annual_salary")
    return run("bonuses", need, bonuses, annual_salary=salary, items=bonus_items(profile))


def rsu_section(fields, profile, other_pay=None):
    """The stock grant, read from a document or typed in, split across its vesting dates and
    withheld like a bonus.

    other_pay: the year's salary and bonuses, which use up the wage bases before the stock does."""
    need = Need(fields, profile)
    salary = need.doc_or_quiz("offer.annual_salary", "annual_salary")
    grant = need.doc("rsu.grant") or {}
    return run("rsu", need, rsu, annual_salary=salary, grant_value=grant.get("grant_value"),
               vesting_years=grant.get("vesting_years"), vests_per_year=grant.get("vests_per_year"),
               first_vest_months=grant.get("first_vest_months"), ytd_fica_wages=other_pay)


def timeline_section(fields, profile, pay, yearly_bonus, grant):
    """When each payment arrives over the next four years, from the start date.

    Takes the paycheck's take-home, each bonus's payments and the stock's vesting dates as their
    calculators gave them. A bonus or grant that is still waiting on something is left out."""
    need = Need(fields, profile)
    start = need.doc_or_quiz("offer.start_date", "start_date")
    need.extend(pay)
    ok = lambda section: section and section["status"] == "ok"
    for section in (yearly_bonus, grant):
        if ok(section):
            need.extend(section)
    return run("timeline", need, timeline, start_date=start,
               pay_frequency=pay["args"]["pay_frequency"] if ok(pay) else None,
               net_pay=pay["result"]["net_pay"] if ok(pay) else None,
               bonuses=yearly_bonus["result"]["items"] if ok(yearly_bonus) else [],
               stock=grant["result"] if ok(grant) else None, months=TIMELINE_MONTHS)


def contribution_section(fields, profile, health_plan, total_pay=None):
    need = Need(fields, profile)
    salary, frequency = need.pay()
    coverage = need.quiz("coverage")
    hsa_eligible, employer_hsa = False, 0
    if health_plan and coverage:
        hsa_eligible = need.doc("health.plan_type", health_plan) == HSA_PLAN_TYPE
        if hsa_eligible:
            employer_hsa = need.doc("health.employer_hsa_contribution", health_plan, coverage, optional=True, default=0)
    return run("contribution_order", need, contribution_order, annual_salary=salary, pay_frequency=frequency,
               match_tiers=need.doc("retirement.match_tiers"),
               savings_goal_per_check=profile["savings_goal_per_check"],
               emergency_fund_months=need.quiz("emergency_fund_months"),
               hsa_eligible_plan=hsa_eligible, employer_hsa_annual=employer_hsa, coverage=coverage,
               filing_status=need.quiz("filing_status"), age=profile.get("age"),
               # With a bonus, the year's pay is more than the salary; the Roth IRA limit depends on it.
               modified_agi=total_pay,
               employer_nonmatch_annual=need.doc("retirement.employer_nonmatch", optional=True, default=0))


def loan_vs_invest_section(fields, profile):
    """Pay student loans faster or invest (Example 5). The agent asks for it; the dashboard's
    split view already shows the minimum payments, so build_plan does not include it."""
    need = Need(fields, profile)
    _, frequency = need.pay()
    return run("loan_vs_invest", need, loan_vs_invest, student_loans=need.quiz("student_loans"),
               pay_frequency=frequency, match_tiers=need.doc("retirement.match_tiers"),
               emergency_fund_months=need.quiz("emergency_fund_months"))


def split_section(fields, profile, pay, order):
    need = Need(fields, profile)
    need.extend(pay)
    loans = need.quiz("student_loans")
    if pay["status"] != "ok":   # the split starts from net pay
        return {**blocked("paycheck_split", need), "waiting_on": "paycheck"}
    steps = order["result"]["steps"] if order["status"] == "ok" else None
    section = run("paycheck_split", need, paycheck_split, net_pay=pay["result"]["net_pay"],
                  pay_frequency=pay["result"]["pay_frequency"], contribution_steps=steps, student_loans=loans, payroll_lines=pay["result"]["lines"])
    if section["status"] == "ok" and steps is None:
        section["result"]["notes"].append("Savings and investing are $0 until the 401(k) match is confirmed.")
    return section


def checklist(fields, profile, documents, sections, health_plan, full_match_per_year=None):
    """The deadline with its page, and what is left to do. `auto` items tick themselves."""
    def dated(name):
        record = fields.find(name)
        return {**source(record), "status": record["status"]} if record else None

    done = set(profile["checklist_done"])
    confirmed = sum(r["status"] == "confirmed" for r in fields.records)
    deadline = dated("enrollment.deadline")
    items = [
        {"id": "upload", "auto": True, "done": bool(documents),
         "label": "Upload your documents"},
        {"id": "confirm", "auto": True, "done": bool(fields.records) and confirmed == len(fields.records),
         "label": "Confirm their values"},
        {"id": "quiz", "auto": True, "done": quiz_complete(profile), "label": "Answer the quiz"},
    ]

    def manual(item_id, label, **extra):
        items.append({"id": item_id, "auto": False, "done": item_id in done, "label": label, **extra})

    if fields.medical_plans():
        manual("health_plan", "Enroll in a health plan", plan=health_plan,
               cite=deadline and deadline.get("cite"))
    match = fields.find("retirement.match_tiers")
    if match:
        manual("401k", "Set your 401(k) contribution", cite=page_of(match), full_match_per_year=full_match_per_year)
    plan_type = fields.find("health.plan_type", health_plan) if health_plan else None
    if plan_type and plan_type["value"] == HSA_PLAN_TYPE:
        manual("hsa", "Choose your HSA contribution", cite=page_of(plan_type))
    discount = fields.find("espp.discount_percent")
    if discount:
        manual("espp", "Decide on the stock plan", cite=page_of(discount))
    manual("w4", "Turn in Form W-4")
    order = sections["contribution_order"]
    if order["status"] == "ok" and any(s["id"] == "roth_ira" and s["per_check"] > 0 for s in order["result"]["steps"]):
        manual("roth_ira", "Open a Roth IRA")
    return {"deadline": deadline, "start_date": dated("offer.start_date"), "items": items}


def build_plan(profile, records, documents=()):
    """Every dashboard section for a profile and the stored field records."""
    fields = FieldIndex(records, typed_records(profile))
    benefits = benefits_section(fields, profile)

    names = fields.medical_plans()
    health_plan = profile["health_plan"] if profile["health_plan"] in names else None
    if health_plan is None and benefits["status"] == "ok":
        health_plan = benefits["highlight"]["plan"]

    # The 401(k) choice, in dollars a year when the app's control set it, as a percent when a
    # profile says it that way; with neither, it starts at what gets the full match.
    match = fields.find("retirement.match_tiers")
    tiers = match["value"] if match and match["status"] == "confirmed" and not fields.conflict("retirement.match_tiers") else None
    salary = Need(fields, profile).doc_or_quiz("offer.annual_salary", "annual_salary")   # None until it is known
    full = full_match_contribution(salary, tiers) if tiers is not None and salary is not None else None
    if profile["retirement_401k_per_year"] is not None:
        choice_401k = {"retirement_401k_per_year": profile["retirement_401k_per_year"]}
    elif profile["retirement_401k_percent"] is not None:
        choice_401k = {"retirement_401k_percent": profile["retirement_401k_percent"]}
    else:
        choice_401k = {"retirement_401k_per_year": full["per_year"] if full else 0}

    stock = espp_section(fields, profile)
    if stock["status"] == "ok" and profile["espp_percent"] == 0:
        example = espp_section(fields, profile, percent=ESPP_EXAMPLE_PERCENT)
        if example["status"] == "ok":
            stock["example"] = example["result"]
    hsa = hsa_choice(fields, profile, health_plan)
    pay = paycheck_section(fields, profile, health_plan, choice_401k, stock, hsa)
    # The same choice every way the control shows it, and what the company adds at that amount.
    chosen = pay["result"]["retirement_401k"] if pay["status"] == "ok" else None
    k401 = {
        "per_year": chosen and chosen["per_year"],
        "per_check": chosen and chosen["per_check"],
        "percent_of_pay": chosen and chosen["percent_of_pay"],
        "limit_per_year": chosen and chosen["limit_per_year"],
        "full_match_per_year": full and full["per_year"],
        "full_match_at_irs_limit": bool(full and full["at_irs_limit"]),
        "match_per_year": employer_match_per_year(salary, chosen["per_year"], tiers) if chosen and tiers is not None else None,
        "type": profile["retirement_401k_type"],
    }
    yearly_bonus = bonus_section(fields, profile) if bonus_items(profile) else None
    paid_in_bonuses = yearly_bonus["result"]["amount"] if yearly_bonus and yearly_bonus["status"] == "ok" else 0
    with_bonuses = yearly_pay(salary, bonus=paid_in_bonuses) if salary is not None else None
    grant = rsu_section(fields, profile, with_bonuses) if fields.has("rsu.") else None
    # Bonuses and vesting stock are part of the year's pay, which the Roth IRA limit depends on.
    extra = {"bonus": paid_in_bonuses,
             "stock_vesting": grant["result"]["per_year"] if grant and grant["status"] == "ok" else 0}
    total_pay = yearly_pay(salary, **extra) if salary is not None and any(extra.values()) else None
    order = contribution_section(fields, profile, health_plan, total_pay)
    sections = {"paycheck": pay, "benefits": benefits, "contribution_order": order, "espp": stock,
                "split": split_section(fields, profile, pay, order),
                "timeline": timeline_section(fields, profile, pay, yearly_bonus, grant)}
    if yearly_bonus:   # only when a bonus was typed in (calculator: bonuses)
        sections["bonus"] = yearly_bonus
    if grant:          # only when a stock grant was read from a document or typed in
        sections["rsu"] = grant

    max_espp = fields.find("espp.max_contribution_percent")
    return {
        "profile": profile,
        "controls": {
            "health_plan": health_plan,
            "health_plans": names,
            "retirement_401k": k401,
            "espp_percent": profile["espp_percent"],
            "espp_max_percent": max_espp["value"] if max_espp and max_espp["status"] == "confirmed" else None,
            # Your own HSA money, offered only while the chosen plan has an HSA.
            "hsa": {"eligible": True, **hsa} if hsa else {"eligible": False},
            "espp_offered": fields.has("espp."),
            "savings_goal_per_check": profile["savings_goal_per_check"],
        },
        "ready": {
            "documents": len(documents),
            "fields_total": len(records),
            "fields_confirmed": sum(r["status"] == "confirmed" for r in records),
            "quiz": quiz_complete(profile),
        },
        "sections": sections,
        "checklist": checklist(fields, profile, documents, sections, health_plan, full and full["per_year"]),
    }
