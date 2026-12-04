"""The routes: upload and confirm, the profile, and the reference data.

Checks from the proposal: /docs lists every route, the confirmation screen gets each value
with its page, and nothing but redacted text is saved.
"""
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
ROUTES = {
    ("GET", "/health"), ("GET", "/disclaimer"), ("GET", "/glossary"), ("GET", "/quiz/options"),
    ("GET", "/documents"), ("POST", "/documents"), ("POST", "/documents/samples"), ("DELETE", "/documents/{doc}"),
    ("GET", "/documents/{doc}/pages/{page}"), ("GET", "/search"),
    ("GET", "/fields"), ("POST", "/fields/confirm"),
    ("GET", "/profile"), ("PATCH", "/profile"),
    ("GET", "/plan"), ("POST", "/plan/what-if"), ("POST", "/chat"), ("DELETE", "/data"),
}


def test_docs_page_lists_every_route(client):
    assert client.get("/docs").status_code == 200
    paths = client.get("/openapi.json").json()["paths"]
    listed = {(method.upper(), path) for path, methods in paths.items() for method in methods}
    assert listed == ROUTES


def test_disclaimer_and_glossary_are_the_shared_files(client):
    wording = json.loads((ROOT / "safety" / "disclaimer.json").read_text())
    assert client.get("/disclaimer").json() == {k: wording[k] for k in ("plan_screen", "estimate_note", "chat_footer")}
    assert client.get("/glossary").json() == json.loads((ROOT / "docs" / "glossary.json").read_text())


def test_quiz_cities_come_from_the_tax_config(client):
    options = client.get("/quiz/options").json()
    assert options["tax_year"] == 2026 and "Denver" in options["cities_with_local_tax"]
    assert "Aurora" not in options["cities_with_local_tax"]     # repealed in 2025 (config note)
    assert options["pay_frequencies"] == ["weekly", "biweekly", "semimonthly", "monthly"]


def test_samples_load_with_fields_and_pages(loaded):
    docs = {d["doc"]: d for d in loaded.get("/documents").json()}
    assert set(docs) == {"offer_letter.pdf", "benefits_guide.pdf", "pay_stub.pdf"}
    fields = loaded.get("/fields").json()
    assert len(fields) == 51 and all(f["status"] == "unconfirmed" for f in fields)
    salary = next(f for f in fields if f["id"] == "offer_letter.pdf:offer.annual_salary")
    assert (salary["value"], salary["page"], salary["cite"]) == (90000, 1, "[offer_letter.pdf p1]")
    assert salary["differs_from"] == [] and all(d["text_pages"] == d["n_pages"] for d in docs.values())


def test_upload_keeps_only_redacted_text(client, tmp_path):
    pdf = (ROOT / "samples" / "pay_stub.pdf").read_bytes()
    summary = client.post("/documents", files={"file": ("pay_stub.pdf", pdf, "application/pdf")}).json()
    assert summary["doc"] == "pay_stub.pdf" and summary["redactions"]["SSN"] == 1
    # The original PDF is not kept: the data folder holds the store and the API token, nothing else.
    assert sorted(p.name for p in tmp_path.iterdir()) == ["api_token", "firstpaycheck.sqlite"]
    page = client.get("/documents/pay_stub.pdf/pages/1").json()
    assert page["cite"] == "[pay_stub.pdf p1]" and "[SSN]" in page["text"]
    pii = json.loads((ROOT / "samples" / "answers" / "pay_stub.json").read_text())["pii"]
    assert pii and not any(value in page["text"] for value in pii)
    assert not any(value in json.dumps(summary) for value in pii)


def test_upload_refuses_what_is_not_a_pdf(client):
    assert client.post("/documents", files={"file": ("notes.txt", b"hi", "text/plain")}).status_code == 415
    bad = client.post("/documents", files={"file": ("broken.pdf", b"not a pdf", "application/pdf")})
    assert bad.status_code == 422 and bad.json()["detail"] == "It could not be read as a PDF."


def test_missing_page_is_404(loaded):
    assert loaded.get("/documents/offer_letter.pdf/pages/99").status_code == 404
    assert loaded.get("/documents/nothing.pdf/pages/1").status_code == 404


def test_confirm_marks_fields_and_takes_a_correction(loaded):
    salary, frequency = "offer_letter.pdf:offer.annual_salary", "offer_letter.pdf:offer.pay_frequency"
    out = loaded.post("/fields/confirm", json={"fields": [{"id": salary, "value": 92000}, {"id": frequency}]}).json()
    assert [(f["value"], f["status"]) for f in out] == [(92000, "confirmed"), ("biweekly", "confirmed")]
    assert len(loaded.get("/fields", params={"status": "confirmed"}).json()) == 2


def test_confirm_refuses_unknown_ids_and_bad_numbers(loaded):
    salary = "offer_letter.pdf:offer.annual_salary"
    assert loaded.post("/fields/confirm", json={"fields": [{"id": "nope"}]}).status_code == 404
    for bad in ("ninety", -5, True):
        assert loaded.post("/fields/confirm", json={"fields": [{"id": salary, "value": bad}]}).status_code == 422
    assert loaded.get("/fields", params={"status": "confirmed"}).json() == []


def test_profile_saves_on_the_server_and_merges(client, tmp_path):
    assert client.get("/profile").json()["filing_status"] is None
    client.patch("/profile", json={"filing_status": "single", "city": "Denver"})
    saved = client.patch("/profile", json={"student_loans": [{"balance": 25000, "rate_percent": 4.5}]}).json()
    assert (saved["filing_status"], saved["city"]) == ("single", "Denver")
    assert saved["student_loans"] == [{"balance": 25000, "rate_percent": 4.5, "term_years": 10, "type": "federal"}]
    assert json.loads((tmp_path / "profile.json").read_text()) == saved == client.get("/profile").json()


def test_profile_refuses_bad_values(client):
    for bad in ({"filing_status": "nope"}, {"emergency_fund_months": -1}, {"not_a_key": 1},
                {"student_loans": [{"balance": 100, "rate_percent": 5, "term_years": 0}]}):
        assert client.patch("/profile", json=bad).status_code == 422
    assert client.get("/profile").json()["filing_status"] is None


def test_search_labels_hits_with_their_page(loaded):
    hits = loaded.get("/search", params={"q": "401(k) match"}).json()
    assert hits and hits[0]["cite"] == "[benefits_guide.pdf p7]"


def test_start_over_clears_the_store_and_profile(ready, tmp_path):
    assert ready.delete("/data").json() == {"ok": True}
    assert ready.get("/documents").json() == [] and ready.get("/fields").json() == []
    assert ready.get("/profile").json()["filing_status"] is None


# ---- correcting a value of any kind, so a wrong reading is never a dead end ----

def test_a_choice_a_date_and_a_yes_or_no_can_be_corrected(loaded):
    by_name = {f["name"]: f for f in loaded.get("/fields").json() if not f.get("plan")}
    fix = lambda name, value: loaded.post("/fields/confirm", json={"fields": [{"id": by_name[name]["id"], "value": value}]})
    assert fix("offer.pay_frequency", "monthly").json()[0]["value"] == "monthly"
    assert fix("offer.start_date", "2027-02-01").json()[0]["value"] == "2027-02-01"
    assert fix("espp.lookback", False).json()[0]["value"] is False
    plan_type = next(f for f in loaded.get("/fields").json() if f["name"] == "health.plan_type")
    assert loaded.post("/fields/confirm", json={"fields": [{"id": plan_type["id"], "value": "epo"}]}).json()[0]["value"] == "epo"
    assert all(f["status"] == "confirmed" for f in loaded.get("/fields").json() if f["id"] in {by_name[n]["id"] for n in ("offer.pay_frequency", "offer.start_date", "espp.lookback")})


@pytest.mark.parametrize("name,bad,why", [
    ("offer.pay_frequency", "fortnightly", "needs one of"),
    ("offer.pay_frequency", 26, "needs one of"),
    ("offer.start_date", "next spring", "needs a date"),
    ("offer.start_date", "2027-02-31", "needs a date"),
    ("espp.lookback", "yes", "needs true or false"),
    ("offer.annual_salary", "a lot", "needs a number"),
    ("retirement.match_tiers", [{"match_percent": 50, "up_to_percent_of_pay": 6}], "type it in"),
])
def test_a_correction_of_the_wrong_kind_is_refused(loaded, name, bad, why):
    field = next(f for f in loaded.get("/fields").json() if f["name"] == name)
    answer = loaded.post("/fields/confirm", json={"fields": [{"id": field["id"], "value": bad}]})
    assert answer.status_code == 422 and why in answer.json()["detail"]
    assert next(f for f in loaded.get("/fields").json() if f["id"] == field["id"])["value"] == field["value"]   # unchanged


def test_correcting_one_of_two_documents_that_disagree_settles_it(client, quiz, tmp_path):
    """Two offers state a different pay frequency. Correcting one to match the other is enough."""
    from reportlab.lib.pagesizes import letter
    from reportlab.pdfgen import canvas

    def offer(name, paid):
        page = canvas.Canvas(str(tmp_path / name), pagesize=letter)
        for n, line in enumerate(["We are pleased to offer you the role. This offer of employment is from Northwind.",
                                  f"Your annual base salary will be $90,000, paid {paid}."]):
            page.drawString(72, 720 - 16 * n, line)
        page.save()
        with open(tmp_path / name, "rb") as pdf:
            client.post("/documents", files={"file": (name, pdf, "application/pdf")})

    offer("offer_a.pdf", "biweekly"); offer("offer_b.pdf", "monthly")
    client.post("/fields/confirm", json={"fields": [{"id": f["id"]} for f in client.get("/fields").json()]})
    client.patch("/profile", json=quiz)
    waiting = client.get("/plan").json()["sections"]["paycheck"]
    assert waiting["status"] == "blocked" and [m["reason"] for m in waiting["missing"]] == ["conflict"]
    client.post("/fields/confirm", json={"fields": [{"id": "offer_b.pdf:offer.pay_frequency", "value": "biweekly"}]})
    assert client.get("/plan").json()["sections"]["paycheck"]["status"] == "ok"
