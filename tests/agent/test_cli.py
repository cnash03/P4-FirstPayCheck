"""agent/run.py, the command the eval calls. The model is the scripted FakeClient (no API calls):
FIRSTPAYCHECK_FAKE_CLIENT names a file of turns, which the subprocess reads."""
import json
import shutil
import subprocess
import sys

import pytest

from agent.run import load_profile
from eval import agents
from eval.cases import load_cases

from .conftest import ROOT, SAMPLES

BY_ID = {c["id"]: c for c in load_cases()}
SCRIPT = ROOT / "agent" / "run.py"


def say(text):
    return {"content": [{"type": "text", "text": text}], "stop_reason": "end_turn",
            "usage": {"input_tokens": 900, "output_tokens": 40}}


def use(name, args=None):
    return {"content": [{"type": "tool_use", "id": "toolu_1", "name": name, "input": args or {}}],
            "stop_reason": "tool_use", "usage": {"input_tokens": 800, "output_tokens": 30}}


@pytest.fixture
def turns(tmp_path, monkeypatch):
    """Script the model for the subprocess: turns([...]) writes the file and sets the variable."""
    def write(items):
        path = tmp_path / "turns.json"
        path.write_text(json.dumps(items))
        monkeypatch.setenv("FIRSTPAYCHECK_FAKE_CLIENT", str(path))
    return write


def cli(*args, env_extra=None, cwd=ROOT):
    return subprocess.run([sys.executable, str(SCRIPT), *map(str, args)], cwd=cwd, capture_output=True,
                          text=True, timeout=120)


def test_eval_contract_through_cli_agent(turns):
    turns([use("paycheck"), say("Net pay [offer_letter.pdf p1].")])
    result = agents.cli_agent(BY_ID["ex1-take-home"], no_tools=False)
    assert result["answer"] == "Net pay [offer_letter.pdf p1]."
    assert [c["name"] for c in result["tool_calls"]] == ["paycheck"]
    assert result["usage"][0]["model"] == "claude-haiku-5-5" and len(result["usage"]) == 2
    assert result["blocked_calls"] == [] and result["citations"] == [{"doc": "offer_letter.pdf", "page": 1}]


def test_no_tools_flag(turns):
    turns([say("From the documents alone.")])
    result = agents.cli_agent(BY_ID["ex1-take-home"], no_tools=True)
    assert result["tool_calls"] == [] and result["answer"] == "From the documents alone."


def test_unconfirmed_salary_case_asks(turns):
    """ex1-unconfirmed-salary: no offer letter, so paycheck is blocked and not in tool_calls."""
    turns([use("paycheck"), say("What is your salary?")])
    result = agents.cli_agent(BY_ID["ex1-unconfirmed-salary"], no_tools=False)
    assert result["tool_calls"] == [] and result["blocked_calls"][0]["name"] == "paycheck"


def test_profile_extra_keys_are_dropped():
    profile = load_profile(ROOT / "eval" / "profiles" / "default.json")
    assert profile["filing_status"] == "single" and profile["retirement_401k_percent"] == 6
    assert "_about" not in profile
    assert load_profile(None)["filing_status"] is None


def test_default_log_location(turns, tmp_path, monkeypatch):
    turns([say("hi")])
    monkeypatch.setenv("FIRSTPAYCHECK_AGENT_LOG_DIR", str(tmp_path / "logs"))
    docs = tmp_path / "docs"
    docs.mkdir()
    shutil.copy(SAMPLES / "benefits_guide.pdf", docs)
    proc = cli("What is a deductible?", "--docs", docs)
    assert proc.returncode == 0, proc.stderr
    logs = list((tmp_path / "logs").glob("*.json"))
    assert len(logs) == 1
    assert set(json.loads(logs[0].read_text())) >= {"answer", "tool_calls", "blocked_calls", "citations", "usage", "model"}
    assert "hi" in proc.stdout
    assert "licensed advisor" in proc.stdout          # the CLI prints the disclaimer the app shows
    assert "licensed advisor" not in json.loads(logs[0].read_text())["answer"]


def test_api_error_exits_nonzero_without_log(turns, tmp_path):
    """Review Focus 4."""
    turns([{"raise": "connection"}])
    log = tmp_path / "log.json"
    proc = cli("q", "--docs", SAMPLES, "--log", log)
    assert proc.returncode == 1 and "could not be reached" in proc.stderr
    assert not log.exists()


def test_empty_and_unreadable_docs(turns, tmp_path):
    """Review Focus 5: a bad file is skipped by name; with no offer letter, paycheck is blocked."""
    turns([use("paycheck"), say("Please upload your offer letter.")])
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "broken.pdf").write_bytes(b"not a pdf")
    log = tmp_path / "log.json"
    proc = cli("What hits my account?", "--docs", docs, "--log", log)
    assert proc.returncode == 0, proc.stderr
    assert "broken.pdf" in proc.stderr
    result = json.loads(log.read_text())
    assert result["tool_calls"] == [] and result["blocked_calls"][0]["result"]["status"] == "blocked"


def test_unconfirmed_flag(turns, tmp_path):
    turns([use("paycheck"), say("Please confirm your salary.")])
    log = tmp_path / "log.json"
    proc = cli("What hits my account?", "--docs", SAMPLES, "--log", log, "--unconfirmed",
               "--profile", ROOT / "eval" / "profiles" / "default.json")
    assert proc.returncode == 0, proc.stderr
    missing = json.loads(log.read_text())["blocked_calls"][0]["result"]["missing"]
    assert any(m["reason"] == "unconfirmed" for m in missing)


def test_missing_docs_folder_is_an_error(tmp_path):
    proc = cli("q", "--docs", tmp_path / "nope")
    assert proc.returncode == 2 and "nope" in proc.stderr


def test_invalid_profile_values_are_dropped_with_a_warning(tmp_path, capsys):
    """team-14's loans have no rate yet: the quiz answer is dropped (so the agent asks), no crash."""
    path = tmp_path / "p.json"
    path.write_text(json.dumps({"filing_status": "single",
                                "student_loans": [{"balance": 9000, "rate_percent": None, "type": "mixed"}]}))
    profile = load_profile(path)
    assert profile["student_loans"] is None and profile["filing_status"] == "single"
    assert "student_loans" in capsys.readouterr().err


def test_unknown_profile_keys_are_named_on_stderr(tmp_path, capsys):
    path = tmp_path / "p.json"
    path.write_text(json.dumps({"_about": "x", "savings_goal_per_month": 500}))
    load_profile(path)
    err = capsys.readouterr().err
    assert "savings_goal_per_month" in err and "_about" not in err
