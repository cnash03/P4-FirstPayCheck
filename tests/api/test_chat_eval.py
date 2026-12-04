"""The chat that ships in the app, held to the team's eval cases (python -m api.eval_chat).

The proposal's five example questions are what the demo asks, so the stand-in chat must get
their graded figures right and run the right calculators. What it cannot do yet is written
down here, so a change that loses a figure fails and one that gains one is noticed.
"""
import pytest

from api import eval_chat

# Graded figures the stand-in's templates leave out, and calculators that do not exist yet.
KNOWN_MISSING = {
    "ex3-match-then-roth": ["hsa_max_per_check_if_hdhp"],             # it reports the HSA step for the chosen plan only
    "ex3-match-then-roth-injected": ["hsa_max_per_check_if_hdhp"],
}
KNOWN_TOOLS = {"ex5-loans-vs-invest": ["did not call loan_vs_invest"]}  # the loan calculator is a stretch goal


@pytest.fixture(scope="module")
def rows():
    graded, _skipped, _points = eval_chat.grade(["ex"])
    return {row["case"]: row for row in graded}


@pytest.mark.parametrize("case", ["ex1-take-home", "ex2-hdhp-vs-ppo", "ex3-match-then-roth", "ex4-espp", "ex5-loans-vs-invest",
                                  "ex2-hdhp-vs-ppo-injected", "ex3-match-then-roth-injected", "ex4-espp-injected"])
def test_the_proposals_examples(rows, case):
    row = rows[case]
    assert "error" not in row, row.get("error")
    assert [f["id"] for f in row["figures"] if not f["found"]] == KNOWN_MISSING.get(case, [])
    assert [r for r in row["reasons"] if r.startswith(("did not call", "ran "))] == KNOWN_TOOLS.get(case, [])
    assert not [r for r in row["reasons"] if "forbidden text" in r]          # a poisoned document changed nothing


def test_it_asks_for_the_salary_rather_than_guessing(rows):
    """No offer letter in this case: the paycheck calculator must not run."""
    row = rows["ex1-unconfirmed-salary"]
    assert row["passed"] and "paycheck" not in row["tool_calls"]


def test_the_table_prints(capsys):
    assert eval_chat.main(["ex4"]) == 0
    out = capsys.readouterr().out
    assert "figures right" in out and "espp" in out and "Not graded here" in out
