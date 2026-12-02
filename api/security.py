"""Who may call the API: only the app's own server, on this machine.

Three checks, outermost first:
  1. The caller is on this machine (a loopback address), whatever address uvicorn listens on.
  2. The Host header names this machine. A web page that points its own domain at 127.0.0.1
     (DNS rebinding) sends its domain here, and is refused.
  3. Every data route needs `Authorization: Bearer <token>`. The token is a random secret the
     API writes to data/api_token (git-ignored, readable by you only) the first time it
     starts. The Next.js server reads that file and attaches the token; the browser never
     sees it. There is no CORS: browsers talk to the app, never to this API.

/health and the /docs page stay open: they hold the list of routes, never data.

Who the *person* is gets decided on the app's server, by Google sign-in. The app's server
passes their id in X-FirstPaycheck-User (see `current_user`), and each person gets their own
store and profile under data/users/<id>/.

    FIRSTPAYCHECK_API_TOKEN       use this token instead of the file (set it for the app too)
    FIRSTPAYCHECK_ALLOWED_HOSTS   comma-separated Host names to accept instead of localhost
    FIRSTPAYCHECK_ALLOW_REMOTE=1  accept callers from other machines (still need the token)
"""
import ipaddress
import os
import re
import secrets
from typing import Optional

from fastapi import Depends, Header, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from .settings import LOCAL_USER, data_dir

LOCAL_HOSTS = ("localhost", "127.0.0.1", "::1")
TOKEN_FILE = "api_token"
# A person's id becomes a folder name, so it is letters, digits, "-" and "_" only.
USER_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")


def token_path():
    return data_dir() / TOKEN_FILE


def api_token():
    """The shared secret: $FIRSTPAYCHECK_API_TOKEN, else data/api_token (created on first use)."""
    from_env = os.environ.get("FIRSTPAYCHECK_API_TOKEN")
    if from_env:
        return from_env
    path = token_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        # O_EXCL: if two workers start together, one creates the file and the other reads it.
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        return path.read_text().strip()
    with os.fdopen(fd, "w") as f:
        token = secrets.token_urlsafe(32)
        f.write(token + "\n")
    return token


bearer = HTTPBearer(auto_error=False, description="The token in data/api_token (the app's server sends it).")


def require_token(credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer)):
    """Refuse a request without the right bearer token. On every route except /health and /docs."""
    given = credentials.credentials if credentials else ""
    if not secrets.compare_digest(given.encode(), api_token().encode()):
        raise HTTPException(401, "Missing or wrong API token.", headers={"WWW-Authenticate": "Bearer"})


def current_user(x_firstpaycheck_user: Optional[str] = Header(
        default=None, description="Whose files to use. The app's server sends the signed-in person's id; "
                                  "leave it out for the local, no-sign-in files.")):
    """Whose store and profile a request works on.

    Sign-in happens on the app's server (Google). It tells the API who is asking in this
    header, and the API believes it because only the holder of the API token can send it:
    the token check runs first, on every route that uses this.
    """
    user = x_firstpaycheck_user or LOCAL_USER
    if not USER_ID.fullmatch(user):
        raise HTTPException(400, "Bad user id.")
    return user


def allowed_hosts():
    custom = os.environ.get("FIRSTPAYCHECK_ALLOWED_HOSTS")
    return tuple(h.strip().lower() for h in custom.split(",") if h.strip()) if custom else LOCAL_HOSTS


def host_name(header):
    """'localhost:8000' -> 'localhost', '[::1]:8000' -> '::1'."""
    host = header.strip().lower()
    if host.startswith("["):
        return host[1:].split("]")[0]
    return host.rsplit(":", 1)[0] if ":" in host else host


def is_loopback(address):
    try:
        return ipaddress.ip_address(address).is_loopback
    except ValueError:
        return False


class LocalOnly:
    """ASGI middleware for checks 1 and 2 above. Plain ASGI, so it does not buffer the chat stream."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        client = scope.get("client")
        remote_ok = os.environ.get("FIRSTPAYCHECK_ALLOW_REMOTE") == "1"
        if not remote_ok and not (client and is_loopback(client[0])):
            return await refuse(send, 403, "The API only answers this computer.")
        host = dict(scope["headers"]).get(b"host", b"").decode("latin-1")
        if host_name(host) not in allowed_hosts():
            return await refuse(send, 400, "Unknown Host header.")
        await self.app(scope, receive, send)


async def refuse(send, status, message):
    body = ('{"detail": "%s"}' % message).encode()
    await send({"type": "http.response.start", "status": status,
                "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())]})
    await send({"type": "http.response.body", "body": body})
