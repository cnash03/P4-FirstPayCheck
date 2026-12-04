"""Shared setup for the API tests: a temporary data folder and a client.

Each test gets its own store, profile and API token, so nothing touches data/. `ready` is the state the
dashboard needs: the three synthetic documents loaded, every field confirmed, and the quiz
answered like eval/profiles/default.json.
"""
import pytest
from fastapi.testclient import TestClient

QUIZ = {
    "filing_status": "single",
    "city": "Denver",
    "coverage": "employee_only",
    "doctor_visits": "rarely",
    "emergency_fund_months": 3,
    "student_loans": [{"balance": 25000, "rate_percent": 4.5, "term_years": 10, "type": "federal"}],
}


@pytest.fixture
def quiz():
    return dict(QUIZ)


LOCAL = {"base_url": "http://localhost:8000", "client": ("127.0.0.1", 50000)}


@pytest.fixture
def anonymous(tmp_path, monkeypatch):
    """A caller on this machine with no API token."""
    monkeypatch.setenv("FIRSTPAYCHECK_DATA_DIR", str(tmp_path))
    for name in ("FIRSTPAYCHECK_AGENT", "FIRSTPAYCHECK_API_TOKEN", "FIRSTPAYCHECK_ALLOWED_HOSTS",
                 "FIRSTPAYCHECK_ALLOW_REMOTE", "FIRSTPAYCHECK_DEBUG"):
        monkeypatch.delenv(name, raising=False)
    from api.main import app
    return TestClient(app, **LOCAL)


@pytest.fixture
def token(anonymous):
    from api.security import api_token
    return api_token()


@pytest.fixture
def client(anonymous, token):
    """The app's server: on this machine, with the token."""
    anonymous.headers["Authorization"] = f"Bearer {token}"
    return anonymous


@pytest.fixture
def loaded(client):
    """The three sample documents ingested; nothing confirmed, no quiz."""
    assert client.post("/documents/samples").status_code == 200
    return client


@pytest.fixture
def ready(loaded):
    ids = [f["id"] for f in loaded.get("/fields").json()]
    assert loaded.post("/fields/confirm", json={"fields": [{"id": i} for i in ids]}).status_code == 200
    assert loaded.patch("/profile", json=QUIZ).status_code == 200
    return loaded
