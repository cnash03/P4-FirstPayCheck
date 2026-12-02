"""The agent's tools: document search, and the calculators the dashboard uses.

Each calculator tool is plan-backed: it reads the confirmed document values and the profile
through api/plan.py, the same path the dashboard takes, and returns that section unchanged. So:

  - a figure is the calculator's own and matches the screen;
  - a value that is missing, unconfirmed or disputed blocks the calculation, and the section says
    what it waits on ({"status": "blocked", "missing": [...]}), so the agent asks for it;
  - the model can only pass the choices a person can change (a what-if), never a document value
    such as salary, and a what-if can't fill in a quiz answer the person never gave.

A what-if is applied to a copy of the profile; nothing is saved.
"""
from pydantic import ValidationError

from engine import compare
from engine.offer_compare import offer_compare

import agent  # noqa: F401  (docs/ on sys.path)
import search
import store
from api.chat import MISSING_NAMES
from api.plan import HSA_PLAN_TYPE, FieldIndex, build_plan, loan_vs_invest_section, typed_records
from api.profile import QUIZ_KEYS, merged


class ToolError(Exception):
    """The call can't run as asked: an unknown tool or argument, or a value that isn't allowed.
    The loop sends the message back to the model as an error result."""


PLAN = {"type": "string", "description": "A health plan's exact name, as the documents write it."}
PERCENT = {"type": "number", "minimum": 0, "maximum": 100}

# name -> (description, properties). Property names are profile keys.
CALCULATORS = {
    "paycheck": (
        "Take-home pay per check, line by line: gross pay, 401(k), health premium, HSA, stock plan, "
        "federal and Colorado withholding, Social Security, Medicare, FAMLI, city tax, net pay. "
        "Use for take-home, withholding, or how a choice changes a check. Pass an argument only "
        "for a what-if the person asked about.",
        {"health_plan": PLAN,
         "retirement_401k_percent": {**PERCENT, "description": "What-if: 401(k) as % of pay."},
         "retirement_401k_per_year": {"type": "number", "minimum": 0, "description": "What-if: 401(k) in usd a year."},
         "retirement_401k_type": {"type": "string", "enum": ["traditional", "roth"]},
         "espp_percent": {**PERCENT, "description": "What-if: stock purchase plan, % of pay."},
         "hsa_per_year": {"type": "number", "minimum": 0, "description": "What-if: own HSA money, usd a year."}}),
    "benefits_cost": (
        "Yearly cost of each health plan in a low-use and a high-use year (premiums, deductible, "
        "out-of-pocket maximum, company HSA money), the HSA tax saving, and the plan that fits the "
        "person's doctor-visits answer. Use for choosing a health plan.",
        {"coverage": {"type": "string", "enum": ["employee_only", "employee_spouse", "employee_children", "family"]},
         "doctor_visits": {"type": "string", "enum": ["rarely", "a_few_times", "often"]}}),
    "contribution_order": (
        "Where saved dollars go first, in dollars per check: emergency fund, 401(k) up to the full "
        "match, HSA, Roth IRA, extra 401(k); the company match per check and per year. Use for the "
        "401(k) match, Roth IRA, or what to save first. Also use with loan_vs_invest for loan questions.",
        {"savings_goal_per_check": {"type": "number", "minimum": 0, "description": "What-if: usd saved per check."},
         "health_plan": PLAN,
         "emergency_fund_months": {"type": "number", "minimum": 0}}),
    "espp": (
        "The employee stock purchase plan: money in per check and per period, the built-in gain from "
        "the discount, and hard_case_triggers (holding period, no emergency fund) that rule out "
        "saying 'always buy'. When the person isn't enrolled, an example rate is shown.",
        {"espp_percent": {**PERCENT, "description": "What-if: % of pay."}}),
    "loan_vs_invest": (
        "Student loans against investing: each loan's minimum payment a month and a check, the "
        "401(k) match's instant return, each loan's rate against an assumed long-run return (not "
        "guaranteed), the emergency-fund check, the order money goes in, and the interest deduction. "
        "Always call contribution_order too, for the dollar amounts of the savings steps.",
        {}),
}
OFFER = {"type": "object", "additionalProperties": False, "required": ["annual_salary"], "properties": {
    "name": {"type": "string", "description": "What the person calls this offer, e.g. the company."},
    "annual_salary": {"type": "number", "minimum": 0, "description": "Base pay, usd a year."},
    "state": {"type": "string", "description": "Two-letter state where the job is, e.g. CO or CA."},
    "city": {"type": "string"},
    "pay_frequency": {"type": "string", "enum": ["weekly", "biweekly", "semimonthly", "monthly"]},
    "rsu_per_year": {"type": "number", "minimum": 0, "description": "Stock (RSUs) vesting a year, usd."},
    "sign_on_bonus": {"type": "number", "minimum": 0, "description": "One-time sign-on bonus, usd."},
    "employer_401k_per_year": {"type": "number", "minimum": 0,
                               "description": "Money the employer puts in the 401(k) a year, usd, not a match."}}}
OFFER_COMPARE = {
    "name": "offer_compare",
    "description": "Compare job offers the person describes (in their words or from offer letters): totals "
                   "before tax in the first year and later years, take-home per check for an offer in Colorado "
                   "(no take-home elsewhere: no tax tables), the difference between the first two, and cautions "
                   "on stock, sign-on bonuses and employer 401(k) money. Pass each offer's numbers exactly as the "
                   "person gave them; ask for any you need (salary, state) rather than assuming.",
    "input_schema": {"type": "object", "additionalProperties": False, "required": ["offers"], "properties": {
        "offers": {"type": "array", "items": OFFER, "minItems": 1, "maxItems": 4}}},
}
SECTIONS = {"paycheck": "paycheck", "benefits_cost": "benefits", "contribution_order": "contribution_order",
            "espp": "espp"}
FOR_MODEL = ("status", "calculator", "result", "highlight", "example", "hsa", "inputs", "missing", "message",
             "what_if", "changes", "source")


def _schema(name, description, properties):
    return {"name": name, "description": description,
            "input_schema": {"type": "object", "properties": properties, "required": [],
                             "additionalProperties": False}}


DEFINITIONS = [search.SEARCH_TOOL] + [_schema(name, *spec) for name, spec in CALCULATORS.items()] + [OFFER_COMPARE]


class ToolBox:
    """Runs the agent's tools for one person: their profile and their store."""

    def __init__(self, profile, db_path):
        self.profile, self.db_path = profile, db_path

    def definitions(self):
        return DEFINITIONS

    def run(self, name, args):
        """The tool's result. Raises ToolError when the call can't run as asked."""
        args = dict(args or {})
        if name == "search_documents":
            return self._search(args)
        if name == "offer_compare":
            return self._offer_compare(args)
        if name not in CALCULATORS:
            raise ToolError(f"there is no tool named {name!r}")
        allowed = CALCULATORS[name][1]
        unknown = sorted(set(args) - set(allowed))
        if unknown:
            raise ToolError(f"{name} takes no argument {', '.join(unknown)}; it takes: {', '.join(allowed) or 'none'}")
        for key in args:
            if key in QUIZ_KEYS and self.profile.get(key) is None:
                raise ToolError(f"{key} is not answered yet, so it can't be changed in a what-if; "
                                f"ask the person to answer the {key} question first")

        if "retirement_401k_percent" in args and "retirement_401k_per_year" in args:
            raise ToolError("pass one of retirement_401k_percent or retirement_401k_per_year, not both")

        records = store.get_fields(db_path=self.db_path)
        fields = FieldIndex(records, typed_records(self.profile))
        if "health_plan" in args and args["health_plan"] not in fields.medical_plans():
            raise ToolError(f"no health plan is named {args['health_plan']!r}; the plans are: "
                            + ", ".join(fields.medical_plans()))

        changes = dict(args)
        if "retirement_401k_percent" in args:
            changes["retirement_401k_per_year"] = None   # dollars win over a percent in build_plan
        try:
            profile = merged(self.profile, changes)
        except ValidationError as error:
            raise ToolError("; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in error.errors()))

        section, plan = self._section(name, profile, records)
        if not args:
            return section
        # A what-if must change what it says it changes; build_plan quietly leaves out an ESPP
        # over the plan's cap and HSA money on a plan without an HSA, so refuse those here.
        if plan and "espp_percent" in args and plan["sections"]["espp"]["status"] == "error":
            raise ToolError(plan["sections"]["espp"]["message"])
        if plan and "hsa_per_year" in args and not plan["controls"]["hsa"]["eligible"]:
            with_hsa = [n for n in fields.medical_plans()
                        if (r := fields.find("health.plan_type", n)) and r["value"] == HSA_PLAN_TYPE]
            raise ToolError(f"the plan in this what-if ({plan['controls']['health_plan']}) has no HSA; "
                            f"pass health_plan as one that has: {', '.join(with_hsa) or 'none of the plans do'}")
        section["what_if"] = args
        before, _ = self._section(name, self.profile, records)
        if section["status"] == "ok" and before["status"] == "ok":
            section["changes"] = compare.changes(before["result"], section["result"])
        return section

    def _section(self, name, profile, records):
        """(the tool's section for this profile, the whole plan or None)."""
        if name == "loan_vs_invest":
            return dict(loan_vs_invest_section(FieldIndex(records, typed_records(profile)), profile)), None
        plan = build_plan(profile, records, store.list_documents(self.db_path))
        section = dict(plan["sections"][SECTIONS[name]])
        if name == "paycheck" and plan["controls"]["hsa"]["eligible"]:
            section["hsa"] = plan["controls"]["hsa"]   # says when your HSA money was held to the IRS limit
        return section, plan

    def _offer_compare(self, args):
        """Offers as the person describes them: their numbers are the input, labelled as theirs."""
        offers = args.get("offers")
        allowed = set(OFFER["properties"])
        if set(args) != {"offers"} or not isinstance(offers, list) or not offers:
            raise ToolError("offer_compare takes offers: a list of 1 to 4 offers, each with annual_salary")
        for offer in offers:
            if not isinstance(offer, dict) or "annual_salary" not in offer:
                raise ToolError("each offer needs annual_salary (usd a year); ask the person for it")
            unknown = sorted(set(offer) - allowed)
            if unknown:
                raise ToolError(f"an offer takes no {', '.join(unknown)}; it takes: {', '.join(sorted(allowed))}")
        filing_status = self.profile.get("filing_status")
        if filing_status is None:
            return {"status": "blocked", "calculator": "offer_compare",
                    "missing": [{"reason": "quiz", "name": "filing_status"}]}
        try:
            result = offer_compare(offers, filing_status)
        except (ValueError, TypeError) as error:
            raise ToolError(str(error))
        return {"status": "ok", "calculator": "offer_compare", "result": result,
                "source": "as the person described them"}

    def _search(self, args):
        unknown = sorted(set(args) - {"query", "k", "doc"})
        k, doc = args.get("k", 3), args.get("doc")
        if (unknown or not isinstance(args.get("query"), str) or not args["query"].strip()
                or isinstance(k, bool) or not isinstance(k, int) or not 1 <= k <= 10
                or not (doc is None or isinstance(doc, str))):
            raise ToolError("search_documents takes a non-empty query, optionally k (1 to 10) and doc (a document name)")
        return search.search_documents(args["query"], k=k, doc=doc, db_path=self.db_path)

    @staticmethod
    def for_model(result):
        """What goes back to the model: the section without its raw arguments, and each missing
        value with the plain name to ask for it by. Search results go back as they are."""
        if not isinstance(result, dict) or "status" not in result:
            return result
        out = {k: result[k] for k in FOR_MODEL if k in result}
        if "missing" in out:
            out["missing"] = [{**m, "label": MISSING_NAMES.get(m["name"], m["name"])} for m in out["missing"]]
        return out
