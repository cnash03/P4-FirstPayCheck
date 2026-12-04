"""Only the app's server can use the API: every data route needs the token, and the API
answers this computer only (api/security.py)."""
import stat

import pytest
from fastapi.testclient import TestClient

from tests.api.test_routes import ROUTES

OPEN = {("GET", "/health")}                       # no data behind it
EXAMPLE = {"{doc}": "offer_letter.pdf", "{page}": "1"}


def path_of(route):
    for name, value in EXAMPLE.items():
        route = route.replace(name, value)
    return route


def call(client, method, route, **kwargs):
    return client.request(method, path_of(route), **kwargs)


@pytest.mark.parametrize("method,route", sorted(ROUTES - OPEN))
def test_every_data_route_refuses_a_caller_without_the_token(anonymous, method, route):
    refused = call(anonymous, method, route)
    assert refused.status_code == 401 and refused.headers["www-authenticate"] == "Bearer"
    assert call(anonymous, method, route, headers={"Authorization": "Bearer not-the-token"}).status_code == 401
    assert call(anonymous, method, route, headers={"Authorization": "Basic abc"}).status_code == 401


@pytest.mark.parametrize("method,route", sorted(ROUTES - OPEN))
def test_the_token_opens_every_data_route(client, method, route):
    assert call(client, method, route).status_code != 401


def test_no_route_was_added_outside_the_secured_router(anonymous):
    """Anything in the route list that answers without a token must be in OPEN on purpose."""
    paths = anonymous.get("/openapi.json").json()["paths"]
    answered = {(method.upper(), route) for route, methods in paths.items() for method in methods
                if call(anonymous, method.upper(), route).status_code != 401}
    assert answered == OPEN


def test_the_refusal_comes_before_any_work(anonymous, token):
    assert anonymous.post("/documents/samples").status_code == 401
    assert anonymous.delete("/data").status_code == 401
    authed = {"Authorization": f"Bearer {token}"}
    assert anonymous.get("/documents", headers=authed).json() == []       # nothing was ingested


def test_health_and_the_docs_page_stay_open(anonymous):
    assert anonymous.get("/health").json() == {"ok": True}
    assert anonymous.get("/docs").status_code == 200
    schema = anonymous.get("/openapi.json").json()
    # /docs gets an Authorize button, and every data route is marked as needing the token.
    assert schema["components"]["securitySchemes"]["HTTPBearer"]["scheme"] == "bearer"
    for route, methods in schema["paths"].items():
        for method, operation in methods.items():
            assert ("security" in operation) == ((method.upper(), route) not in OPEN), (method, route)


def test_the_token_is_a_private_file_made_on_first_use(anonymous, tmp_path):
    from api.security import api_token
    assert not (tmp_path / "api_token").exists()
    first = api_token()
    file = tmp_path / "api_token"
    assert file.read_text().strip() == first and len(first) >= 40
    assert stat.S_IMODE(file.stat().st_mode) == 0o600                     # readable by you only
    assert api_token() == first                                           # stable across calls


def test_start_over_keeps_the_token(ready, token, tmp_path):
    ready.delete("/data")
    assert (tmp_path / "api_token").read_text().strip() == token
    assert ready.get("/documents").status_code == 200


def test_token_from_the_environment_replaces_the_file(anonymous, monkeypatch, tmp_path):
    monkeypatch.setenv("FIRSTPAYCHECK_API_TOKEN", "set-by-the-team")
    assert anonymous.get("/profile", headers={"Authorization": "Bearer set-by-the-team"}).status_code == 200
    assert not (tmp_path / "api_token").exists()


@pytest.mark.parametrize("host", ["evil.example", "evil.example:8000", "localhost.evil.example", ""])
def test_a_foreign_host_header_is_refused_even_with_the_token(client, host):
    """DNS rebinding: a page whose domain points at 127.0.0.1 still sends its own Host."""
    assert client.get("/profile", headers={"Host": host}).status_code == 400
    assert client.get("/health", headers={"Host": host}).status_code == 400


@pytest.mark.parametrize("host", ["localhost", "localhost:8000", "127.0.0.1:8000", "[::1]:8000"])
def test_this_machines_names_are_accepted(client, host):
    assert client.get("/profile", headers={"Host": host}).status_code == 200


def test_another_machine_is_refused_even_with_the_token(anonymous, token, monkeypatch):
    from api.main import app
    remote = TestClient(app, base_url="http://localhost:8000", client=("192.168.1.20", 50000),
                        headers={"Authorization": f"Bearer {token}"})
    assert remote.get("/profile").status_code == 403
    assert remote.get("/health").status_code == 403
    monkeypatch.setenv("FIRSTPAYCHECK_ALLOW_REMOTE", "1")                 # opt-in, and the token still applies
    assert remote.get("/profile").status_code == 200
    assert TestClient(app, base_url="http://localhost:8000", client=("192.168.1.20", 50000)).get("/profile").status_code == 401


def test_browsers_get_no_cross_origin_permission(client):
    """No CORS: a page on another origin cannot read a response or pass a preflight."""
    preflight = client.options("/profile", headers={
        "Origin": "http://evil.example", "Access-Control-Request-Method": "PATCH",
        "Access-Control-Request-Headers": "authorization,content-type"})
    assert "access-control-allow-origin" not in preflight.headers
    answer = client.get("/profile", headers={"Origin": "http://localhost:3000"})
    assert "access-control-allow-origin" not in answer.headers


def test_the_chat_stream_needs_the_token(anonymous):
    with anonymous.stream("POST", "/chat", json={"question": "What is my take-home?"}) as response:
        assert response.status_code == 401
