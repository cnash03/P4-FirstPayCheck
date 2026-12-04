"""Shared setup for the agent tests: a store built from the eval's documents, and its profile.

`store_db` holds offer_letter.pdf and benefits_guide.pdf, every field confirmed: what
`agent/run.py` builds for the cases that list both (ex1, ex3, ex4, ex5). The eval passes each
case only its own `docs`, so a case with the benefits guide alone (ex2) has no salary or pay
frequency; tests for that build their own store. `profile` is eval/profiles/default.json loaded
the way the CLI loads it. Nothing here calls the model.
"""
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SAMPLES = ROOT / "samples"
EXAMPLE_DOCS = [SAMPLES / "offer_letter.pdf", SAMPLES / "benefits_guide.pdf"]


def eval_profile():
    from api.profile import Profile, merged
    data = json.loads((ROOT / "eval" / "profiles" / "default.json").read_text())
    return merged({}, {k: v for k, v in data.items() if k in Profile.model_fields})


@pytest.fixture(scope="session")
def store_db(tmp_path_factory):
    from agent.store import build_store
    db = tmp_path_factory.mktemp("store") / "store.sqlite"
    assert build_store(EXAMPLE_DOCS, db) == []
    return db


@pytest.fixture
def profile():
    return eval_profile()


@pytest.fixture
def toolbox(profile, store_db):
    from agent.tools import ToolBox
    return ToolBox(profile, store_db)
