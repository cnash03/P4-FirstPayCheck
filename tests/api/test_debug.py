"""The debug log: off unless asked for, and at its first level free of what the documents say."""
import json
import re
import sqlite3

import pytest

from api import debug, settings
from parse import Page


@pytest.fixture
def on(monkeypatch, client):
    monkeypatch.setenv("FIRSTPAYCHECK_DEBUG", "1")
    return client


def lines():
    path = debug.log_path()
    return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []


def events(name):
    return [line for line in lines() if line["event"] == name]


def test_off_by_default(ready):
    ready.get("/plan")
    ready.post("/chat", json={"question": "What is my take-home pay?"})
    assert not debug.log_path().exists()


@pytest.mark.parametrize("value,level", [("", None), ("0", None), ("off", None), ("1", "on"), ("true", "on"),
                                         ("debug", "on"), ("text", "text"), ("TEXT", "text")])
def test_levels(monkeypatch, value, level):
    monkeypatch.setenv("FIRSTPAYCHECK_DEBUG", value)
    assert debug.level() == level


def test_what_a_session_leaves_in_the_log(on, quiz):
    on.post("/documents/samples")
    on.post("/fields/confirm", json={"fields": [{"id": f["id"]} for f in on.get("/fields").json()]})
    on.patch("/profile", json=quiz)
    on.get("/plan")
    on.post("/plan/what-if", json={"retirement_401k_per_year": 6000})
    on.get("/search", params={"q": "vesting schedule"})
    with on.stream("POST", "/chat", json={"question": "How much will my first paycheck be?"}) as answer:
        answer.read()

    read = {line["doc"]: line["reader"] for line in events("ingest")}
    assert set(read) == set(settings.SAMPLE_DOCS)
    guide = read["benefits_guide.pdf"]
    assert guide["kind"] == "benefits_guide" and guide["plan_header_rows"] >= 1 and guide["match_formulas"] >= 1
    assert guide["fields_stored"] == guide["fields_now"] and guide["fields_now"]["retirement.match_tiers"] == 1
    assert guide["why"] == [] and "text" not in guide
    assert read["offer_letter.pdf"]["kind"] == "offer_letter" and read["pay_stub.pdf"]["kind"] == "pay_stub"

    assert events("fields_confirmed")[0]["corrected"] == 0
    assert events("profile_saved")[0]["keys"] == sorted(quiz)
    plan, what_if = events("plan")
    assert {name: section["status"] for name, section in plan["sections"].items()} == {
        "paycheck": "ok", "benefits": "ok", "contribution_order": "ok", "espp": "ok", "split": "ok", "timeline": "ok"}
    assert plan["sections"]["paycheck"]["inputs"]["document"] >= 1      # where its figures came from, by kind
    assert what_if["what_if"] == ["retirement_401k_per_year"]
    chat = events("chat")[0]
    assert (chat["agent"], chat["tools"], chat["events"]["done"]) == ("stub", ["search_documents", "paycheck"], 1)
    assert chat["question_characters"] == 35 and chat["answer_characters"] > 0 and "question" not in chat

    requests = {(line["method"], line["path"]): line for line in events("request")}
    assert requests[("GET", "/plan")]["status"] == 200 and requests[("GET", "/plan")]["user"] == "local"
    assert requests[("GET", "/search")]["query"] == ["q"]


def test_the_first_level_holds_nothing_the_documents_say(on, quiz):
    """No sentence from a page, no text a value was read from, no quiz answer, no question."""
    on.post("/documents/samples")
    fields = on.get("/fields").json()
    on.post("/fields/confirm", json={"fields": [{"id": f["id"]} for f in fields]})
    on.patch("/profile", json=quiz)
    on.get("/plan")
    on.get("/search", params={"q": "vesting schedule"})
    with on.stream("POST", "/chat", json={"question": "How much is the Summit deductible?"}) as answer:
        answer.read()
    log = debug.log_path().read_text()

    with sqlite3.connect(settings.db_path()) as con:
        pages = [text for (text,) in con.execute("SELECT text FROM pages")]
    said = {" ".join(words[i:i + 4]) for text in pages for words in [text.split()] for i in range(len(words) - 3)}
    assert len(said) > 500
    assert [phrase for phrase in said if phrase in log] == []
    assert [f["source_text"] for f in fields if len(f["source_text"]) > 6 and f["source_text"] in log] == []
    assert [f["plan"] for f in fields if f.get("plan") and f["plan"] in log] == []
    for private in ("vesting schedule", "Summit deductible", "Denver", "25000"):
        assert private not in log


def test_a_blocked_section_says_what_it_waits_on(on):
    on.post("/documents/samples")
    on.get("/plan")
    paycheck = events("plan")[0]["sections"]["paycheck"]
    assert paycheck["status"] == "blocked"
    assert {"name": "offer.annual_salary", "reason": "unconfirmed"} in paycheck["missing"]
    assert {item["reason"] for item in paycheck["missing"]} == {"unconfirmed", "quiz"}


MATCH = "Benefits guide. The company match is generous and is paid every period. Your deductible is low."


def test_reader_report_says_why_nothing_was_found():
    report = debug.reader_report([Page(1, MATCH)], [])
    assert (report["kind"], report["match_sentences"], report["match_formulas"], report["plan_words"]) == ("benefits_guide", 1, 0, 0)
    assert len(report["why"]) == 2 and "PPO" in report["why"][0] and "1 sentence mentions a match" in report["why"][1]
    assert "text" not in report and "generous" not in json.dumps(report)
    # The text level quotes the sentence the reader could not use.
    assert debug.reader_report([Page(1, MATCH)], [], text=True)["text"]["unread_match_sentences"] == [
        "The company match is generous and is paid every period."]

    assert debug.reader_report([Page(1, ""), Page(2, "  ")], [])["why"] == ["No readable text: the pages are pictures (a scan)."]
    assert "no reader was run" in debug.reader_report([Page(1, "Moving costs are repaid within thirty days.")], [])["why"][0]
    # A store filled by an older reader: the values found now differ from the ones stored.
    reads = debug.reader_report([Page(1, "Benefits guide. We match 50% of your contributions up to the IRS limit.")], [])
    assert reads["fields_now"] == {"retirement.match_tiers": 1} and "upload the file again" in reads["why"][0]


def test_the_text_level_adds_the_question(monkeypatch, ready):
    monkeypatch.setenv("FIRSTPAYCHECK_DEBUG", "text")
    with ready.stream("POST", "/chat", json={"question": "What is my take-home pay?"}) as answer:
        answer.read()
    assert events("chat")[0]["question"] == "What is my take-home pay?"


def test_an_error_message_loses_its_numbers(monkeypatch):
    monkeypatch.setenv("FIRSTPAYCHECK_DEBUG", "1")
    assert debug.masked("annual_salary must be zero or more, got -90000") == "annual_salary must be zero or more, got -#####"
    monkeypatch.setenv("FIRSTPAYCHECK_DEBUG", "text")
    assert debug.masked("got -90000") == "got -90000"


def test_a_refused_upload_and_a_refused_caller_are_logged(on, anonymous):
    on.post("/documents", files={"file": ("notes.pdf", b"not a pdf at all", "application/pdf")})
    assert events("ingest_refused") == [{**events("ingest_refused")[0], "doc": "notes.pdf", "why": "not_a_pdf"}]
    on.get("/plan", headers={"Authorization": "Bearer wrong"})
    on.get("/plan", headers={"Host": "evil.example"})
    assert [line["status"] for line in events("request") if line["path"] == "/plan"] == [401, 400]


def test_someone_signed_in_is_a_tag_not_an_id(on):
    on.get("/profile", headers={"X-FirstPaycheck-User": "google-1234567890"})
    user = events("request")[0]["user"]
    assert re.fullmatch(r"[0-9a-f]{8}", user) and "1234567890" not in debug.log_path().read_text()


def test_start_over_deletes_the_log_and_a_full_log_rolls_over(on, monkeypatch):
    on.get("/profile")
    assert debug.log_path().exists()
    on.delete("/data")
    assert [line["path"] for line in lines()] == ["/data"]     # only the start over itself
    monkeypatch.setattr(debug, "MAX_LOG_BYTES", 200)
    for _ in range(4):
        on.get("/profile")
    assert debug.log_path().with_name("debug.log.1").exists() and debug.log_path().stat().st_size < 600


def test_the_log_is_private_to_this_account(on):
    on.get("/profile")
    assert debug.log_path().stat().st_mode & 0o077 == 0


def test_the_command_reports_each_stored_document(loaded, capsys):
    debug.main([])
    out = capsys.readouterr().out
    assert "benefits_guide.pdf" in out and "read as: a benefits guide" in out and "values: 46 stored, 46 found by the reader now" in out
    assert "why:" not in out                      # the samples read cleanly
    debug.main(["--json"])
    assert {json.loads(line)["doc"] for line in capsys.readouterr().out.splitlines()} == set(settings.SAMPLE_DOCS)
    debug.main(["--db", str(settings.data_dir() / "none.sqlite")])
    assert "No documents" in capsys.readouterr().out


# ---- the notes on a document's card (api/reading.py), worked out from the same report ----

def test_a_document_card_says_why_values_are_missing(client, tmp_path):
    from reportlab.lib.pagesizes import letter
    from reportlab.pdfgen import canvas

    def upload(name, lines):
        page = canvas.Canvas(str(tmp_path / name), pagesize=letter)
        for n, line in enumerate(lines):
            page.drawString(72, 720 - 16 * n, line)
        page.save()
        with open(tmp_path / name, "rb") as pdf:
            assert client.post("/documents", files={"file": (name, pdf, "application/pdf")}).status_code == 200

    upload("overview.pdf", ["Benefits guide", "Your deductible depends on the plan you choose during open enrollment.",
                            "The company match is generous."])
    upload("policy.pdf", ["Moving costs are repaid within thirty days of the move."])
    client.post("/documents/samples")
    notes = {d["doc"]: d["notes"] for d in client.get("/documents").json()}
    assert notes["overview.pdf"] == [
        "Its health plans are not set out as a table of figures. Type them in under Health plans.",
        "It mentions a 401(k) match, but not as a formula. Type it in under 401(k) match."]
    assert notes["policy.pdf"] == ["Not an offer letter, pay stub, benefits guide or stock award, so no values are read from it."]
    assert notes["benefits_guide.pdf"] == notes["offer_letter.pdf"] == notes["pay_stub.pdf"] == []


def test_card_notes_by_kind():
    from api import reading
    read = lambda text: reading.advice(debug.reader_report([Page(1, text)], []))
    assert read("") == []                                         # a scan has its own message
    assert read("This offer of employment is for the role of Analyst. We are pleased to offer it.") == [
        "No salary was found in it. Type yours in on the Pay card."]
    assert read("About your stock award. The stock award vests over time.") == [
        "Its vesting schedule could not be worked out. Type the grant in under Stock grant (RSUs)."]
    # One stray cue word does not make a relocation policy an offer letter.
    assert read("Moving costs are covered. Please accept this offer of help within thirty days.") == [
        "Not an offer letter, pay stub, benefits guide or stock award, so no values are read from it."]
    assert read("Your stock award is $40,000. 25% vests annually.") == []
