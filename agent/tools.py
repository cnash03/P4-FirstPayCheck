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

import agent  # noqa: F401  (docs/ on sys.path)
import search
import store
from api.chat import MISSING_NAMES
from api.plan import FieldIndex, build_plan, loan_vs_invest_section, typed_records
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
SECTIONS = {"paycheck": "paycheck", "benefits_cost": "benefits", "contribution_order": "contribution_order",
            "espp": "espp"}
FOR_MODEL = ("status", "calculator", "result", "highlight", "example", "inputs", "missing", "message", "what_if")


def _schema(name, description, properties):
    return {"name": name, "description": description,
            "input_schema": {"type": "object", "properties": properties, "required": [],
                             "additionalProperties": False}}


DEFINITIONS = [search.SEARCH_TOOL] + [_schema(name, *spec) for name, spec in CALCULATORS.items()]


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

        records = store.get_fields(db_path=self.db_path)
        if "health_plan" in args:
            names = FieldIndex(records, typed_records(self.profile)).medical_plans()
            if args["health_plan"] not in names:
                raise ToolError(f"no health plan is named {args['health_plan']!r}; the plans are: "
                                + ", ".join(names))

        changes = dict(args)
        if "retirement_401k_percent" in args and "retirement_401k_per_year" not in args:
            changes["retirement_401k_per_year"] = None   # dollars win over a percent in build_plan
        try:
            profile = merged(self.profile, changes)
        except ValidationError as error:
            raise ToolError("; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in error.errors()))

        if name == "loan_vs_invest":
            section = loan_vs_invest_section(FieldIndex(records, typed_records(profile)), profile)
        else:
            plan = build_plan(profile, records, store.list_documents(self.db_path))
            section = plan["sections"][SECTIONS[name]]
        section = dict(section)
        if args:
            section["what_if"] = args
        return section

    def _search(self, args):
        unknown = sorted(set(args) - {"query", "k", "doc"})
        if unknown or not isinstance(args.get("query"), str) or not args["query"].strip():
            raise ToolError("search_documents takes a non-empty query, and optionally k and doc")
        return search.search_documents(args["query"], k=args.get("k", 3), doc=args.get("doc"), db_path=self.db_path)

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
