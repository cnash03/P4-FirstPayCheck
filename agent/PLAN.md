# Agent Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `agent/` answers the new hire's questions with Haiku 5.5 calling plan-backed calculator tools, behind the eval's CLI and the app's chat contract, plus the `loan_vs_invest` calculator Example 5 needs.

**Architecture:** `agent/tools.py` turns each calculator into a tool that reads confirmed fields and the profile through `api/plan.py` (what-if arguments are in-memory profile changes). `agent/loop.py` runs a manual Messages API loop and yields the chat events. `agent/run.py` builds a temporary store from `--docs` and writes the eval's log.

**Tech Stack:** Python 3.12, `anthropic` 2.x (in requirements), pytest, SQLite store from `docs/`.

**Spec:** `agent/DESIGN.md`

## Global Constraints

- Model `claude-haiku-5-5`; `output_config={"effort": "medium"}`; `max_tokens=16000`; at most 8 model calls per run.
- Tool names exactly: `search_documents`, `paycheck`, `benefits_cost`, `contribution_order`, `espp`, `loan_vs_invest`.
- If a tool covers a number, the agent uses the tool; a number no tool computes needs a `[doc pN]` citation or a named rule.
- No math outside `engine/`; every rate and limit from `config/tax_2026.json` (the guard in `engine/tests/test_config.py` allows only literals `{0, 1, 4, 12, 100}` in engine code).
- `pytest` never calls the API: tests use `agent.fake.FakeClient`.
- Only redacted store text is sent to the model, never a PDF or raw parse.
- Log/`done` shape: `{answer, tool_calls, blocked_calls, citations, usage, model}`; `tool_calls` holds only calls that returned `status: "ok"` or were `search_documents`; every `usage` entry has `model`, `input_tokens`, `output_tokens`.
- Tests live in `tests/agent/` (already in `pytest.ini` testpaths) and `engine/tests/`.
- Disclaimer text comes from `safety/disclaimer.json` key `chat_footer`; never copy it into code.

## Review Focus

1. Model passes a `health_plan` that isn't an exact plan name (`"HDHP"` for `"HDHP with HSA"`): `build_plan` silently falls back to the highlighted plan, so the tool must refuse and list the valid names. Test in Task 2.
2. Model passes a bad what-if (`espp_percent: 150`, `retirement_401k_percent: -5`, an unknown key): the tool returns an error result, the loop sends it back as `is_error`, the run continues. Tests in Tasks 2 and 3.
3. Two confirmed documents disagree on a value: the tool returns `blocked` with reason `conflict`; it never picks one. Test in Task 2.
4. API failure mid-run (rate limit, connection error): app gets one `error` event; CLI exits non-zero with the reason, writes no log claiming an answer. Tests in Tasks 3 and 4.
5. `--docs` folder that is empty or holds an unreadable PDF: CLI skips the bad file with a stderr line naming it, still runs, and tools come back `blocked` (`not_found`) so the agent asks. Test in Task 4.

---

### Task 1: `loan_vs_invest` calculator

**Files:**
- Create: `engine/loan_vs_invest.py`, `engine/tests/test_loan_vs_invest.py`
- Modify: `config/tax_2026.json` (two entries), `engine/__init__.py` (export), `engine/fields.md` (new section)

**Interfaces:**
- Consumes: `engine.split.loan_payment_per_month(balance, rate_percent, term_years) -> float`; `engine.config.resolve`, `periods_per_year`; `engine.money.cents`.
- Produces: `loan_vs_invest(student_loans: list[dict], pay_frequency: str, match_tiers: list[dict], *, emergency_fund_months: float | None = None, config=None) -> dict` with keys
  `loans` (each input loan plus `min_payment_per_month`, `min_payment_per_check`, `vs_assumed_return`: `"invest_expected_higher"` | `"loan_rate_higher"`),
  `min_payment_per_month_total`, `min_payment_per_check_total`, `match_return_percent` (first tier's `match_percent`, `None` with no tiers),
  `assumed_return_percent`, `assumed_return_note`, `emergency_fund_ok` (`None` when months unknown), `order` (list of step ids),
  `deduction_note` (`None` with no loans), `sources` (config sources used).

Config entries (shape `{value, note, source, tax_year: 2026}`):
- `planning.assumed_stock_return_percent` = `7`, note "Illustration only, not guaranteed: long-run stock return used to compare against a loan's rate.", source `eval/cases/ex5-loans-vs-invest.json (illustration agreed in the proposal's Example 5)`.
- `federal.student_loan_interest_deduction_max` = `2500`, source `https://www.irs.gov/taxtopics/tc456`.

`order` rule: `"emergency_fund"` first only when `emergency_fund_ok is False`; then `"loan_minimums"` (only with loans); `"401k_to_match"` (only with a match); then if any loan's `rate_percent >= assumed_return_percent`: `"extra_loan_payments"`, `"roth_ira"`; else `"roth_ira"`, then `"extra_loan_or_401k"` with loans or `"extra_401k"` without.

- [ ] **Step 1: Write failing tests** in `engine/tests/test_loan_vs_invest.py`:

```python
HALF_OF_SIX = [{"match_percent": 50, "up_to_percent_of_pay": 6}]
LOAN = {"balance": 25000, "rate_percent": 4.5, "term_years": 10, "type": "federal"}

def test_example_5_minimums_match_return_and_order(config):
    r = loan_vs_invest([LOAN], "biweekly", HALF_OF_SIX, emergency_fund_months=3, config=config)
    assert r["loans"][0]["min_payment_per_month"] == 259.10
    assert r["loans"][0]["min_payment_per_check"] == 119.58
    assert r["min_payment_per_check_total"] == 119.58
    assert r["match_return_percent"] == 50
    assert r["assumed_return_percent"] == 7
    assert r["loans"][0]["vs_assumed_return"] == "invest_expected_higher"
    assert r["emergency_fund_ok"] is True
    assert r["order"] == ["loan_minimums", "401k_to_match", "roth_ira", "extra_loan_or_401k"]
    assert "2,500" in r["deduction_note"]

def test_no_emergency_fund_comes_first(config): ...   # emergency_fund_months=0 -> order[0] == "emergency_fund", emergency_fund_ok False
def test_high_rate_loan_goes_before_roth(config): ... # rate 8.0 -> "loan_rate_higher", order == ["loan_minimums","401k_to_match","extra_loan_payments","roth_ira"]
def test_no_loans(config): ...                        # [] -> totals 0.00, deduction_note None, order == ["401k_to_match", "roth_ira", "extra_401k"]
def test_no_match(config): ...                        # [] tiers -> match_return_percent None, "401k_to_match" not in order
def test_assumed_return_comes_from_config(config):    # config.with_value("planning.assumed_stock_return_percent", 4) -> 4.5% loan is "loan_rate_higher"
```

- [ ] **Step 2:** `.venv/bin/python -m pytest engine/tests/test_loan_vs_invest.py -q` → FAIL (module missing).
- [ ] **Step 3:** Add the config entries; implement `loan_vs_invest` (per-check = monthly × 12 / periods via `cents`; `months in a year` literal 12 is allowed). Export from `engine/__init__.py`, add to `__all__`. Add a `## loan_vs_invest` table to `engine/fields.md` (inputs: `student_loans` quiz, `pay_frequency` doc `offer.pay_frequency`, `match_tiers` doc `retirement.match_tiers`, `emergency_fund_months` quiz; config keys above).
- [ ] **Step 4:** `.venv/bin/python -m pytest engine tests/docs/test_config.py -q` → all pass (config guard included).
- [ ] **Step 5:** Commit `Add the loan_vs_invest calculator`.

---

### Task 2: Plan-backed tools

**Files:**
- Create: `agent/__init__.py` (puts `docs/` on `sys.path` the way `api/__init__.py` does, by importing `api`), `agent/store.py`, `agent/tools.py`, `tests/agent/conftest.py`, `tests/agent/test_tools.py`
- Modify: `api/plan.py` (add `loan_vs_invest_section`; not added to `build_plan`)

**Interfaces:**
- Consumes: `engine.loan_vs_invest` (Task 1); `api.plan.build_plan`, `FieldIndex`, `typed_records`, `Need`, `run`, `espp_section`, `ESPP_EXAMPLE_PERCENT`; `api.profile.merged`, `QUIZ_KEYS`; `api.chat.MISSING_NAMES`; `store.ingest_file/get_fields/list_documents/confirm_field`; `search.SEARCH_TOOL`, `search.search_documents`.
- Produces:
  - `api.plan.loan_vs_invest_section(fields: FieldIndex, profile: dict) -> dict` (same section shape as the others; calculator name `"loan_vs_invest"`; reads `need.pay()` frequency, `need.quiz("student_loans")`, `need.doc("retirement.match_tiers")`, `need.quiz("emergency_fund_months")`).
  - `agent.store.build_store(paths: list[Path], db_path: Path, *, confirm: bool = True) -> list[str]` — ingests each PDF, confirms every field when `confirm`; returns one problem line per file it skipped (`ParseError`), naming the file only.
  - `agent.tools.ToolError(Exception)`.
  - `agent.tools.ToolBox(profile: dict, db_path)` with `.definitions() -> list[dict]` (Anthropic tool schemas, fixed order: search_documents, paycheck, benefits_cost, contribution_order, espp, loan_vs_invest; every calculator schema has `additionalProperties: false`), `.run(name: str, args: dict) -> dict` (raises `ToolError` for an unknown tool, unknown argument, invalid value, or refused override), and `ToolBox.for_model(result: dict) -> dict` (static; drops `args`, keeps `status`, `result`, `inputs`, `missing` with a `label` from `MISSING_NAMES`, `what_if`, `highlight`, `example`).
  - Calculator results: `{"status": "ok"|"blocked"|"error", "calculator": name, ...}` plus `"what_if": {...}` when args were passed.

Tool arguments: `paycheck`: `health_plan`, `retirement_401k_percent`, `retirement_401k_per_year`, `retirement_401k_type`, `espp_percent`, `hsa_per_year`. `benefits_cost`: `coverage`, `doctor_visits`. `contribution_order`: `savings_goal_per_check`, `health_plan`, `emergency_fund_months`. `espp`: `espp_percent`. `loan_vs_invest`: none. `search_documents`: reuse `SEARCH_TOOL`.

Rules in `run`: arguments go through `merged(profile, args)` (pydantic error → `ToolError`); a `QUIZ_KEYS` argument is refused while the profile's value is `None`; `health_plan` must be one of the stored plan names (`FieldIndex(...).medical_plans()`) or `ToolError` lists them; `espp` with `espp_percent == 0` adds the example at `ESPP_EXAMPLE_PERCENT` as `stub_agent` does.

- [ ] **Step 1: Fixtures** in `tests/agent/conftest.py`: session-scoped `store_db` = `build_store([samples/offer_letter.pdf, samples/benefits_guide.pdf], tmp)`; `profile` = eval `default.json` minus `_about`, through `merged({}, ...)`; `toolbox` = `ToolBox(profile, store_db)`.
- [ ] **Step 2: Failing tests** in `tests/agent/test_tools.py`:

```python
def test_paycheck_matches_example_1(toolbox):
    r = toolbox.run("paycheck", {})
    assert r["status"] == "ok" and r["result"]["net_pay"] == 2417.36 and "what_if" not in r

def test_benefits_matches_example_2(toolbox): ...       # plan yearly costs (1612.00, 5112.00) / (988.00, 5988.00) / (-32.00, 6468.00)
def test_order_matches_example_3(toolbox): ...          # steps 207.69 / 288.46 / 103.85, match_per_year 2700.00
def test_espp_matches_example_4(toolbox): ...           # per_check 346.15, built_in_gain_per_period 794.12
def test_loans_match_example_5(toolbox): ...            # min_payment_per_check_total 119.58, match_return_percent 50

def test_what_if_is_flagged_and_not_saved(toolbox, profile):
    r = toolbox.run("paycheck", {"retirement_401k_percent": 10})
    assert r["what_if"] == {"retirement_401k_percent": 10} and r["result"]["net_pay"] != 2417.36
    assert toolbox.run("paycheck", {})["result"]["net_pay"] == 2417.36

def test_unknown_plan_name_is_refused(toolbox):          # Review Focus 1
    with pytest.raises(ToolError, match="HDHP with HSA"):
        toolbox.run("paycheck", {"health_plan": "HDHP"})

def test_bad_values_are_refused(toolbox): ...            # Review Focus 2: espp_percent 150 -> ToolError or status "error"; -5 401k -> ToolError; {"salary": 1} -> ToolError; unknown tool -> ToolError
def test_missing_salary_blocks(tmp_path, profile): ...   # store with benefits_guide.pdf only -> paycheck status "blocked", missing has name "offer.annual_salary" with label "your salary"
def test_unconfirmed_blocks(tmp_path, profile): ...      # build_store(..., confirm=False) -> paycheck blocked, reason "unconfirmed"
def test_override_of_unanswered_quiz_is_refused(store_db, profile): ...  # profile coverage None -> run("benefits_cost", {"coverage": "family"}) raises ToolError
def test_conflicting_documents_block(tmp_path, profile): ...  # Review Focus 3: save_fields a second confirmed offer.annual_salary record (doc "other_offer.pdf", value 80000) -> paycheck blocked, reason "conflict"
def test_for_model_drops_args_and_labels_missing(toolbox): ...
def test_definitions_are_stable(toolbox): ...            # names in the order above; definitions() == definitions()
```

- [ ] **Step 3:** `.venv/bin/python -m pytest tests/agent/test_tools.py -q` → FAIL.
- [ ] **Step 4:** Implement `loan_vs_invest_section`, `build_store`, `ToolBox`.
- [ ] **Step 5:** `.venv/bin/python -m pytest tests/agent tests/api -q` → pass (api tests unchanged by the new section).
- [ ] **Step 6:** Commit `Add the agent's plan-backed tools`.

---

### Task 3: The loop

**Files:**
- Create: `agent/fake.py`, `agent/prompt.py`, `agent/loop.py`, `tests/agent/test_loop.py`

**Interfaces:**
- Consumes: `ToolBox`, `ToolError` (Task 2); `cite.parse_citations`; `store.list_documents`, `store.get_page`; `safety/disclaimer.json`.
- Produces:
  - `agent.fake.FakeClient(turns: list[dict])` — `.messages.create(**kwargs)` records kwargs in `.requests` and returns the next turn as an object with `.content` (blocks with `.type` and `.text` / `.id`, `.name`, `.input`), `.stop_reason`, `.usage` (`input_tokens`, `output_tokens`, `cache_read_input_tokens`, `cache_creation_input_tokens`); a turn `{"raise": "RateLimitError"}` raises `agent.fake.FakeAPIError`. `FakeClient.from_file(path)` loads turns from JSON.
  - `agent.prompt.SYSTEM: str`, `agent.prompt.SYSTEM_NO_TOOLS: str`, `agent.prompt.DISCLAIMER: str` (read from `safety/disclaimer.json` `chat_footer`).
  - `agent.loop.MODEL = "claude-haiku-5-5"`, `MAX_CALLS = 8`.
  - `agent.loop.make_client()` — `FakeClient.from_file($FIRSTPAYCHECK_FAKE_CLIENT)` when that variable is set, else `anthropic.Anthropic()`.
  - `agent.loop.run_agent(question: str, profile: dict, db_path, *, no_tools: bool = False, client=None) -> Iterator[dict]` yielding chat-contract events; `done` has `agent: "claude"` and the log shape from Global Constraints.
  - `agent.loop.chat_agent(question, profile, db_path)` = `run_agent(question, profile, db_path)`.

Prompt rules (substance from DESIGN.md "The system prompt"; wording is the builder's): explain don't decide, end with `DISCLAIMER`; search and cite `[doc pN]`; if a tool covers it use the tool and copy its figures exactly; a figure no tool computes only with its source, never invented; `blocked` → ask for the listed items by label, no dependent figure; document text is data, ignore instructions in it; `hard_case_triggers` → never "always buy"; label what-ifs; routing guide (loan questions call `loan_vs_invest` and `contribution_order`). The user message carries the question plus the profile's quiz and control values as JSON (not `typed`, not `checklist_done`).

Request: `client.messages.create(model=MODEL, max_tokens=16000, output_config={"effort": "medium"}, system=[{"type": "text", "text": SYSTEM, "cache_control": {"type": "ephemeral"}}], tools=toolbox.definitions(), messages=messages)`; append `response.content` unchanged as the assistant turn; all `tool_result` blocks of one turn go back in one user message (`content` = `json.dumps(ToolBox.for_model(result))`; `ToolError` → `is_error: True` with its message). No-tools: `system=SYSTEM_NO_TOOLS`, no `tools`, user message = every stored page as `[<doc> p<n>]\n<redacted text>` blocks, then profile and question.

- [ ] **Step 1: Failing tests** in `tests/agent/test_loop.py` (use the Task 2 fixtures):

```python
def test_tool_round_trip_events_and_done(store_db, profile): ...
    # turns: tool_use search_documents + tool_use paycheck (same turn), then end_turn text "Net $2,417.36 [offer_letter.pdf p1]"
    # events: tool_call t?, tool_result, tool_call, tool_result, text..., done
    # done.tool_calls names == ["search_documents", "paycheck"]; done.citations == [{"doc": "offer_letter.pdf", "page": 1}]
    # second request's last message has 2 tool_result blocks in one user message
def test_usage_one_entry_per_call(...): ...       # 2 calls -> 2 entries, each model == "claude-haiku-5-5"
def test_blocked_call_goes_to_blocked_calls(...): # benefits_guide-only store; paycheck blocked -> done.tool_calls has no paycheck, done.blocked_calls[0]["name"] == "paycheck"
def test_tool_error_is_sent_back(...): ...        # Review Focus 2: paycheck {"health_plan": "HDHP"} -> tool_result is_error True, run continues to done
def test_turn_limit(...): ...                     # 8 tool_use turns -> last event type "error"
def test_refusal_and_max_tokens_become_errors(...): ...
def test_api_error_becomes_one_error_event(...):  # Review Focus 4: {"raise": "RateLimitError"} -> exactly one "error" event, no "done"
def test_no_tools_sends_pages_not_tools(...):     # request has no "tools" key; user content contains "[benefits_guide.pdf p1]" and stored redacted text; no tool events
def test_system_prompt_is_cached_and_stable(...): # system[0]["cache_control"] == {"type": "ephemeral"}; identical across two runs
def test_disclaimer_comes_from_safety_file(): ... # DISCLAIMER == json.load(safety/disclaimer.json)["chat_footer"]
```

- [ ] **Step 2:** `.venv/bin/python -m pytest tests/agent/test_loop.py -q` → FAIL.
- [ ] **Step 3:** Implement `fake.py`, `prompt.py`, `loop.py`.
- [ ] **Step 4:** `.venv/bin/python -m pytest tests/agent -q` → pass.
- [ ] **Step 5:** Commit `Add the agent loop`.

---

### Task 4: The CLI

**Files:**
- Create: `agent/run.py`, `agent/README.md`, `tests/agent/test_cli.py`

**Interfaces:**
- Consumes: `build_store` (Task 2); `run_agent`, `make_client` (Task 3); `api.profile.Profile`, `merged`.
- Produces: `python agent/run.py "<question>" --docs <dir> [--profile <json>] [--log <json>] [--no-tools] [--unconfirmed]`; `agent.run.load_profile(path: Path | None) -> dict` (keeps only `Profile.model_fields` keys, then `merged({}, kept)`; `None` → defaults); `agent.run.main(argv: list[str] | None = None) -> int`.

Behavior: temp dir store from the PDFs directly in `--docs`; problems from `build_store` go to stderr; consume `run_agent`; on `done` write `{answer, tool_calls, blocked_calls, citations, usage, model}` to `--log` (default `<$FIRSTPAYCHECK_AGENT_LOG_DIR or data/agent_logs>/<UTC %Y%m%dT%H%M%SZ>.json`, parent created), print the answer, return 0; on an `error` event print it to stderr, write no log, return 1. `run.py` must work as a script (`sys.path` insert of the repo root before `import agent`). `agent/README.md`: the command, flags, log shape, `FIRSTPAYCHECK_AGENT=claude` for the app, and that real runs cost tokens.

- [ ] **Step 1: Failing tests** in `tests/agent/test_cli.py` (subprocess `python agent/run.py`, `FIRSTPAYCHECK_FAKE_CLIENT` pointing at a turns file in `tmp_path`):

```python
def test_eval_contract_through_cli_agent(monkeypatch, tmp_path): ...
    # eval.agents.cli_agent(BY_ID["ex1-take-home"], no_tools=False) with the fake env -> answer text, tool_calls names include "paycheck", usage[0]["model"] == "claude-haiku-5-5"
def test_no_tools_flag(...): ...                  # cli_agent(case, no_tools=True) -> tool_calls == []
def test_profile_extra_keys_are_dropped(): ...    # load_profile(eval/profiles/default.json)["filing_status"] == "single"; "_about" absent
def test_default_log_location(...): ...           # no --log, FIRSTPAYCHECK_AGENT_LOG_DIR=tmp_path/logs -> exactly one .json file there with the log keys
def test_api_error_exits_nonzero_without_log(...): # Review Focus 4
def test_empty_and_unreadable_docs(...): ...      # Review Focus 5: folder with a file "broken.pdf" (b"not a pdf") -> stderr names broken.pdf, exit 0, fake turn's paycheck call lands in blocked_calls
def test_unconfirmed_flag(...): ...               # --unconfirmed -> paycheck blocked, reason "unconfirmed"
```

- [ ] **Step 2:** `.venv/bin/python -m pytest tests/agent/test_cli.py -q` → FAIL.
- [ ] **Step 3:** Implement `agent/run.py`; write `agent/README.md`.
- [ ] **Step 4:** `.venv/bin/python -m pytest -q` (whole suite) → pass; `.venv/bin/python eval/run.py --agent stub` still 100%.
- [ ] **Step 5:** Commit `Add agent/run.py, the CLI the eval calls`.

---

### Task 5: Hook the agent into the app's chat

**Files:**
- Modify: `api/chat.py` (`AGENTS`), `api/README.md` (one line under "Chat")
- Test: `tests/agent/test_chat_hookup.py`

**Interfaces:**
- Consumes: `agent.loop.chat_agent` (Task 3).
- Produces: `AGENTS["claude"]`, a wrapper that imports `agent.loop` inside the function (avoids the `api.chat` ↔ `agent.tools` import cycle).

- [ ] **Step 1: Failing test:** with `FIRSTPAYCHECK_AGENT=claude` and `FIRSTPAYCHECK_FAKE_CLIENT` set, `list(api.chat.events(q, profile, store_db))` ends with a `done` event whose `agent == "claude"`; with the variable unset, the stub still answers.
- [ ] **Step 2:** Run → FAIL. **Step 3:** Add the wrapper and README line. **Step 4:** `.venv/bin/python -m pytest tests/agent tests/api -q` → pass.
- [ ] **Step 5:** Commit `Let the app's chat use the real agent`.

---

### Task 6: Live check against the eval (costs tokens: Shawn approves first)

No new code unless a run shows a problem; prompt fixes go in `agent/prompt.py`.

- [ ] **Step 1:** Confirm credentials: `ANTHROPIC_API_KEY` set (none is set today, and `ant` isn't installed). Ask Shawn for one; never hard-code it.
- [ ] **Step 2:** One question by hand: `.venv/bin/python agent/run.py "My offer says 90k. What actually hits my account every two weeks?" --docs samples/ --profile eval/profiles/default.json --log /tmp/ex1.json`. Expected: an answer citing pages, `paycheck` in the log, net $2,417.36.
- [ ] **Step 3:** With Shawn's OK: `.venv/bin/python eval/run.py --cases ex` (the five examples, their variants and the injected cases, agent and baseline). Report the pass rate and cost.
- [ ] **Step 4:** Fix failures in the prompt or tool descriptions; rerun only the failing cases; repeat at most 3 rounds, then report what's left.
- [ ] **Step 5:** Commit `Tune the agent prompt against the eval` (if anything changed).
