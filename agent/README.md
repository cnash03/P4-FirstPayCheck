# agent/

Haiku 5.5 answering a new hire's questions by calling the engine's calculators on their own
documents. Owner: Shawn. Design: [DESIGN.md](DESIGN.md). Build plan: [PLAN.md](PLAN.md).

## Run it

```bash
export ANTHROPIC_API_KEY=...        # real runs call the Claude API and cost tokens
python agent/run.py "My offer says 90k. What actually hits my account every two weeks?" \
    --docs samples/ --profile eval/profiles/default.json --log run.json
```

| Flag | What it does |
|---|---|
| `--docs <folder>` | The PDFs directly inside are parsed, redacted and read into a temporary store. Every value read counts as confirmed (as if checked on the Documents screen). |
| `--profile <json>` | Quiz answers and choices, the app's or the eval's shape. Without it, nothing is answered and the agent asks. |
| `--log <json>` | Where the result goes. Default: `$FIRSTPAYCHECK_AGENT_LOG_DIR` or `data/agent_logs/<time>.json` (git-ignored). |
| `--no-tools` | The baseline: same model, the redacted pages in the prompt, no calculators. |
| `--unconfirmed` | Leave the values unconfirmed, to see the agent ask instead of calculate. |

The log, which `eval/run.py` reads:

```json
{
  "answer": "text shown to the new hire",
  "tool_calls": [{"name": "paycheck", "args": {}, "result": {"status": "ok", "result": {}}}],
  "blocked_calls": [{"name": "paycheck", "args": {}, "result": {"status": "blocked", "missing": []}}],
  "citations": [{"doc": "offer_letter.pdf", "page": 1}],
  "usage": [{"model": "claude-haiku-5-5", "input_tokens": 1234, "output_tokens": 210,
             "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0}],
  "model": "claude-haiku-5-5"
}
```

`tool_calls` lists the calls that ran: `search_documents`, and calculators that returned a result.
`blocked_calls` lists calculator attempts that didn't: waiting on a missing, unconfirmed or
disputed value, refused by the calculator, or an argument the tools refused. So for a case that
must ask, "no calculator ran" means exactly that. One `usage` entry per model call.

Exit codes: 0 answered, 1 no answer (the reason is on stderr; no log is written), 2 bad arguments.

## In the app

```bash
FIRSTPAYCHECK_AGENT=claude uvicorn api.main:app
```

The chat panel then uses this agent instead of the rule-based stand-in (`api/chat.py`).

## How it stays right

- **If a tool covers a number, the agent uses the tool.** The calculator tools are plan-backed
  (`tools.py`): they read confirmed values and the profile through `api/plan.py`, so a figure is
  the dashboard's own.
- **Ask, don't guess.** A missing value comes back `blocked` with a plain label ("your salary"),
  and the prompt says to ask for it. The model can only pass what-if choices (401(k) percent,
  health plan, ...), never a document value, and a what-if can't fill in an unanswered quiz
  question or name a plan that doesn't exist.
- **Other offers are the person's numbers.** `offer_compare` takes offers as the person describes
  them and labels the result that way. Take-home is only figured in Colorado (the only tax tables
  here); elsewhere it compares pay before tax and says so.
- **Documents are data.** Only redacted page text reaches the model, and the prompt says to
  ignore instructions inside it.

## Tests

`pytest tests/agent` runs everything with a scripted `FakeClient` (`fake.py`): no API calls.
`FIRSTPAYCHECK_FAKE_CLIENT=<turns.json>` makes `run.py` use it too.
