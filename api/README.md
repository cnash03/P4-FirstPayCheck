# API

Owner: User-facing app (Kaelem).

A FastAPI server between the app and the Python code. It holds no math: every number comes
from a calculator in `engine/` or a field in the store, and `api/plan.py` only decides which
confirmed field feeds which calculator argument (the mapping in `engine/fields.md`).

    uvicorn api.main:app            # http://localhost:8000/docs lists every route
    pytest tests/api                # routes, the plan, the chat stream, security, per-user data, the stub files
    python -m api.make_stubs        # rewrite app/public/stubs/ after an engine or route change

## Who can call it

Only the app's own server, on this computer (`api/security.py`):

- **A token on every data route.** The API writes a random secret to `data/api_token`
  (git-ignored, readable by you only) the first time it starts. Every route except `/health`
  needs `Authorization: Bearer <that token>`, or it answers 401 before doing any work.
- **The browser never has the token.** The app calls `/api/...` on the Next.js server, which
  checks the request, adds the token, and passes it on (`app/src/app/api/[...path]/route.ts`).
  The API sends no CORS headers, so a page on another site cannot read from it either.
- **This computer only.** Callers from another address get 403 even with the token, and a Host
  header that is not `localhost` or `127.0.0.1` gets 400 (a web page that points its own domain
  at this machine sends its own name).

`/health` and the `/docs` page stay open; they list routes and hold no data. To try a route
from `/docs`, click **Authorize** and paste the contents of `data/api_token`. From a terminal:

    curl -H "Authorization: Bearer $(cat data/api_token)" localhost:8000/plan

New routes go on the `secured` router in `api/main.py`. `tests/api/test_security.py` fails if any
route answers without the token.

| Setting | What it does |
|---|---|
| `FIRSTPAYCHECK_API_TOKEN` | Use this token instead of the file. Set it for the app's server too. |
| `FIRSTPAYCHECK_ALLOWED_HOSTS` | Comma-separated Host names to accept instead of localhost. |
| `FIRSTPAYCHECK_ALLOW_REMOTE=1` | Accept callers from other machines. They still need the token. |

A program already running as you could read `data/` directly, token included, so the token
guards the network door, not the disk.

## Whose data

Sign-in happens on the app's server, with Google (`app/README.md`). The app's server then tells
the API who is asking, in the `X-FirstPaycheck-User` header, and the API believes it because
only the token holder can send it. Each person has their own store and profile:

    data/firstpaycheck.sqlite, data/profile.json      nobody signed in (the header left out)
    data/users/<id>/firstpaycheck.sqlite, profile.json   a Google account, id "google-<number>"

The id is letters, digits, `-` and `_` only, since it becomes a folder name; anything else is
refused. No name or email reaches the API. `python docs/ingest.py samples/` and the agent's
command line still use the files directly in `data/`. `DELETE /data` removes the caller's own
files and nobody else's. `tests/api/test_users.py` covers the separation.

## Routes

| Route | What it does | Calls |
|---|---|---|
| `POST /documents` | Upload one PDF, up to 200 MB: redact, store, extract. The original file is not kept. | `store.ingest_file` |
| `POST /documents/samples` | Load the three synthetic documents in `samples/`. | `store.ingest_file` |
| `GET /documents` | Uploaded documents with redaction counts, `text_pages` (0 for a scan) and `notes`: why a document gave fewer values than expected and where to type them in (`api/reading.py`). | `store.list_documents` |
| `DELETE /documents/{doc}` | Remove one document and the values read from it. | `store.delete_document` |
| `GET /documents/{doc}/pages/{page}` | One page's redacted text, for a page link. | `cite.get_page_tool` |
| `GET /search?q=` | Search the redacted pages. | `search.search_documents` |
| `GET /fields` | Extracted values, each with its page, citation, status and `differs_from`. | `store.get_fields` |
| `POST /fields/confirm` | Confirm fields, optionally with a corrected value: a number, a date (`YYYY-MM-DD`), `true`/`false`, or one of an enum field's choices. A value in several parts (a match formula, a stock grant) is refused; it is typed in instead. | `store.confirm_field` |
| `GET /profile`, `PATCH /profile` | The quiz answers and dashboard controls, in `data/profile.json`. | |
| `GET /plan` | Every dashboard section and the checklist. | the five calculators |
| `POST /plan/what-if` | The same plan with some profile keys changed; nothing saved (the sliders). | the five calculators |
| `POST /chat` | An answer as server-sent events. | the agent (a stub for now) |
| `GET /disclaimer`, `/glossary`, `/quiz/options` | `safety/disclaimer.json`, `docs/glossary.json`, cities from the tax config. | |
| `DELETE /data` | Start over: delete your own store and profile (the token and other people's files stay). | |
| `GET /health` | Is the API up. The only route with no token. | |

## The plan

`GET /plan` returns one section per calculator: `paycheck`, `benefits`, `contribution_order`,
`espp`, `split`, `timeline` (when each paycheck, bonus payment and vesting date arrives, from the
start date), plus `bonus` and `rsu` when there is a bonus or a stock grant. A section that ran is

    {"status": "ok", "calculator": "paycheck", "args": {...}, "result": {...}, "inputs": [...]}

where `result` is the calculator's output unchanged and `inputs` lists each confirmed field it
read, with its page. **No calculator runs on an unconfirmed value.** Its section is then

    {"status": "blocked", "missing": [{"reason": "unconfirmed", "field_id": "...", "page": 1}, ...]}

with `reason` one of `unconfirmed`, `not_found` (no document states it), `quiz` (a question is
not answered) or `conflict`. A calculator that refuses an input, such as an ESPP percent over the
plan's cap, gives `{"status": "error", "message": ...}`.

**Any number of documents.** When several state the same field, a confirmed value is used. If
two confirmed values differ, that is a `conflict`: the calculators that need the field wait
until one is corrected or the out-of-date document is removed, and `GET /fields` names the other
document in `differs_from`. A plan described in two guides is compared once. Pay stub fields are
facts about one stub, so two stubs never conflict.

What a document yields depends on `docs/extract.py`, which reads three kinds: offer letters, pay
stubs and benefits guides. A PDF of another kind (a relocation letter, a bonus letter, an
employee agreement) is stored and searchable, and the chat quotes it, but it gives no values; a
scan has no text at all (`text_pages` is 0). Only PDFs are accepted.

An encrypted PDF that opens without a password (common for signed agreements) is read like any
other; that needs the `cryptography` package in `requirements.txt`. One that needs a password is
refused with what to do. An upload that fails always answers with a reason in `detail`, and the
full error goes to the uvicorn log.

**Typed in instead of read.** Whatever no document gives can be typed in on the Documents
screen, into the profile's `typed` block: `health_plans` (name, type, premium per check,
deductible, out-of-pocket max, company HSA money), `match` (a percent of what you put in, up to
a percent of pay; or, with `up_to_percent_of_pay: null`, up to the IRS limit, up to the share
of it in `up_to_percent_of_irs_limit`, or up to `max_match_per_year` dollars of match), `espp` (discount, offering period, lookback, holding
period, most you can put in), `rsu` (a stock grant: its value, the years it vests over, the
vesting dates a year, and optionally the months until the first one), `bonuses` (beyond the Pay
card's yearly one: each a name, a percent of salary or an amount, and whether it is paid once)
and `enrollment_deadline`. A
typed value counts as confirmed, is used ahead of any document, settles a disagreement between
documents, and shows as `"source": "typed"` in a section's `inputs`, with no page. A typed plan
is for the person's own coverage, so it answers for whichever coverage tier is asked.

**Typed in by the new hire** (the Pay card on the Documents screen; four profile keys):

- `annual_salary`, `pay_frequency`: for when no document states them (no offer letter). A typed
  value is used ahead of the documents, so it also settles a document that was read wrongly;
  null returns to the documents.
- `bonus_percent`: an expected yearly bonus, % of salary. It adds a `bonus` section to the plan
  (`engine.bonus`: the amount, the flat withholding on it, what is left). A regular check does
  not change; the year's pay does, and goes to `contribution_order` as `modified_agi`.
- `extra_pay_per_check`: pay that comes with every check (a stipend, a per-period bonus). It
  goes to `paycheck` as `other_taxable_earnings` and is taxed as regular wages.

Not modeled: one-time payments with repayment terms (relocation), a 401(k) percentage taken
from a bonus, and a bonus paid inside a regular check rather than apart from it.

Two controls fill themselves in until the new hire sets them: the 401(k) starts at the amount
that gets the full match, and the health plan at the lowest-cost plan for the doctor-visits
answer (`rarely` and `a_few_times`: low-use year; `often`: high-use year).

The 401(k) is set in dollars a year (`retirement_401k_per_year`), from $0 to the IRS deferral
limit. A percent (`retirement_401k_percent`, how the eval's profiles say it) still works; dollars
win when both are set. `controls.retirement_401k` gives the choice every way the screen shows
it: per year, per check, percent of pay, the limit, the amount that gets the full match, and
what the company adds at this amount.

## The profile (the quiz fields)

The six quiz questions: `filing_status`, `city`, `coverage`, `doctor_visits`,
`emergency_fund_months`, `student_loans` (`[{balance, rate_percent, term_years, type}]`).
Dashboard controls: `health_plan`, `retirement_401k_per_year` (or `retirement_401k_percent`),
`retirement_401k_type`, `espp_percent`, `savings_goal_per_check`. Typed-in values: `typed`. Typed in on the Pay card: `annual_salary`,
`pay_frequency`, `start_date`, `hsa_per_year` (your own HSA money, taken out of take-home while the chosen plan has an HSA), `bonus_percent`, `bonus_paid` (`yearly`, `twice_a_year`, `quarterly`, `monthly`), `extra_pay_per_check`. Optional: `age`. `w4` and `co_dr0004_submitted` keep the engine's
defaults. Names match `eval/profiles/default.json`, so a saved profile works as the agent's
`--profile`. A city with no local wage tax is saved as `colorado_no_local_tax`.

## Chat: the contract for the agent loop

`POST /chat {"question": "...", "history": [{"role": "user" | "assistant", "content": "..."}]}`
streams one JSON event per server-sent event. `history` is optional: the conversation so far,
oldest first, at most 20 messages of at most 8,000 characters, so a follow-up ("and the Denver
job?") makes sense. The chat panel keeps it in memory for the open panel only, never in browser
storage. An agent takes it as `agent(question, profile, db_path, history=())`; the stub ignores it.

    {"type": "tool_call",   "id": "t1", "name": "paycheck", "args": {...}}
    {"type": "tool_result", "id": "t1", "name": "paycheck", "result": {...}}
    {"type": "text",        "text": "a piece of the answer"}
    {"type": "done", "agent": "stub", "answer": "...", "tool_calls": [...], "citations": [...], "usage": [...]}
    {"type": "error", "message": "..."}

`done` carries the same `answer`, `tool_calls` and `usage` that `agent/run.py` writes to `--log`
for the eval, so one loop can feed both. Citations are written `[<doc> p<page>]` in the text; the
chat panel turns each into a link to the redacted page.

Until `agent/` lands, `api/chat.py` answers with a **stub**: no model, keyword routing to an
analysis, the dashboard's own calculators, and a fixed template, so every dollar figure in an
answer is a tool result. A question no calculator covers gets the passages `search_documents`
finds, quoted with their pages and not interpreted. To plug the real agent in, write a function
`agent(question, profile, db_path)` that yields these events, add it to `AGENTS` in
`api/chat.py`, and set `FIRSTPAYCHECK_AGENT` to its name.

The real agent is registered as `claude` (`agent/loop.py`, see `agent/README.md`):
`FIRSTPAYCHECK_AGENT=claude uvicorn api.main:app`. Its `done` also carries `model` and
`blocked_calls` (calculator attempts that waited on a missing value). The stub stays the default.

## Debug log

```bash
FIRSTPAYCHECK_DEBUG=1 uvicorn api.main:app     # and FIRSTPAYCHECK_DEBUG=1 in app/.env.local for the app's half
tail -f data/debug.log                         # one JSON object a line; the terminals show the same lines
python -m api.debug                            # how the reader read each stored document; starts nothing
```

Off unless asked for. `api/debug.py` holds the rules; in short:

| Level | Writes | Never writes |
|---|---|---|
| `1` | Each request (route, status, time, who as a short tag). Each upload: what kind of document it was read as, how its pages are laid out, how many of its words are read as sentences, which values were found, and plain reasons when few were. Each plan: every section's status and what a blocked one waits on. Each chat: which tools ran. From the app's server: every request it answered itself, and why (refused, not signed in, API off). | A sentence from a document, a value read from one, a plan name, a quiz answer, a question. Safe to paste into an issue or give to an AI coding tool; `tests/api/test_debug.py` holds it to that. |
| `text` | The same, plus the redacted sentences and table rows the reader could not use, the questions asked, and full error traces. | Anything redaction removed. Still real document text: read it yourself, and keep it out of AI tools (the README's rule). |

`python -m api.debug` prints the reader's report for the documents already stored, counts only
unless `--text`. It reads the pages again with the reader as it is now, so "0 stored, 2 found by
the reader now" means the file should be uploaded again. The log sits in the git-ignored
`data/` folder, readable only by this account, and "Start over" deletes it.

## How good is the chat

```bash
python -m api.eval_chat            # the eval's cases, asked of the chat the app is using
python -m api.eval_chat ex --answers
```

`eval/run.py` grades the real agent (`agent/run.py`) and, until that exists, a stub that repeats
the expected answer: its 100% proves the grading works, not that any chat is good. This command
asks the same cases of the chat in the app (the stand-in in `api/chat.py`, or whatever
`FIRSTPAYCHECK_AGENT` names) and grades the figures, the calculators that ran and the planted
instructions with the eval's own code. The points an answer must and must not make need a model
as judge and are not graded here. `tests/api/test_chat_eval.py` holds the stand-in to the
proposal's five examples and lists what it cannot do yet.

## Stub JSON

With the API off, the app reads `app/public/stubs/*.json` instead. Those files are real API
responses for the synthetic documents with everything confirmed (`api/make_stubs.py`), so a stub
screen shows calculator output. `tests/api/test_stubs.py` fails when they are out of date.
