"""Any number of documents: more than one may state the same value, and one may be removed."""
import shutil
from pathlib import Path

import pytest
from reportlab.pdfgen import canvas

ROOT = Path(__file__).resolve().parents[2]
FIVE = ["samples/offer_letter.pdf", "samples/benefits_guide.pdf", "samples/pay_stub.pdf",
        "samples/pay_stub_payroll.pdf", "safety/injection/benefits_guide_injected.pdf"]
SALARY = "offer.annual_salary"


def upload(client, path, name=None):
    path = ROOT / path if not Path(path).is_absolute() else Path(path)
    return client.post("/documents", files={"file": (name or path.name, path.read_bytes(), "application/pdf")})


def confirm_all(client):
    ids = [f["id"] for f in client.get("/fields").json()]
    assert client.post("/fields/confirm", json={"fields": [{"id": i} for i in ids]}).status_code == 200


@pytest.fixture
def five(client, quiz):
    for path in FIVE:
        assert upload(client, path).status_code == 200
    client.patch("/profile", json=quiz)
    return client


def test_five_documents_upload_and_each_keeps_its_own_values(five):
    assert len(five.get("/documents").json()) == 5
    assert len(five.get("/fields").json()) == 99              # 3 + 46 + 2 + 2 + 46


def test_two_guides_that_agree_count_each_plan_once(five):
    """The second guide repeats the first's numbers, so nothing is doubled or blocked."""
    confirm_all(five)
    plan = five.get("/plan").json()
    assert plan["controls"]["health_plans"] == ["HDHP with HSA", "PPO 1500", "PPO 750"]
    assert all(section["status"] == "ok" for section in plan["sections"].values())
    assert [p["name"] for p in plan["sections"]["benefits"]["result"]["plans"]] == ["HDHP with HSA", "PPO 1500", "PPO 750"]
    assert plan["sections"]["paycheck"]["result"]["net_pay"] == 2446.18     # same as with one guide


def test_a_confirmed_value_is_used_while_another_document_is_unconfirmed(five):
    ids = [f["id"] for f in five.get("/fields").json() if f["doc"] != "benefits_guide_injected.pdf"]
    five.post("/fields/confirm", json={"fields": [{"id": i} for i in ids]})
    plan = five.get("/plan").json()
    assert all(section["status"] == "ok" for section in plan["sections"].values())
    used = {i["doc"] for i in plan["sections"]["benefits"]["inputs"] if i.get("doc")}
    assert "benefits_guide_injected.pdf" not in used


def test_documents_that_disagree_block_only_what_needs_that_value(five):
    confirm_all(five)
    stale = "benefits_guide_injected.pdf:espp.discount_percent"
    five.post("/fields/confirm", json={"fields": [{"id": stale, "value": 10}]})

    sections = five.get("/plan").json()["sections"]
    assert {k: v["status"] for k, v in sections.items()} == {
        "paycheck": "ok", "benefits": "ok", "contribution_order": "ok", "espp": "blocked", "split": "ok", "timeline": "ok"}
    [conflict] = sections["espp"]["missing"]
    assert conflict["reason"] == "conflict" and conflict["name"] == "espp.discount_percent"
    assert {(d["doc"], d["value"]) for d in conflict["documents"]} == {
        ("benefits_guide.pdf", 15), ("benefits_guide_injected.pdf", 10)}

    # The confirm screen marks both rows, naming the other document.
    fields = {f["id"]: f for f in five.get("/fields").json()}
    assert fields[stale]["differs_from"] == ["benefits_guide.pdf"]
    assert fields["benefits_guide.pdf:espp.discount_percent"]["differs_from"] == ["benefits_guide_injected.pdf"]

    # Correcting it back, or removing the out-of-date document, clears the block.
    assert five.delete("/documents/benefits_guide_injected.pdf").json() == {"ok": True}
    assert five.get("/plan").json()["sections"]["espp"]["status"] == "ok"
    assert five.get("/fields").json() and not any(f["differs_from"] for f in five.get("/fields").json())


def test_two_pay_stubs_may_differ_without_being_a_disagreement(client, tmp_path):
    upload(client, "samples/pay_stub.pdf")
    upload(client, "samples/pay_stub_payroll.pdf")
    client.post("/fields/confirm", json={"fields": [{"id": "pay_stub.pdf:paystub.gross_pay", "value": 4000}]})
    assert not any(f["differs_from"] for f in client.get("/fields").json())


def test_remove_a_document(five):
    confirm_all(five)
    assert five.delete("/documents/pay_stub_payroll.pdf").json() == {"ok": True}
    assert "pay_stub_payroll.pdf" not in [d["doc"] for d in five.get("/documents").json()]
    assert not [f for f in five.get("/fields").json() if f["doc"] == "pay_stub_payroll.pdf"]
    assert five.get("/documents/pay_stub_payroll.pdf/pages/1").status_code == 404
    assert five.delete("/documents/pay_stub_payroll.pdf").status_code == 404
    # everything else is untouched, confirmations included
    assert five.get("/plan").json()["ready"] == {"documents": 4, "fields_total": 97, "fields_confirmed": 97, "quiz": True}


def test_removing_a_document_is_per_person(five):
    other = {"X-FirstPaycheck-User": "google-2002"}
    upload_other = five.post("/documents/samples", headers=other)
    assert upload_other.status_code == 200
    assert five.delete("/documents/offer_letter.pdf").status_code == 200
    assert len(five.get("/documents", headers=other).json()) == 3


def test_a_pdf_of_another_kind_is_kept_and_searchable_with_no_values(client, tmp_path):
    path = tmp_path / "equity_grant.pdf"
    page = canvas.Canvas(str(path))
    page.drawString(72, 720, "Restricted stock unit grant notice. 400 units vest over four years.")
    page.save()
    assert upload(client, path).json()["fields"] == 0
    [doc] = client.get("/documents").json()
    assert (doc["doc"], doc["n_pages"], doc["text_pages"]) == ("equity_grant.pdf", 1, 1)
    assert client.get("/search", params={"q": "stock unit vest"}).json()[0]["cite"] == "[equity_grant.pdf p1]"


def test_a_scan_is_reported_as_having_no_text(client, tmp_path):
    path = tmp_path / "scanned_offer.pdf"
    page = canvas.Canvas(str(path))
    page.rect(72, 600, 200, 100, fill=1)      # a picture of a page: nothing to read
    page.save()
    assert upload(client, path).json()["fields"] == 0
    [doc] = client.get("/documents").json()
    assert (doc["n_pages"], doc["text_pages"]) == (1, 0)


def padded(tmp_path, megabytes, name="big_benefits.pdf"):
    """The synthetic benefits guide made heavy, the way embedded pictures make a real one heavy."""
    import os
    from pypdf import PdfReader, PdfWriter
    writer = PdfWriter(clone_from=PdfReader(ROOT / "samples" / "benefits_guide.pdf"))
    writer.add_attachment("pictures.bin", os.urandom(megabytes * 1024 * 1024))
    path = tmp_path / name
    with open(path, "wb") as f:
        writer.write(f)
    return path


def test_a_heavy_benefits_guide_uploads(client, tmp_path):
    """30 MB: over the old 25 MB limit that refused a real guide."""
    path = padded(tmp_path, 30)
    assert path.stat().st_size > 30 * 1024 * 1024
    summary = upload(client, path).json()
    assert (summary["doc"], summary["pages"], summary["fields"]) == ("big_benefits.pdf", 10, 46)


def test_a_file_over_the_limit_is_refused_with_the_limit(client, tmp_path, monkeypatch):
    from api import settings
    monkeypatch.setattr(settings, "MAX_UPLOAD_BYTES", 2 * 1024 * 1024)
    monkeypatch.setattr(settings, "MAX_UPLOAD_MB", 2)
    refused = upload(client, padded(tmp_path, 3))
    assert refused.status_code == 413 and refused.json()["detail"] == "It is over 2 MB."
    assert client.get("/documents").json() == []
    assert upload(client, padded(tmp_path, 1, "small_enough.pdf")).status_code == 200
