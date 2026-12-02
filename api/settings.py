"""Where the API keeps its files.

Everything the API writes goes in the git-ignored data/ folder: a SQLite store and a quiz
profile per person (data/users/<id>/ for someone signed in with Google), and the API token.
Set FIRSTPAYCHECK_DATA_DIR to use another folder (the tests use a temporary one).
"""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SAMPLES = ROOT / "samples"
# The three synthetic documents the "use sample documents" button loads.
SAMPLE_DOCS = ("offer_letter.pdf", "benefits_guide.pdf", "pay_stub.pdf")
# A benefits guide full of pictures can run past 50 MB. The app's server has the same limit
# (app/src/lib/proxy-guard.ts); change both together.
MAX_UPLOAD_MB = 200
MAX_UPLOAD_BYTES = MAX_UPLOAD_MB * 1024 * 1024


# Who the files belong to when nobody signs in (the app without Google sign-in, the command
# line tools). Their files sit directly in data/, where docs/ingest.py also writes.
LOCAL_USER = "local"


def data_dir():
    return Path(os.environ.get("FIRSTPAYCHECK_DATA_DIR") or ROOT / "data")


def user_dir(user=LOCAL_USER):
    """One person's folder. Ids are checked by api.security.current_user before they get here."""
    return data_dir() if user == LOCAL_USER else data_dir() / "users" / user


def db_path(user=LOCAL_USER):
    return user_dir(user) / "firstpaycheck.sqlite"


def profile_path(user=LOCAL_USER):
    return user_dir(user) / "profile.json"
