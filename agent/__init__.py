"""FirstPaycheck agent: Haiku 5.5 in a tool-calling loop over the engine's calculators.

    python agent/run.py "<question>" --docs samples/ --profile eval/profiles/default.json

The tools are plan-backed (agent/tools.py): they read confirmed document values and the profile
through api/plan.py, so a figure is the dashboard's own and a missing value blocks the
calculation. Design: agent/DESIGN.md.
"""
import api  # noqa: F401  (puts docs/ on sys.path, so `store`, `search` and `cite` import by name)
