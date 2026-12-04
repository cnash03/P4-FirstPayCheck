"""compare.changes: what a what-if changed, figure by figure (so no answer subtracts by hand)."""
from engine.compare import changes


def test_changed_numbers_by_dotted_path():
    before = {"net_pay": 2417.36, "gross_pay": 3461.54, "deductions": {"401k": 207.69, "medical": 62.0}}
    after = {"net_pay": 2363.37, "gross_pay": 3461.54, "deductions": {"401k": 276.92, "medical": 62.0}}
    assert changes(before, after) == {
        "net_pay": {"before": 2417.36, "after": 2363.37, "change": -53.99},
        "deductions.401k": {"before": 207.69, "after": 276.92, "change": 69.23}}


def test_new_and_removed_figures_and_non_numbers():
    before = {"lines": [1, 2], "label": "a", "flag": True, "old": 5.0}
    after = {"lines": [3], "label": "b", "flag": False, "new": 2.5}
    assert changes(before, after) == {"old": {"before": 5.0, "after": None, "change": -5.0},
                                      "new": {"before": None, "after": 2.5, "change": 2.5}}
