"""Debug log: what the API and the reader did, without what the documents say.

    FIRSTPAYCHECK_DEBUG=1 uvicorn api.main:app      # one JSON object a line, in data/debug.log and this terminal
    FIRSTPAYCHECK_DEBUG=text uvicorn api.main:app   # the same, plus the document text the reader could not use
    python -m api.debug                             # how the reader read each stored document; starts nothing

Two levels, because a log gets pasted into an issue or handed to an AI coding tool:

  1     Counts, names and decisions: which route, how long, what kind of document, how many
        table rows, which section of the plan is blocked and on what. Never a sentence from a
        document, a value read from one, a quiz answer or a question. tests/api/test_debug.py
        checks that.
  text  Adds text from the documents (redacted, as stored) and the questions asked. For reading
        yourself: the README's rule about real documents and AI tools applies to this level.

The app's server writes to the same file (app/src/lib/debug-log.ts). Start over deletes it.
"""
import argparse
import json
import hashlib
import logging
import os
import re
import sqlite3
import threading
import time
import traceback
from collections import Counter
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

import extract                  # docs/extract.py; api/__init__.py puts docs/ on the import path
from parse import Page          # docs/parse.py

from . import settings

MAX_LOG_BYTES = 2 * 1024 * 1024     # then debug.log becomes debug.log.1 and a new one starts
SHOWN = 5                           # at most this many pieces of text per list, at the text level
# Words a benefits guide, offer letter or pay stub uses; counted, never quoted.
TERMS = {"salary": r"\bsalary\b", "bonus": r"\bbonus", "deductible": r"\bdeductible", "premium": r"\bpremium",
         "out-of-pocket": r"\bout[- ]of[- ]pocket", "coinsurance": r"\bcoinsurance", "hsa": r"\bhsa\b", "401(k)": r"401\(k\)",
         "match": r"\bmatch", "vest": r"\bvest", "stock purchase": r"\bstock purchase", "espp": r"\bespp\b",
         "rsu": r"\brsus?\b|restricted stock", "stock award": r"\bstock award", "enroll": r"\benroll"}
KINDS = {"offer_letter": "an offer letter", "pay_stub": "a pay stub", "benefits_guide": "a benefits guide",
         "stock_award": "a stock award"}

terminal = logging.getLogger("uvicorn.error")   # shows in the terminal uvicorn runs in
_lock = threading.Lock()


def level():
    """None (off), "on" or "text"."""
    value = (os.environ.get("FIRSTPAYCHECK_DEBUG") or "").strip().lower()
    if value in ("", "0", "off", "false", "no"):
        return None
    return "text" if value == "text" else "on"


def log_path():
    return settings.data_dir() / "debug.log"


def log(event, **details):
    """Write one line. Does nothing when the debug log is off."""
    if not level():
        return
    line = json.dumps({"at": datetime.now(timezone.utc).isoformat(timespec="milliseconds"), "from": "api",
                       "event": event, **details}, default=str)
    path = log_path()
    with _lock:
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists() and path.stat().st_size > MAX_LOG_BYTES:
            path.replace(path.with_name(path.name + ".1"))
        # Only this account can read it, like the API token: at the text level it holds document text.
        with os.fdopen(os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600), "a") as out:
            out.write(line + "\n")
    terminal.info("debug %s %s", event, json.dumps(details, default=str))


def forget():
    """Delete the log (start over)."""
    with _lock:
        for path in (log_path(), log_path().with_name("debug.log.1")):
            path.unlink(missing_ok=True)


def masked(message):
    """An error message without the value it quotes ("got -5" becomes "got -#"), unless text is on."""
    return str(message) if level() == "text" else re.sub(r"\d", "#", str(message))


def frames(error):
    """Where an error came from: file, line and function, innermost last. No message, no values."""
    return [f"{Path(f.filename).name}:{f.lineno} {f.name}" for f in traceback.extract_tb(error.__traceback__)][-8:]


def user_tag(user):
    """A short stand-in for a person's id, so two people can be told apart without naming either."""
    return user if user == settings.LOCAL_USER else hashlib.sha256(user.encode()).hexdigest()[:8]


# ---- how the reader saw a document ----

def reader_report(pages, stored_names, text=False):
    """Counts of what the reader looks for in one document's pages, and what came of it.

    stored_names: the names of the fields stored for the document. The pages are read again
    with the reader as it is now, so a store filled by an older reader shows up as a difference.
    """
    whole = " ".join(p.text for p in pages)
    low = whole.lower()
    read = [para for p in pages for para in extract.paragraphs(p)]
    rows = [cells for p in pages for cells in extract.table_rows(p)]
    naming = [cells for cells in rows if any(extract.PLAN_NAME.search(cell) for cell in cells)]
    headers = [cells for cells in naming
               if len(cells[1:]) >= 2 and all(extract.PLAN_NAME.search(name) for name in cells[1:])]
    sentences = [s for para in read for s in extract.sentences(para)]
    about_match = [s for s in sentences if re.search(r"\bmatch", s, re.I)]
    unread = [s for s in about_match if extract.match_tiers(s) is None]
    now = Counter(record["name"] for record in extract.extract_fields("", pages))
    report = {
        "kind": extract.kind_of(pages),
        "cues": extract.kind_scores(pages),
        "pages": len(pages),
        "text_pages": sum(bool(p.text.strip()) for p in pages),
        "two_column_pages": sum(extract.gutter(p.text) is not None for p in pages),
        "characters": len(whole),
        "words": len(whole.split()),
        "words_in_sentences": sum(len(para.split()) for para in read),   # the rest sit in table rows
        "lines": sum(bool(line.strip()) for p in pages for line in p.text.splitlines()),
        "paragraphs": len(read),
        "table_rows": len(rows),
        "rows_naming_a_plan": len(naming),
        "plan_header_rows": len(headers),
        "plan_words": len(extract.PLAN_NAME.findall(whole)),
        "money_amounts": len(re.findall(extract.MONEY, whole)),
        "percents": len(re.findall(r"\d\s?%", whole)),
        "dates": len(re.findall(extract.DATE, whole)),
        "match_sentences": len(about_match),
        "match_formulas": len(about_match) - len(unread),
        "terms": {term: n for term, rx in TERMS.items() if (n := len(re.findall(rx, low)))},
        "fields_stored": dict(sorted(Counter(stored_names).items())),
        "fields_now": dict(sorted(now.items())),
    }
    report["why"] = reasons(report)
    if text:
        cut = lambda s: s[:300]
        report["text"] = {"unread_match_sentences": [cut(s) for s in unread[:SHOWN]],
                          "rows_naming_a_plan": [cut(" | ".join(cells)) for cells in naming[:SHOWN]]}
    return report


def reasons(report):
    """Plain reasons a document gave few or no values, worked out from the counts."""
    fields = report["fields_now"]
    if not report["text_pages"]:
        return ["No readable text: the pages are pictures (a scan)."]
    if report["kind"] is None:
        return ["None of the words that mark an offer letter, a pay stub, a benefits guide or a stock award "
                "are in it, so no reader was run."]
    out = []
    if report["fields_stored"] != fields:
        out.append("The reader finds different values now than are stored. Restart the API and upload the file again.")
    if report["kind"] == "benefits_guide":
        if not any(name.startswith("health.") for name in fields):
            if not report["plan_words"]:
                out.append("No plan is called a PPO, HMO, EPO, POS or HDHP, and the reader finds health plans by those words.")
            elif not report["plan_header_rows"]:
                out.append("Plans are named, but not side by side in the header row of a table, where the reader looks.")
        if report["match_sentences"] and "retirement.match_tiers" not in fields:
            n = report["match_sentences"]
            out.append(f"{n} sentence{'' if n == 1 else 's'} mention{'s' if n == 1 else ''} a match; "
                       "none is worded as a formula the reader knows.")
    if not fields and 2 * report["words_in_sentences"] < report["words"]:
        share = round(100 * report["words_in_sentences"] / report["words"])
        out.append(f"Only {share}% of its words are read as sentences; the rest sit in lines taken for table rows.")
    if not fields and not out:
        out.append(f"It reads as {KINDS[report['kind']]}, but no sentence or table in it fits what that reader looks for.")
    return out


def stored(db, doc=None):
    """(doc, pages, field names) for each stored document. Opens the store read-only."""
    if not Path(db).is_file():
        return
    with closing(sqlite3.connect(f"{Path(db).resolve().as_uri()}?mode=ro", uri=True)) as con:
        names = [row[0] for row in con.execute("SELECT doc FROM documents ORDER BY doc")]
        for name in names if doc is None else [n for n in names if n == doc]:
            pages = [Page(n, text) for n, text in
                     con.execute("SELECT page, text FROM pages WHERE doc = ? ORDER BY page", (name,))]
            yield name, pages, [row[0] for row in con.execute("SELECT name FROM fields WHERE doc = ?", (name,))]


def one_line(report):
    kind = KINDS.get(report["kind"], "nothing it knows")
    plural = lambda n, word: f"{n} {word}{'' if n == 1 else 's'}"
    return (f"{plural(report['pages'], 'page')} ({report['text_pages']} with text), read as {kind}, "
            f"{plural(sum(report['fields_now'].values()), 'value')}")


def ingested(summary, db, started):
    """After an upload: one line in the terminal always, and the reader's report in the debug log."""
    try:
        for doc, pages, names in stored(db, summary["doc"]):
            report = reader_report(pages, names, text=level() == "text")
            terminal.info("read %s: %s", doc, one_line(report))
            log("ingest", doc=doc, skipped=summary["skipped"], redactions=summary["redactions"],
                ms=round(1000 * (time.perf_counter() - started)), reader=report)
    except Exception as error:   # a fault in the log must never fail the upload
        terminal.warning("debug: no report for %s (%s)", summary.get("doc"), type(error).__name__)


# ---- the plan and the chat ----

def plan_summary(plan):
    """Each section's status, and what a blocked one waits on. Names and reasons, no values."""
    text = level() == "text"
    sections = {}
    for name, section in plan["sections"].items():
        entry = {"status": section["status"]}
        if section["status"] == "blocked":
            keys = ("name", "coverage_tier", "reason") + (("plan",) if text else ())
            entry["missing"] = [{key: item[key] for key in keys if item.get(key)} for item in section["missing"]]
            if section.get("waiting_on"):
                entry["waiting_on"] = section["waiting_on"]
        elif section["status"] == "error":
            entry["message"] = masked(section["message"])
        else:
            entry["inputs"] = dict(Counter(item.get("source", "document") for item in section["inputs"]))
        sections[name] = entry
    return {"ready": plan["ready"], "sections": sections}


def planned(plan, started, changed=None):
    if level():
        log("plan", ms=round(1000 * (time.perf_counter() - started)),
            **({"what_if": sorted(changed)} if changed is not None else {}), **plan_summary(plan))
    return plan


def watch_chat(question, agent, events):
    """Pass the chat's events through; when the stream ends, log what kinds they were."""
    if not level():
        yield from events
        return
    started, kinds, tools, done, error = time.perf_counter(), Counter(), [], {}, None
    try:
        for event in events:
            kinds[event["type"]] += 1
            if event["type"] == "tool_call":
                tools.append(event["name"])
            elif event["type"] == "done":
                done = event
            elif event["type"] == "error":
                error = event["message"]
            yield event
    finally:
        details = {"agent": agent, "question_characters": len(question), "events": dict(kinds), "tools": tools,
                   "answer_characters": len(done.get("answer") or ""), "citations": len(done.get("citations") or []),
                   "ms": round(1000 * (time.perf_counter() - started))}
        if error:
            details["error"] = masked(error)
        if level() == "text":
            details["question"] = question
        log("chat", **details)


# ---- every request ----

class DebugLog:
    """ASGI middleware: one line per request. Plain ASGI, so it does not buffer the chat stream."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or not level():
            return await self.app(scope, receive, send)
        started, status = time.perf_counter(), None

        async def watch(message):
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
            await send(message)

        headers = dict(scope["headers"])
        # The path, and the names of the query's keys: a search's words stay out of the log.
        query = sorted({part.split("=")[0] for part in scope.get("query_string", b"").decode("latin-1").split("&") if part})
        seen = {"method": scope["method"], "path": scope["path"], **({"query": query} if query else {}),
                "user": user_tag(headers.get(b"x-firstpaycheck-user", b"").decode("latin-1") or settings.LOCAL_USER)}
        try:
            await self.app(scope, receive, watch)
        except Exception as error:
            log("error", **seen, error=type(error).__name__, at_code=frames(error),
                **({"trace": traceback.format_exception(error)} if level() == "text" else {}))
            raise
        finally:
            log("request", **seen, status=status, ms=round(1000 * (time.perf_counter() - started)))


# ---- python -m api.debug ----

def printed(doc, report):
    count = lambda found: ", ".join(f"{name} {n}" for name, n in found.items()) or "none"
    lines = [
        doc,
        f"  {report['pages']} pages, {report['text_pages']} with text, {report['two_column_pages']} in two columns; "
        f"{report['words']:,} words, {report['words_in_sentences']:,} read as sentences",
        f"  read as: {KINDS.get(report['kind'], 'nothing it knows')}   (cue words: {count(report['cues'])})",
        f"  values: {sum(report['fields_stored'].values())} stored, {sum(report['fields_now'].values())} found by the reader now",
        f"  found: {count(report['fields_now'])}",
        f"  layout: {report['lines']} lines, {report['paragraphs']} paragraphs, {report['table_rows']} table rows",
        f"  plans: {report['plan_words']} plan-type words (PPO, HMO, HDHP...), {report['rows_naming_a_plan']} table rows "
        f"naming one, {report['plan_header_rows']} usable header rows",
        f"  match: {report['match_sentences']} sentences mention one, {report['match_formulas']} read as a formula",
        f"  amounts: {report['money_amounts']} in dollars, {report['percents']} percents, {report['dates']} dates",
        f"  terms: {count(report['terms'])}",
    ]
    lines += [f"  why: {reason}" for reason in report["why"]]
    for label, pieces in report.get("text", {}).items():
        lines += [f"  {label}:"] + [f"    {piece}" for piece in pieces]
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description="How the reader read each stored document. Counts only, unless --text.")
    parser.add_argument("--db", type=Path, default=None, help="the store to read (default: data/firstpaycheck.sqlite)")
    parser.add_argument("--text", action="store_true",
                        help="also print the redacted text the reader could not use; not for pasting into an AI tool")
    parser.add_argument("--json", action="store_true", help="one JSON object a line")
    args = parser.parse_args(argv)
    db = args.db or settings.db_path()
    found = False
    for doc, pages, names in stored(db):
        found = True
        report = reader_report(pages, names, text=args.text)
        print(json.dumps({"doc": doc, **report}) if args.json else printed(doc, report) + "\n")
    if not found:
        print(f"No documents in {db}.")


if __name__ == "__main__":
    main()
