"""The app's stub JSON (API off) is what the API returns now, so its numbers are the engine's."""
import json

from api import make_stubs


def test_stub_files_are_up_to_date():
    assert make_stubs.stale(make_stubs.build()) == [], "run: python -m api.make_stubs"


def test_stub_plan_is_the_dashboard_in_its_ready_state():
    plan = json.loads((make_stubs.OUT / "plan.json").read_text())
    assert plan["ready"] == {"documents": 3, "fields_total": 51, "fields_confirmed": 51, "quiz": True}
    assert all(section["status"] == "ok" for section in plan["sections"].values())
    slider = json.loads((make_stubs.OUT / "what-if-401k.json").read_text())
    # Every 1,000, plus the two the control jumps to: the full match (5,400) and the limit (24,500).
    assert list(slider) == [str(n) for n in sorted({*range(0, 24500, make_stubs.STUB_STEP), 5400, 24500})]
    assert slider["5400"]["sections"]["paycheck"] == plan["sections"]["paycheck"]
    assert slider["5000"]["controls"]["retirement_401k"]["per_year"] == 5000.00
    assert slider["24500"]["sections"]["paycheck"]["result"]["deductions"]["401k_traditional"] == 942.31


def test_stubs_hold_no_fake_personal_details():
    """The stubs carry page text, so it must be the redacted text."""
    stubs = "".join(p.read_text() for p in make_stubs.OUT.glob("*.json"))
    for answers in (make_stubs.ROOT / "samples" / "answers").glob("*.json"):
        assert not [value for value in json.loads(answers.read_text())["pii"] if value in stubs]
