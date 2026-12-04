# FirstPaycheck

A new-job money guide for the incoming new-hire cohort at Tyler Technologies.
Upload your offer letter, benefits guide, and pay stub; FirstPaycheck shows your take-home pay per
check, compares health plans by yearly cost, and lays out the 401(k), HSA, and Roth IRA order in
dollars per check, with every number linked to the page it came from.

FirstPaycheck explains options and shows the math. It is not financial advice: confirm decisions with
HR or a licensed advisor.

## How it works

- **Frontend** (`app/`): Next.js app with the profile quiz, dashboard, what-if sliders, and checklist.
- **API** (`api/`): FastAPI server; calls the documents and engine code, holds no math itself.
  Reached only through the app's server, which holds its token.
- **Documents and retrieval** (`docs/`, `config/`): PDF upload, redaction, parsing, field extraction,
  cited search over a local SQLite store, the glossary, and the tax-year config with sources.
- **Financial engine and agent** (`engine/`, `agent/`): deterministic, tested calculators and a
  Haiku 5.5 tool-calling loop on top of them.
- **Evaluation** (`eval/`): the judged test set, agent vs no-tools baseline, cost per task, run in
  GitHub Actions. Cases live one per file in `eval/cases/`; see `eval/README.md` to add one or run it.

Everything runs on localhost. Uploaded documents stay in the git-ignored `data/` folder.

## Quick start

    git config core.hooksPath .githooks     # once per clone: turn on the privacy check
    python -m venv .venv && source .venv/bin/activate
    pip install -r requirements.txt
    python docs/ingest.py samples/          # build data/firstpaycheck.sqlite from synthetic docs
    uvicorn api.main:app                    # API at localhost:8000/docs
    cd app && npm install && npm run dev    # app at localhost:3000

Run the tests with `pytest`, and the evaluation with `python eval/run.py`.

With the API off, the app still loads every screen from stub JSON; see `app/README.md`. The
routes and the chat stream the agent plugs into are in `api/README.md`.

## Privacy

Never commit or paste a real offer letter, pay stub, or benefits guide into this repo or into an AI
coding tool. Use the synthetic files in `samples/`. A pre-commit check blocks names, salaries, and ID
numbers, and CI runs the same check on every PR; see `safety/README.md`. The repo is public, so
anything committed is public.

The API answers only the app's own server, on this computer: every data route needs a token
the API writes to `data/api_token` on first start, and the browser never holds it. See "Who can
call it" in `api/README.md`.

Out of the box there is no sign-in: the app is for whoever is at this computer. To have people
sign in with Google, each with their own documents and profile, and manage who gets in from the
Google console, follow "Sign in with Google" in `app/README.md`.

Every plan screen and agent answer carries the advisor disclaimer from `safety/disclaimer.json`.

## Team

| Part | Owner |
|---|---|
| Documents and retrieval | Ethan Luu |
| Financial engine and agent tools | Shawn Prather |
| User-facing app | Kaelem Deng |
| Evaluation, cost, and safety | Callen Nash |
