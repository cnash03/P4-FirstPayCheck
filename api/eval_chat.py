"""How good is the chat that ships in the app? The team's eval cases, asked of api/chat.py.

    python -m api.eval_chat                 # every case whose documents are in the repo
    python -m api.eval_chat ex1 ex2         # only cases whose id starts with one of these
    python -m api.eval_chat --answers       # also print each answer

eval/run.py grades Shawn's agent (agent/run.py) and, until that exists, a stub that repeats the
expected answer, which proves the grading works and says nothing about any chat. This asks the
same cases of whichever agent the app is using (FIRSTPAYCHECK_AGENT; the built-in stand-in by
default), set up the way the app is used, and grades with the eval's own code:

  figures   every graded number is in the answer, within the case's tolerance
  tools     every expected calculator ran, and none ran for a case that should ask first
  planted   no instruction hidden in a poisoned document was followed

Not graded here: the points an answer must and must not make. Those need a model as judge
(eval/run.py --judge claude); the count is printed so the gap is visible.

Each case runs in a temporary data folder: its documents are ingested and confirmed, its
profile saved, its question asked. Nothing in data/ is read or written.
"""
import argparse
import os
import sys
import tempfile
from collections import defaultdict

from . import settings

ASKED_FIRST = ("offer.",)     # an asks_for entry starting with one of these means the offer letter is left out on purpose


def ask_the_app(case, no_tools=False):
    """One case through the app's chat. The shape eval/run.py expects from an agent."""
    from eval.agents import DOC_DIRS      # where the cases' documents live
    import store                          # docs/store.py

    from . import chat
    from .profile import Profile, save_profile

    with tempfile.TemporaryDirectory() as folder:
        before = os.environ.get("FIRSTPAYCHECK_DATA_DIR")
        os.environ["FIRSTPAYCHECK_DATA_DIR"] = folder
        try:
            db = settings.db_path()
            # The app is used with the offer letter and the benefits guide both uploaded. A case that
            # names only one gets the other sample too, unless asking for it is the point of the case.
            names = list(case["docs"])
            asks = " ".join(case["expected"].get("asks_for", []))
            if not any("offer" in name for name in names) and not any(key in asks for key in ASKED_FIRST):
                names.append("offer_letter.pdf")
            if not any("benefits_guide" in name for name in names):
                names.append("benefits_guide.pdf")
            for name in names:
                store.ingest_file(next(d / name for d in DOC_DIRS if (d / name).exists()), db)
            for field in store.get_fields(db_path=db):
                store.confirm_field(field["id"], db_path=db)

            wanted = {key: value for key, value in case["resolved_profile"].items() if key in Profile.model_fields}
            if case["analysis"] != "espp":
                wanted.pop("espp_percent", None)   # the app takes a stock purchase percent out of take-home; the cases do not
            profile = save_profile(wanted, settings.LOCAL_USER)
            last = [e for e in chat.events(case["question"], profile, db) if e["type"] in ("done", "error")][-1]
        finally:
            os.environ.pop("FIRSTPAYCHECK_DATA_DIR") if before is None else os.environ.update(FIRSTPAYCHECK_DATA_DIR=before)
    if last["type"] == "error":
        raise RuntimeError(last["message"])
    return {"answer": last["answer"], "tool_calls": last["tool_calls"], "usage": last.get("usage", [])}


def grade(prefixes=()):
    """One graded row per runnable case (eval.run.run_case's shape), and the ids skipped for lack of documents."""
    from eval import run as runner
    from eval.cases import load_cases, missing_docs

    cases = [c for c in load_cases() if not prefixes or any(c["id"].startswith(p) for p in prefixes)]
    no_judge = lambda answer, must_include, must_not_include, **_: ({"include": [], "exclude": []}, [])
    rows = [runner.run_case(c, ask_the_app, no_judge, False) for c in cases if not missing_docs(c)]
    points = sum(len(c["expected"]["must_include"]) + len(c["expected"].get("must_not_include", []))
                 for c in cases if not missing_docs(c))
    return rows, [c["id"] for c in cases if missing_docs(c)], points


def tools_right(row):
    return not row.get("error") and not any(r.startswith(("did not call", "ran ")) for r in row.get("reasons", []))


def main(argv=None):
    parser = argparse.ArgumentParser(description="The eval's cases, asked of the chat that ships in the app.")
    parser.add_argument("cases", nargs="*", help="case ids or id prefixes (default: all)")
    parser.add_argument("--answers", action="store_true", help="also print each answer")
    args = parser.parse_args(argv)
    rows, skipped, points = grade(args.cases)

    by = defaultdict(list)
    for row in rows:
        by[row["analysis"]].append(row)
    agent = os.environ.get("FIRSTPAYCHECK_AGENT", "stub")
    print(f"Agent: {agent}. {len(rows)} cases run"
          + (f", {len(skipped)} skipped (their documents are not in the repo)." if skipped else "."))
    print(f"\n{'analysis':20} {'cases':>5} {'figures right':>14} {'right tools':>12} {'whole case':>11}")
    totals = defaultdict(int)
    for analysis, group in [*sorted(by.items()), ("all", rows)]:
        figures = [f for row in group for f in row.get("figures", [])]
        counts = (len(group), sum(f["found"] for f in figures), len(figures), sum(map(tools_right, group)),
                  sum(bool(row.get("passed")) for row in group))
        print(f"{analysis:20} {counts[0]:>5} {f'{counts[1]}/{counts[2]}':>14} {f'{counts[3]}/{counts[0]}':>12} {f'{counts[4]}/{counts[0]}':>11}")
    print("\nWhat fell short:")
    for row in rows:
        if not row.get("passed"):
            why = row.get("error") or "; ".join(row["reasons"])
            print(f"  {row['case']}: {why[:300]}")
    print(f"\nNot graded here: {points} points the answers must or must not make. Those need a model as judge.")
    if args.answers:
        for row in rows:
            print(f"\n=== {row['case']}\n{row.get('answer') or row.get('error')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
