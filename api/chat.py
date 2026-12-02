"""The chat stream, and a stub agent that stands in until agent/ lands.

THE CONTRACT. An agent is a function  agent(question, profile, db_path, history=()) -> iterator of
events. history is the conversation so far, oldest first: [{"role": "user" | "assistant", "content"}].
POST /chat sends each event to the browser as one server-sent event (`data: <json>`):

    {"type": "tool_call",   "id": "t1", "name": "search_documents", "args": {...}}
    {"type": "tool_result", "id": "t1", "name": "search_documents", "result": ...}
    {"type": "text",        "text": "a piece of the answer"}            # as many as it likes
    {"type": "done", "agent": "stub", "answer": "...", "tool_calls": [{"name", "args", "result"}],
     "citations": [{"doc", "page"}], "usage": [{"model", "input_tokens", "output_tokens"}]}
    {"type": "error", "message": "..."}                                # instead of done

`done` carries the same answer / tool_calls / usage that agent/run.py writes to --log for the
eval (eval/README.md), so one agent loop can feed both. Citations are written [<doc> p<page>]
in the text (docs/cite.py); the chat panel turns each into a link to the redacted page. Tool
names are the eval's: search_documents, paycheck, benefits_cost, contribution_order, espp.

THE STUB. No model. It picks an analysis by keywords, runs the same calculators the dashboard
does, and fills a fixed template with their output, so every dollar figure is a tool result.
A question that fits no analysis (a relocation letter, a bonus, an agreement) gets the
passages search_documents finds, quoted with their pages, and no interpretation.
To plug the real agent in, add it to AGENTS and set FIRSTPAYCHECK_AGENT to its name.
"""
import json
import os
import re
from pathlib import Path

import search
import store
from cite import parse_citations

from .plan import ESPP_EXAMPLE_PERCENT, FieldIndex, build_plan, espp_section

GLOSSARY = Path(__file__).resolve().parents[1] / "docs" / "glossary.json"

# Keywords that point at each analysis; the one with the most hits wins, earlier ones on a tie.
KEYWORDS = {
    "espp": ("stock", "espp", "discount", "shares"),
    "loans": ("loan", "debt"),
    "benefits": ("hdhp", "ppo", "high-deductible", "high deductible", "deductible", "health", "insurance",
                 "doctor", "hsa", "premium"),
    "contribution_order": ("401", "roth", "match", "ira", "retire", "which comes first"),
    "paycheck": ("take home", "take-home", "hits my account", "paycheck", "net pay", "every two weeks",
                 "per check", "withh", "my offer"),
}
ASKS_FOR_A_DEFINITION = re.compile(r"^\s*(what is|what's|what are|what does|define|explain)\b", re.I)
PER = {"weekly": "weekly", "biweekly": "biweekly", "semimonthly": "semimonthly", "monthly": "monthly"}
MISSING_TEXT = {
    "unconfirmed": "confirm {name} on the Documents screen",
    "not_found": "{name} is not in your documents, so type it in on the Documents screen or upload a document that states it",
    "quiz": "answer the {name} question in the quiz",
    "conflict": "your documents disagree on {name}, so correct one of them on the Documents screen or set it yourself there",
}
# What a missing value is called when talking to the person, rather than its field name.
MISSING_NAMES = {
    "offer.annual_salary": "your salary", "offer.pay_frequency": "how often you are paid", "offer.start_date": "your start date",
    "health.plan_type": "your health plans", "health.premium": "the premium", "health.deductible": "the deductible",
    "health.out_of_pocket_max": "the out-of-pocket maximum", "health.employer_hsa_contribution": "the company's HSA money",
    "retirement.match_tiers": "the 401(k) match", "espp.discount_percent": "the stock plan's discount",
    "espp.offering_period_months": "the stock plan's offering period", "espp.lookback": "whether the stock plan has a lookback",
    "rsu.grant": "your stock grant", "enrollment.deadline": "the enrollment deadline",
    "filing_status": "filing status", "city": "city", "coverage": "who is covered", "doctor_visits": "doctor visits",
    "emergency_fund_months": "emergency savings", "student_loans": "student loans",
}


def usd(amount):
    return f"-${abs(amount):,.2f}" if amount < 0 else f"${amount:,.2f}"


def pick_analysis(question):
    q = question.lower()
    hits = {name: sum(word in q for word in words) for name, words in KEYWORDS.items()}
    best = max(hits, key=hits.get)
    return best if hits[best] else None


def glossary_term(question):
    """The glossary entry a 'what is ...' question names, or None."""
    q = question.lower()
    best = None
    for entry in json.loads(GLOSSARY.read_text())["terms"]:
        for name in [entry["term"], *entry.get("aliases", [])]:
            if re.search(rf"\b{re.escape(name.lower())}\b", q) and (best is None or len(name) > len(best[0])):
                best = (name, entry)
    return best[1] if best else None


def cited(section, name, plan=None):
    """' [doc pN]' for the first confirmed field of that name a section used, or ''."""
    for i in section.get("inputs", []):
        if i["name"] == name and (plan is None or i.get("plan") == plan) and i.get("cite"):
            return " " + i["cite"]
    return ""


def what_is_missing(section):
    todo = []
    for m in section.get("missing", []):
        name = MISSING_NAMES.get(m["name"], m["name"].replace("_", " ")) + (f" for {m['plan']}" if m.get("plan") else "")
        line = MISSING_TEXT[m["reason"]].format(name=name)
        if line not in todo:
            todo.append(line)
    if section["status"] == "error":
        todo.append(section["message"])
    return "I can't run the numbers yet. First: " + "; ".join(line[0].upper() + line[1:] for line in todo) + "."


# ---- one template per analysis: every number is read from a calculator result ----

def paycheck_text(plan):
    section = plan["sections"]["paycheck"]
    r = section["result"]
    lines = [f"Here is one {PER[r['pay_frequency']]} check, line by line (paycheck calculator, {r['tax_year']} tables).",
             f"- Gross pay: {usd(r['gross_pay'])}{cited(section, 'offer.annual_salary')}"]
    for line in r["lines"]:
        where = cited(section, "health.premium") if line["id"] == "medical" else ""
        lines.append(f"- {line['label']}: {usd(-line['amount'])}{where}")
    lines.append(f"Net pay: {usd(r['net_pay'])}.")
    if r["net_pay_without_monthly_local_tax"] != r["net_pay"]:
        lines.append(f"On checks without the monthly city tax it is {usd(r['net_pay_without_monthly_local_tax'])}.")
    return "\n".join(lines + r["notes"][:1])


def benefits_text(plan):
    section = plan["sections"]["benefits"]
    r = section["result"]
    lines = ["Yearly cost of each plan: premiums, plus what you pay for care, minus company HSA money "
             "(benefits_cost calculator)."]
    for p in r["plans"]:
        made_of = f"{usd(p['premiums_per_year'])} a year in premiums"
        if p["employer_hsa_per_year"]:
            made_of += f", less {usd(p['employer_hsa_per_year'])} the company puts in your HSA"
        lines.append(f"- {p['name']}: {usd(p['low_use_year'])} in a low-use year, {usd(p['high_use_year'])} in a "
                     f"high-use year ({made_of}){cited(section, 'health.premium', p['name'])}")
    lines.append(f"Lowest in a low-use year: {r['cheapest_low_use']}. Lowest in a high-use year: {r['cheapest_high_use']}.")
    if "hsa" in r:
        h = r["hsa"]
        lines.append(f"HSA on the {h['plan']}: you can add {usd(h['own_room_per_year'])} a year of your own "
                     f"({usd(h['own_room_per_check'])} a check); filling it through payroll saves about "
                     f"{usd(h['tax_savings_at_max'])} in tax{cited(section, 'health.employer_hsa_contribution')}.")
    return "\n".join(lines + r["notes"])


def order_text(plan):
    section = plan["sections"]["contribution_order"]
    r = section["result"]
    lines = [f"The match is {r['match_percent_of_pay']:g}% of pay when you put in "
             f"{r['full_match_contribution_percent']:g}%{cited(section, 'retirement.match_tiers')}: "
             f"{usd(r['match_per_check'])} a check, {usd(r['match_per_year'])} a year.",
             "Where each saved dollar goes first, per check (contribution_order calculator):"]
    for s in r["steps"]:
        lines.append(f"{s['step']}. {s['label']}: {usd(s['per_check'])}" + (f" ({s['note']})" if s.get("note") else ""))
    if r["left_over_per_check"]:
        lines.append(f"Left over: {usd(r['left_over_per_check'])} a check.")
    return "\n".join(lines + r["warnings"])


def espp_text(section):
    r = section["result"]
    lines = [f"At {r['contribution_percent']:g}% of pay you put in {usd(r['per_check'])} a check, "
             f"{usd(r['per_offering_period'])} per {r['offering_period_months']:g}-month offering period "
             f"(espp calculator){cited(section, 'espp.discount_percent')}.",
             f"The discount is a built-in gain of {usd(r['built_in_gain_per_period'])} per period, "
             f"{r['built_in_return_percent']:g}% on the money in, if the price does not move.",
             "Before you decide:"]
    lines += [f"- {c['message']}" for c in r["cautions"]]
    return "\n".join(lines + [r["rule_of_thumb"]])


def loans_text(plan):
    split, order = plan["sections"]["split"], plan["sections"]["contribution_order"]
    loans = split["result"]["loans"]
    if not loans:
        return "Your profile has no student loans, so there is nothing to compare.\n" + order_text(plan)
    lines = ["Always make the minimum payments (paycheck_split calculator):"]
    lines += [f"- {usd(l['balance'])} at {l['rate_percent']:g}%: {usd(l['payment_per_month'])} a month, "
              f"{usd(l['payment_per_check'])} a check" for l in loans]
    lines.append("Past the minimum, compare each loan's rate with what the same dollar earns elsewhere. "
                 "The 401(k) match comes first: no loan rate beats it.")
    tiers = next((i["value"] for i in order.get("inputs", []) if i["name"] == "retirement.match_tiers"), [])
    if len(tiers) == 1:   # one rate, so it can be said in one line; the document's own figure, not a calculation
        lines.append(f"The company adds {tiers[0]['match_percent']:g}% on top of each dollar you put in up to the match.")
    return "\n".join(lines) + "\n" + order_text(plan)


TEMPLATES = {
    "paycheck": ("paycheck", paycheck_text),
    "benefits": ("benefits", benefits_text),
    "contribution_order": ("contribution_order", order_text),
    "loans": ("contribution_order", loans_text),
}


def stub_agent(question, profile, db_path, history=()):
    """Keyword routing + the dashboard's calculators + a template. See the module docstring.
    Each question stands alone, so the history is not used."""
    calls = []

    def tool(name, args, result):
        call_id = f"t{len(calls) + 1}"
        calls.append({"name": name, "args": args, "result": result})
        yield {"type": "tool_call", "id": call_id, "name": name, "args": args}
        yield {"type": "tool_result", "id": call_id, "name": name, "result": result}

    def answer(text):
        for piece in re.findall(r"\S+\s*", text):
            yield {"type": "text", "text": piece}
        yield {"type": "done", "agent": "stub", "answer": text, "tool_calls": calls,
               "citations": parse_citations(text), "usage": []}

    if ASKS_FOR_A_DEFINITION.search(question) and (entry := glossary_term(question)):
        yield from answer(f"{entry['term']}: {entry['definition']}")
        return
    hits = search.search_documents(question, db_path=db_path)
    yield from tool("search_documents", {"query": question}, hits)
    analysis = pick_analysis(question)
    if analysis is None:
        if hits:   # nothing to calculate: show what the documents say, word for word
            yield from answer("From your documents (matched words are in brackets):\n"
                              + "\n".join(f"- {hit['snippet']} {hit['cite']}" for hit in hits))
        else:
            yield from answer("I can answer questions about your take-home pay, the health plans, the 401(k) match "
                              "and Roth IRA order, the stock purchase plan, and student loans versus investing.")
        return

    records = store.get_fields(db_path=db_path)
    plan = build_plan(profile, records, store.list_documents(db_path))

    if analysis == "espp":
        section = plan["sections"]["espp"]
        intro = ""
        if section["status"] == "ok" and profile["espp_percent"] == 0:   # not enrolled: show the example rate
            section = espp_section(FieldIndex(records), profile, percent=ESPP_EXAMPLE_PERCENT)
            intro = f"You have not set a contribution, so this uses {ESPP_EXAMPLE_PERCENT}% of pay as an example.\n"
        sections, write = [section], lambda: intro + espp_text(section)
    else:
        key, template = TEMPLATES[analysis]
        sections = [plan["sections"][key]] + ([plan["sections"]["split"]] if analysis == "loans" else [])
        write = lambda: template(plan)

    for section in sections:
        if section["status"] != "ok":
            yield from answer(what_is_missing(section))
            return
        yield from tool(section["calculator"], section["args"], section["result"])
    yield from answer(write())


def claude_agent(question, profile, db_path, history=()):
    """The real agent (agent/loop.py): Haiku 5.5 calling the calculators. Imported here, not at
    the top, because agent/ imports this module."""
    from agent.loop import chat_agent
    yield from chat_agent(question, profile, db_path, history)


AGENTS = {"stub": stub_agent, "claude": claude_agent}


def events(question, profile, db_path, history=()):
    """The chosen agent's events; any failure becomes one error event."""
    agent = AGENTS[os.environ.get("FIRSTPAYCHECK_AGENT", "stub")]
    try:
        yield from agent(question, profile, db_path, history=history)
    except Exception as error:   # the stream has started, so report it in-band
        yield {"type": "error", "message": f"{type(error).__name__}: {error}"}


def sse(event_stream):
    """Encode events as server-sent events."""
    for event in event_stream:
        yield f"data: {json.dumps(event)}\n\n"
