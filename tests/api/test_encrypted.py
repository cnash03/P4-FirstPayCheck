"""Encrypted PDFs: one that opens without a password is read; one that needs a password, or
anything else the reader chokes on, is refused with a reason and never a bare 500."""
from pathlib import Path

import pytest
from pypdf import PdfReader, PdfWriter

ROOT = Path(__file__).resolve().parents[2]


def encrypted(tmp_path, name, user_password, algorithm):
    """An encrypted copy of the synthetic offer letter."""
    writer = PdfWriter(clone_from=PdfReader(ROOT / "samples" / "offer_letter.pdf"))
    writer.encrypt(user_password=user_password, owner_password="owner-only", algorithm=algorithm)
    path = tmp_path / name
    with open(path, "wb") as f:
        writer.write(f)
    return path


def upload(client, path):
    return client.post("/documents", files={"file": (path.name, path.read_bytes(), "application/pdf")})


@pytest.mark.parametrize("algorithm", ["AES-256", "AES-128", "RC4-128"])
def test_a_pdf_that_opens_without_a_password_is_read(client, tmp_path, algorithm):
    """Signed agreements are often saved this way: restricted, but no password to open."""
    path = encrypted(tmp_path, "Employment Agreement_encrypted_.pdf", "", algorithm)
    summary = upload(client, path).json()
    assert (summary["doc"], summary["pages"], summary["fields"]) == ("Employment Agreement_encrypted_.pdf", 2, 3)
    salary = next(f for f in client.get("/fields").json() if f["name"] == "offer.annual_salary")
    assert salary["value"] == 90000 and salary["cite"] == "[Employment Agreement_encrypted_.pdf p1]"
    # the name has a space in it: the page route and removal still work
    assert "[NAME]" in client.get("/documents/Employment Agreement_encrypted_.pdf/pages/1").json()["text"]
    assert client.delete("/documents/Employment Agreement_encrypted_.pdf").status_code == 200


def test_a_pdf_that_needs_a_password_is_refused_with_what_to_do(client, tmp_path):
    refused = upload(client, encrypted(tmp_path, "locked.pdf", "secret", "AES-256"))
    assert refused.status_code == 422 and "password" in refused.json()["detail"]
    assert str(tmp_path) not in refused.text and client.get("/documents").json() == []


def test_a_reader_without_its_decryption_package_says_so(client, tmp_path, monkeypatch):
    """What happened before cryptography was in requirements.txt: pypdf raised DependencyError."""
    import parse
    from pypdf.errors import DependencyError

    def no_crypto(self, password):
        raise DependencyError("cryptography>=3.1 is required for AES algorithm")

    monkeypatch.setattr(parse.PdfReader, "decrypt", no_crypto)
    refused = upload(client, encrypted(tmp_path, "agreement.pdf", "", "AES-256"))
    assert refused.status_code == 422 and "encrypted" in refused.json()["detail"]


def test_an_unexpected_failure_names_itself_instead_of_a_bare_500(client, tmp_path, monkeypatch):
    import store

    def broken(path, db_path=None, force=False):
        raise RuntimeError("something nobody planned for")

    monkeypatch.setattr(store, "ingest_file", broken)
    failed = upload(client, ROOT / "samples" / "pay_stub.pdf")
    assert failed.status_code == 500
    assert failed.json()["detail"] == "It could not be processed (RuntimeError). The details are in the API's log."
