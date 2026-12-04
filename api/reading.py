"""Why a document gave fewer values than expected, in words for the person who uploaded it.

The reader works by rules (docs/extract.py): it takes figures from tables and from sentences
worded a few known ways. A benefits overview that describes its plans in sentences gives it
little. These notes say so on the document's card and point to where the value can be typed in.
Worked out from counts (api/debug.py, reader_report), so no document text is involved.
"""
from . import debug

CLEAR = 2    # cue words that make a document's kind clear
_seen = {}   # (store, document, when it was stored) -> notes; a document does not change once stored


def advice(report):
    """Short notes for one document, from its reader report. [] when nothing needs saying."""
    found = report["fields_now"]
    if not report["text_pages"]:
        return []                        # a scan: the card already says there is no text to read
    # One stray cue word is not enough to say what a document is, or what it should have held.
    if report["kind"] is None or (not found and report["cues"][report["kind"]] < CLEAR):
        return ["Not an offer letter, pay stub, benefits guide or stock award, so no values are read from it."]
    notes = []
    if report["kind"] == "benefits_guide":
        if not any(name.startswith("health.") for name in found):
            notes.append("Its health plans are not set out as a table of figures. Type them in under Health plans.")
        if report["match_sentences"] and "retirement.match_tiers" not in found:
            notes.append("It mentions a 401(k) match, but not as a formula. Type it in under 401(k) match.")
    elif report["kind"] == "offer_letter" and "offer.annual_salary" not in found:
        notes.append("No salary was found in it. Type yours in on the Pay card.")
    elif report["kind"] == "stock_award" and "rsu.grant" not in found:
        notes.append("Its vesting schedule could not be worked out. Type the grant in under Stock grant (RSUs).")
    return notes


def notes_for(db, documents):
    """{document name: notes} for the documents list_documents() returned."""
    wanted = {d["doc"]: (str(db), d["doc"], d["ingested_at"]) for d in documents}
    if any(key not in _seen for key in wanted.values()):
        for doc, pages, names in debug.stored(db):
            if doc in wanted and wanted[doc] not in _seen:
                _seen[wanted[doc]] = advice(debug.reader_report(pages, names))
    return {doc: _seen.get(key, []) for doc, key in wanted.items()}
