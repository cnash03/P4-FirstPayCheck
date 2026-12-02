"""Write the stub JSON the app shows when the API is off.

    python -m api.make_stubs            # rewrite app/public/stubs/
    python -m api.make_stubs --check    # exit 1 if the files are out of date

Every file is a real API response for the three synthetic documents, all fields confirmed,
and the quiz answered like eval/profiles/default.json, so the numbers a stub screen shows are
calculator output. Rerun after changing the engine, the documents code or a route;
tests/api/test_stubs.py fails when the files are stale.
"""
import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "app" / "public" / "stubs"

QUIZ = {
    "filing_status": "single",
    "city": "Denver",
    "coverage": "employee_only",
    "doctor_visits": "rarely",
    "emergency_fund_months": 3,
    "student_loans": [{"balance": 25000, "rate_percent": 4.5, "term_years": 10, "type": "federal"}],
}
# With the API off, the 401(k) slider reads its stops from what-if-401k.json: one every
# STUB_STEP dollars a year, plus the two it can jump to, the full match and the IRS limit.
STUB_STEP = 1000
# The five Appendix A questions, which the chat panel offers as suggestions.
QUESTIONS = [
    "My offer says 90k. What actually hits my account every two weeks?",
    "Should I pick the high-deductible plan with an HSA or the PPO? I rarely see a doctor.",
    "The company matches 6% of my 401(k). Should I also open a Roth IRA, and which comes first?",
    "We can buy company stock at a 15% discount. Should I?",
    "I have student loans at 4.5%. Should I pay them off faster or invest?",
]
INGESTED_AT = "2027-01-04T00:00:00+00:00"   # fixed, so regenerating does not change the files


def build():
    """{file name: content} for every stub, from a throwaway store."""
    with tempfile.TemporaryDirectory() as folder:
        before = os.environ.get("FIRSTPAYCHECK_DATA_DIR")
        os.environ["FIRSTPAYCHECK_DATA_DIR"] = folder
        try:
            return _build()
        finally:
            if before is None:
                del os.environ["FIRSTPAYCHECK_DATA_DIR"]
            else:
                os.environ["FIRSTPAYCHECK_DATA_DIR"] = before


def _build():
    from fastapi.testclient import TestClient

    from .main import app
    from .security import api_token
    api = TestClient(app, base_url="http://localhost:8000", client=("127.0.0.1", 50000),
                     headers={"Authorization": f"Bearer {api_token()}"})

    def get(path, **params):
        response = api.get(path, params=params)
        response.raise_for_status()
        return response.json()

    api.post("/documents/samples").raise_for_status()
    ids = [f["id"] for f in get("/fields")]
    api.post("/fields/confirm", json={"fields": [{"id": i} for i in ids]}).raise_for_status()
    api.patch("/profile", json=QUIZ).raise_for_status()

    documents = [{**d, "ingested_at": INGESTED_AT} for d in get("/documents")]
    pages = {f"{d['doc']}:{n}": get(f"/documents/{d['doc']}/pages/{n}")
             for d in documents for n in range(1, d["n_pages"] + 1)}

    # Moving the 401(k) slider changes take-home and the split, and nothing else.
    choice = get("/plan")["controls"]["retirement_401k"]
    limit, full_match = choice["limit_per_year"], int(choice["full_match_per_year"])
    what_if = {}
    for dollars in sorted({*range(0, limit, STUB_STEP), full_match, limit}):
        plan = api.post("/plan/what-if", json={"retirement_401k_per_year": dollars}).json()
        what_if[str(dollars)] = {"controls": plan["controls"],
                                 "sections": {k: plan["sections"][k] for k in ("paycheck", "split")}}

    chat = []
    for question in QUESTIONS:
        with api.stream("POST", "/chat", json={"question": question}) as response:
            events = [json.loads(line[6:]) for line in response.iter_lines() if line.startswith("data: ")]
        chat.append({"question": question, "events": [e for e in events if e["type"] != "text"]})

    return {
        "disclaimer.json": get("/disclaimer"),
        "glossary.json": get("/glossary"),
        "quiz-options.json": get("/quiz/options"),
        "documents.json": documents,
        "fields.json": get("/fields"),
        "pages.json": pages,
        "profile.json": get("/profile"),
        "plan.json": get("/plan"),
        "what-if-401k.json": what_if,
        "chat.json": chat,
    }


def text(content):
    return json.dumps(content, indent=1, ensure_ascii=False) + "\n"


def stale(files):
    """Names of stub files that are missing or differ from what the API returns now."""
    return [name for name, content in files.items()
            if not (OUT / name).is_file() or (OUT / name).read_text() != text(content)]


def main():
    files = build()
    if sys.argv[1:] == ["--check"]:
        old = stale(files)
        if old:
            sys.exit("stale stubs: " + ", ".join(old) + "\nrun: python -m api.make_stubs")
        print(f"{len(files)} stub files are up to date")
        return
    OUT.mkdir(parents=True, exist_ok=True)
    for name, content in files.items():
        (OUT / name).write_text(text(content))
    print(f"wrote {len(files)} files to {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
