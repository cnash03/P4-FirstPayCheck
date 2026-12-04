"""The routes. Each one calls the documents code or the engine and returns what it gave back.

    uvicorn api.main:app            # http://localhost:8000/docs lists every route
    uvicorn api.main:app --reload   # while developing

Every route on `secured` needs the API token, and the API only answers this computer; see
api/security.py. Add new routes to `secured`, not to `app`: tests/api/test_security.py fails
if a route answers without the token.

Each signed-in person has their own store and profile. The app's server names the person in
the X-FirstPaycheck-User header; a route reads their files through `Workspace`, never a
shared path.

Uploaded PDFs are parsed and redacted, then thrown away: only redacted text reaches the store.
"""
import json
import logging
import os
import tempfile
import time
from datetime import date
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Literal, Optional

from fastapi import APIRouter, Depends, FastAPI, HTTPException, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, ValidationError

import search                   # docs/search.py; api/__init__.py puts docs/ on the import path
import store                    # docs/store.py
from cite import get_page_tool  # docs/cite.py
from parse import ParseError    # docs/parse.py

from engine import load_config
from engine.benefits_cost import CREDIT_LEFTOVER

from . import chat, debug, reading, settings
from .plan import build_plan, disagreements, source
from .profile import load_profile, merged, save_profile
from .security import LocalOnly, api_token, current_user, require_token, token_path


@asynccontextmanager
async def lifespan(_app):
    api_token()   # create data/api_token on the first start, so the app's server can read it
    print(f"API token: {token_path()} (the app's server reads it; paste it into Authorize on /docs)")
    if debug.level():
        print(f"Debug log ({debug.level()}): {debug.log_path()}")
        debug.log("start", level=debug.level(), agent=os.environ.get("FIRSTPAYCHECK_AGENT", "stub"))
    yield


app = FastAPI(title="FirstPaycheck API", version="0.1", lifespan=lifespan,
              description="Routes over the documents code and the financial engine. No math lives here. "
                          "Every route but /health needs the bearer token in data/api_token.")
# No CORS on purpose: browsers call the app's own server, which calls this API with the token.
app.add_middleware(LocalOnly)
app.add_middleware(debug.DebugLog)   # added last, so it also sees what LocalOnly refuses
secured = APIRouter(dependencies=[Depends(require_token)])

NUMBER_UNITS = {"usd_per_year", "usd_per_paycheck", "percent", "months"}
# The choices an enum field can be corrected to. A value made of several parts (a match formula,
# a stock grant) is typed in on the Documents screen instead, where it has a form of its own.
CHOICES = {"offer.pay_frequency": set(load_config().get("pay_periods")),
           "health.plan_type": {"hdhp", "ppo", "hmo", "epo"},
           "benefits.credit_leftover_to": set(CREDIT_LEFTOVER)}
log = logging.getLogger("uvicorn.error")   # shows in the terminal uvicorn runs in


class Workspace:
    """One person's files: their SQLite store and their profile."""

    def __init__(self, user: str = Depends(current_user)):
        self.user = user
        self.db = settings.db_path(user)

    def profile(self):
        return load_profile(self.user)

    def fields(self, **filters):
        return store.get_fields(db_path=self.db, **filters)

    def plan(self, profile, changed=None):
        started = time.perf_counter()
        return debug.planned(build_plan(profile, self.fields(), store.list_documents(self.db)), started, changed)

    def ingest(self, path):
        """Store one PDF. A file that cannot be read gets a reason the person can act on."""
        name = Path(path).name
        started = time.perf_counter()
        try:
            summary = store.ingest_file(path, self.db)
        except ParseError as error:
            # The parser's message carries a file path; the browser gets the name and what to do.
            reason = str(error)
            if "password-protected" in reason:
                why, detail = "password", "It needs a password to open. Save a copy without the password and upload that."
            elif "encrypted" in reason:
                why, detail = "encrypted", "It is encrypted in a way this computer cannot open. Print it to a new PDF and upload that."
            else:
                why, detail = "not_a_pdf", "It could not be read as a PDF."
            log.warning("upload refused: %s", reason)
            debug.log("ingest_refused", doc=name, why=why)
            raise HTTPException(422, detail)
        except Exception as error:
            # Never a bare 500: say which step failed here, and leave the full trace in this log.
            log.exception("upload failed while reading %s", name)
            debug.log("ingest_failed", doc=name, error=type(error).__name__, at_code=debug.frames(error))
            raise HTTPException(500, f"It could not be processed ({type(error).__name__}). The details are in the API's log.")
        debug.ingested(summary, self.db, started)
        return summary


# ---- reference data ----

@app.get("/health", tags=["reference"], summary="Is the API up")
def health():
    return {"ok": True}


@secured.get("/disclaimer", tags=["reference"], summary="Advisor disclaimer wording (safety/disclaimer.json)")
def disclaimer():
    text = json.loads((settings.ROOT / "safety" / "disclaimer.json").read_text())
    return {key: text[key] for key in ("plan_screen", "estimate_note", "chat_footer")}


@secured.get("/glossary", tags=["reference"], summary="Beginner glossary (docs/glossary.json)")
def glossary():
    return json.loads((settings.ROOT / "docs" / "glossary.json").read_text())


@secured.get("/quiz/options", tags=["reference"], summary="Choices the quiz offers that come from the tax config")
def quiz_options():
    config = load_config()
    return {"tax_year": config.tax_year, "cities_with_local_tax": sorted(config.get("local")),
            "pay_frequencies": list(config.get("pay_periods"))}


# ---- documents ----

@secured.get("/documents", tags=["documents"], summary="Uploaded documents, with redaction counts")
def list_documents(mine: Workspace = Depends()):
    # text_pages is 0 for a scan: a PDF of page images has nothing to read values from.
    # notes say why a document gave fewer values than expected, and where to type them in.
    documents = store.list_documents(mine.db)
    notes = reading.notes_for(mine.db, documents)
    return [{**d, "notes": notes[d["doc"]],
             "text_pages": sum(bool(store.get_page(d["doc"], n, mine.db)) for n in range(1, d["n_pages"] + 1))}
            for d in documents]


@secured.delete("/documents/{doc}", tags=["documents"], summary="Remove one document and the values read from it")
def remove_document(doc: str, mine: Workspace = Depends()):
    if not store.delete_document(doc, mine.db):
        raise HTTPException(404, f"no document {doc}")
    return {"ok": True}


@secured.post("/documents", tags=["documents"], summary="Upload one PDF: redact, store and extract its fields")
async def upload_document(file: UploadFile, mine: Workspace = Depends()):
    name = Path(file.filename or "").name
    if not name.lower().endswith(".pdf"):
        raise HTTPException(415, "Only PDF files can be uploaded.")
    # The original holds personal details, so it lives only until ingest has redacted it.
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / name
        size = 0
        with open(path, "wb") as out:   # copied a piece at a time, so a large file is never held in memory
            while chunk := await file.read(1024 * 1024):
                size += len(chunk)
                if size > settings.MAX_UPLOAD_BYTES:
                    raise HTTPException(413, f"It is over {settings.MAX_UPLOAD_MB} MB.")
                out.write(chunk)
        return mine.ingest(path)


@secured.post("/documents/samples", tags=["documents"], summary="Load the three synthetic sample documents")
def load_samples(mine: Workspace = Depends()):
    return [mine.ingest(settings.SAMPLES / name) for name in settings.SAMPLE_DOCS]


@secured.get("/documents/{doc}/pages/{page}", tags=["documents"], summary="One page's redacted text")
def get_page(doc: str, page: int, mine: Workspace = Depends()):
    result = get_page_tool(doc, page, mine.db)
    if "error" in result:
        raise HTTPException(404, result["error"])
    return result


@secured.get("/search", tags=["documents"], summary="Search the redacted pages (the agent's search_documents)")
def search_documents(q: str, k: int = 3, doc: Optional[str] = None, mine: Workspace = Depends()):
    return search.search_documents(q, k=k, doc=doc, db_path=mine.db)


# ---- extracted fields ----

class FieldConfirmation(BaseModel):
    id: str
    value: Optional[Any] = None   # only when the new hire corrected what was read


class Confirmations(BaseModel):
    fields: list[FieldConfirmation]


def correction_refused(field, value):
    """Why a corrected value cannot be taken for this field; None when it can."""
    unit = field["unit"]
    if unit in NUMBER_UNITS:
        if isinstance(value, bool) or not isinstance(value, (int, float)) or value < 0:
            return "needs a number of zero or more"
    elif unit == "boolean":
        if not isinstance(value, bool):
            return "needs true or false"
    elif unit == "date":
        try:
            date.fromisoformat(value)
        except (TypeError, ValueError):
            return "needs a date as YYYY-MM-DD"
    elif unit == "enum":
        if value not in CHOICES.get(field["name"], ()):
            return f"needs one of {sorted(CHOICES.get(field['name'], ()))}"
    else:
        return "has several parts; type it in on the Documents screen instead"
    return None


def with_cite(record):
    return {**record, "cite": source(record)["cite"]}


@secured.get("/fields", tags=["fields"], summary="Extracted values, each with its page and confirmed status")
def list_fields(doc: Optional[str] = None, status: Optional[str] = None, mine: Workspace = Depends()):
    # differs_from: other documents that state this same field with another value.
    differ = disagreements(mine.fields())
    return [{**with_cite(r), "differs_from": differ.get(r["id"], [])} for r in mine.fields(doc=doc, status=status)]


@secured.post("/fields/confirm", tags=["fields"], summary="Confirm fields, optionally with a corrected value")
def confirm_fields(body: Confirmations, mine: Workspace = Depends()):
    known = {r["id"]: r for r in mine.fields()}
    for item in body.fields:
        if item.id not in known:
            raise HTTPException(404, f"no field {item.id}")
        if item.value is not None:
            refused = correction_refused(known[item.id], item.value)
            if refused:
                raise HTTPException(422, f"{item.id} {refused}")
    out = []
    for item in body.fields:
        if "value" in item.model_fields_set and item.value is not None:
            out.append(store.confirm_field(item.id, item.value, db_path=mine.db))
        else:
            out.append(store.confirm_field(item.id, db_path=mine.db))
    debug.log("fields_confirmed", fields=len(out), corrected=sum(item.value is not None for item in body.fields))
    return [with_cite(r) for r in out]


# ---- profile ----

def checked(apply, changes):
    try:
        return apply(changes)
    except ValidationError as error:
        raise HTTPException(422, json.loads(error.json(include_url=False, include_context=False)))


@secured.get("/profile", tags=["profile"], summary="The saved quiz answers and dashboard controls")
def get_profile(mine: Workspace = Depends()):
    return mine.profile()


@secured.patch("/profile", tags=["profile"], summary="Save some profile keys; the rest stay as they are")
def patch_profile(changes: dict[str, Any], mine: Workspace = Depends()):
    saved = checked(lambda c: save_profile(c, mine.user), changes)
    debug.log("profile_saved", keys=sorted(changes))   # which answers changed, not what they are
    return saved


# ---- the plan ----

@secured.get("/plan", tags=["plan"], summary="Every dashboard section, from the saved profile and confirmed fields")
def get_plan(mine: Workspace = Depends()):
    return mine.plan(mine.profile())


@secured.post("/plan/what-if", tags=["plan"], summary="The same plan with some profile keys changed; nothing is saved")
def what_if(changes: dict[str, Any], mine: Workspace = Depends()):
    return mine.plan(checked(lambda c: merged(mine.profile(), c), changes), changed=changes)


# ---- chat ----

class Turn(BaseModel):
    """One earlier message in the chat: what the person asked, or the answer they got."""
    role: Literal["user", "assistant"]
    content: str = Field(max_length=8000)


class Question(BaseModel):
    question: str
    # The conversation so far, oldest first, so a follow-up ("and the Denver job?") makes sense.
    # Kept in the browser's memory for the open panel only, never in browser storage.
    history: list[Turn] = Field(default=[], max_length=20)


@secured.post("/chat", tags=["chat"], summary="Ask a question; the answer streams as server-sent events")
def ask(body: Question, mine: Workspace = Depends()):
    history = [turn.model_dump() for turn in body.history]
    events = debug.watch_chat(body.question, os.environ.get("FIRSTPAYCHECK_AGENT", "stub"),
                              chat.events(body.question, mine.profile(), mine.db, history))
    return StreamingResponse(chat.sse(events), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


# ---- start over ----

@secured.delete("/data", tags=["reference"], summary="Start over: delete your store and your saved profile")
def start_over(mine: Workspace = Depends()):
    for path in (mine.db, settings.profile_path(mine.user)):   # the API token and other people's files stay
        path.unlink(missing_ok=True)
    debug.forget()   # the debug log names the documents, and at its text level quotes them
    return {"ok": True}


app.include_router(secured)
