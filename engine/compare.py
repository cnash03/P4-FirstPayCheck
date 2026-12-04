"""What a what-if changed: every figure that differs between two calculator results.

The agent answers "how much will going to 8% lower my check?" from this, so no answer has to
subtract two figures by hand.
"""
from .money import cents


def _figures(result, prefix=""):
    """{dotted path: number} for every number in nested dicts (lists and flags are left out)."""
    out = {}
    for key, value in result.items():
        path = f"{prefix}{key}"
        if isinstance(value, dict):
            out.update(_figures(value, f"{path}."))
        elif isinstance(value, (int, float)) and not isinstance(value, bool):
            out[path] = value
    return out


def changes(before, after):
    """{path: {"before", "after", "change"}} for each number that differs; a figure only one side
    has shows None on the other. change is after - before, in cents."""
    old, new = _figures(before), _figures(after)
    out = {}
    for path in [*old, *(p for p in new if p not in old)]:
        b, a = old.get(path), new.get(path)
        if b != a:
            out[path] = {"before": b, "after": a, "change": cents((a or 0) - (b or 0))}
    return out
